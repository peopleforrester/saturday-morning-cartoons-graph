# ABOUTME: Builds a graph of 1980s US daytime network and syndicated cartoons from Wikipedia.
# ABOUTME: Shows, studios, sources, voice actors and characters; the export command writes it to a Relate .rl store.
"""Build (and optionally export) the 1980s cartoons graph.

Scope: every animated series on the ABC, CBS and NBC daytime schedules for the
1980-81 through 1989-90 seasons (the Saturday morning lineups and the weekday
ones), plus every page in Wikipedia's "1980s American animated television
series" category that aired in first-run syndication. Each show's infobox and
cast section give its studios, creators, source work, composer, voice actors
and the characters they played. Every node carries the Wikipedia page it came
from and that page's revision id.

Usage:
    python3 scripts/cartoons_graph.py build                # writes data/graph.json
    python3 scripts/cartoons_graph.py rebuild              # rewrites data/graph.json from the
                                                           # page revisions it records
    uv run --no-project --with relate-db==1.6.0 python3 scripts/cartoons_graph.py export
                                                           # writes data/cartoons.rl from graph.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CACHE = REPO / "tmp" / "wikipedia"
OUT = REPO / "data" / "graph.json"
STORE = REPO / "data" / "cartoons.rl"
API = "https://en.wikipedia.org/w/api.php"
UA = (
    "saturday-morning-cartoons-graph/1.0 "
    "(https://github.com/peopleforrester/saturday-morning-cartoons-graph; low request rate)"
)
SEASONS = [f"{y}–{str(y + 1)[2:]}" for y in range(1980, 1990)]
ANIMATED_CATEGORY = "Category:1980s American animated television series"
SYNDICATED_CATEGORY = "Category:First-run syndicated animated television series"
SKIP_SUBCATS = re.compile(r"adult|black cartoons|storybreak", re.IGNORECASE)

LINK = re.compile(r"\[\[([^\]|]+?)(?:\|([^\]]*))?\]\]")
HEADING = re.compile(r"^(={2,6})\s*(.*?)\s*\1\s*$")
REF = re.compile(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->", re.DOTALL)
DASH = r"\s*(?:–|—|-|:)\s*"
NOT_NAMES = {
    "various",
    "others",
    "see below",
    "uncredited",
    "n/a",
    "none",
    "and",
    "et al.",
}
NETWORK_ALIASES = {
    "American Broadcasting Company": "ABC",
    "First-run syndication": "Syndication",
    "Broadcast syndication": "Syndication",
    "syndication": "Syndication",
}


class CartoonsError(Exception):
    """A build or load step that cannot continue."""


# --- wikitext parsing -------------------------------------------------------------------------


def clean_target(target: str) -> str:
    target = target.split("#", 1)[0].replace("_", " ").strip()
    return target[:1].upper() + target[1:]


def plain(text: str) -> str:
    """Render links as their labels and drop quote marks and templates."""
    text = LINK.sub(lambda m: m.group(2) or m.group(1), text)
    text = re.sub(r"\{\{[^{}]*\}\}", "", text)
    return text.replace("'''", "").replace("''", "").strip()


def section(wikitext: str, name: str) -> str:
    """Text of the first section whose heading reads `name`, up to the next peer heading."""
    lines, out, level = wikitext.splitlines(), [], 0
    for line in lines:
        m = HEADING.match(line.strip())
        if m:
            depth = len(m.group(1))
            if level and depth <= level:
                break
            if not level and plain(m.group(2)).lower() == name.lower():
                level = depth
                continue
        if level:
            out.append(line)
    return "\n".join(out)


def section_links(wikitext: str, name: str) -> set[str]:
    return {
        clean_target(m.group(1))
        for m in LINK.finditer(section(wikitext, name))
        if not m.group(1).lower().startswith(("file:", "image:", "category:"))
    }


def by_network(wikitext: str) -> dict[str, list[str]]:
    """Shows listed per network in the schedule's "By network" section, this season only."""
    nets: dict[str, list[str]] = {}
    current, skipping = None, False
    for line in section(wikitext, "By network").splitlines():
        stripped = line.strip()
        m = HEADING.match(stripped)
        if m:
            current, skipping = plain(m.group(2)), False
            nets.setdefault(current, [])
            continue
        if stripped.startswith("'''") and not stripped.startswith("'''''"):
            skipping = "not returning" in stripped.lower()
            continue
        if current and not skipping and stripped.startswith("*"):
            link = LINK.search(stripped)
            if link:
                nets[current].append(clean_target(link.group(1)))
    return nets


def template_end(text: str, start: int) -> int:
    depth, i = 0, start
    while i < len(text) - 1:
        pair = text[i : i + 2]
        if pair == "{{":
            depth, i = depth + 1, i + 2
            continue
        if pair == "}}":
            depth, i = depth - 1, i + 2
            if depth == 0:
                return i
            continue
        i += 1
    return len(text)


def split_top(body: str) -> list[str]:
    """Split template parameters on pipes outside nested templates and links."""
    parts, depth, cur, i = [], 0, [], 0
    while i < len(body):
        pair = body[i : i + 2]
        if pair in ("{{", "[["):
            depth, i = depth + 1, i + 2
            cur.append(pair)
            continue
        if pair in ("}}", "]]"):
            depth, i = depth - 1, i + 2
            cur.append(pair)
            continue
        if body[i] == "|" and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(body[i])
        i += 1
    parts.append("".join(cur))
    return parts


def infobox(wikitext: str) -> dict[str, str]:
    m = re.search(r"\{\{\s*Infobox (?:television|animanga)", wikitext, re.IGNORECASE)
    if not m:
        return {}
    body = wikitext[m.start() + 2 : template_end(wikitext, m.start()) - 2]
    box = {}
    for part in split_top(body)[1:]:
        if "=" in part:
            key, value = part.split("=", 1)
            box[key.strip().lower()] = REF.sub("", value).strip()
    return box


def names(value: str, prefer_label: bool = False) -> list[str]:
    """Ordered names from an infobox value: link targets, or plain list items."""
    value = REF.sub("", value or "")
    found: list[str] = []
    links: list[str] = []

    def hold(m: re.Match) -> str:
        target = m.group(1)
        if target.lower().startswith(("file:", "image:", "category:")):
            return ""
        # A link to a section of the same page ("see below") names nothing, but its item
        # stays a link item so the words around it are not read as a name.
        if target.startswith("#"):
            links.append("")
        elif prefer_label and m.group(2):
            links.append(plain(m.group(2)))
        else:
            links.append(clean_target(target))
        return f"\x00{len(links) - 1}\x00"

    held = LINK.sub(hold, value)
    held = re.sub(r"\{\{\s*[\w ]+\|", "\n", held)
    held = held.replace("}}", "\n").replace("{{", "\n")
    # The last line of a list can carry its joining word ("Toei Animation<br>and Tokyo Dōga").
    # After a comma it stays, since "Lafferty, Harwood, and Partners" is one company's name.
    held = re.sub(r"(^|\n|<br\s*/?>|\*)\s*(?:and|&)\s+", r"\1", held)
    lines = re.split(r"\n|<br\s*/?>|\*", held)
    listed = sum(bool(line.strip()) for line in lines) > 1
    items: list[str] = []
    for line in lines:
        # In a list of lines, an unlinked comma run ending in ", and" names one company
        # ("Lafferty, Harwood, and Partners"); on its own, a line like that lists names.
        if listed and re.fullmatch(
            r"[^\x00,;|]+(?:,[^\x00,;|]+)*,\s*(?:and|&)\s[^\x00,;|]+", line
        ):
            items.append(line)
        else:
            items += re.split(r",|;|\|", line)
    for item in items:
        marks = re.findall(r"\x00(\d+)\x00", item)
        if marks:
            found.extend(links[int(i)] for i in marks if links[int(i)])
            continue
        text = re.sub(r"\(.*?\)", "", item).replace("''", "").strip(" .:'\"")
        if (
            2 <= len(text) <= 60
            and text[:1].isupper()
            and text.lower() not in NOT_NAMES
            and "=" not in text
        ):
            found.append(text)
    seen: set[str] = set()
    return [n for n in found if not (n in seen or seen.add(n))]


def year(value: str | None) -> int | None:
    m = re.search(r"\b(19[0-9]{2}|20[0-9]{2})\b", REF.sub("", value or ""))
    return int(m.group(1)) if m else None


def number(value: str | None) -> int | None:
    m = re.search(r"\d+", REF.sub("", value or "").replace(",", ""))
    return int(m.group(0)) if m else None


def _person(fragment: str, known: set[str], require_known: bool) -> str | None:
    link = LINK.search(fragment)
    if link:
        return clean_target(link.group(1))
    text = plain(fragment).strip(" .")
    if require_known:
        return text if text in known else None
    return text if re.fullmatch(r"[A-Z][\w.'-]+(?: [A-Z][\w.'-]+){1,3}", text) else None


GENERIC_ROLE = re.compile(
    r"additional|various|^announcer|^narrator|#\s*\d|^(?:voice|extra|guest|other|misc)",
    re.IGNORECASE,
)


def drop_templates(text: str) -> str:
    """The text with every top-level template, nested ones included, cut out."""
    out, i = [], 0
    while (start := text.find("{{", i)) != -1:
        out.append(text[i:start])
        i = template_end(text, start)
    return "".join(out) + text[i:]


def _characters(fragment: str) -> list[tuple[str, str | None]]:
    # Links are held aside while the fragment is cut and split, so a comma, slash or
    # "and" inside a link (`[[He-Man|He-Man / Prince Adam]]`) never splits it; templates
    # such as footnotes are dropped first for the same reason.
    links: list[str] = []

    def hold(m: re.Match) -> str:
        links.append(m.group(0))
        return f"\x00{len(links) - 1}\x00"

    held = LINK.sub(hold, drop_templates(fragment))
    # Parentheticals go before the cut and split too (`Rick Marshall (seasons 1 and 2)`),
    # innermost first, and so does one the voiced-by form left open.
    while (unwrapped := re.sub(r"\([^()]*\)", "", held)) != held:
        held = unwrapped
    held = re.sub(r"\([^()]*$", "", held)
    held = re.split(r"\s+(?:–|—)\s+|:\s|\s-\s", held, maxsplit=1)[0]
    out = []
    for piece in re.split(r",|/|\band\b|;", held):
        piece = re.sub(r"\x00(\d+)\x00", lambda m: links[int(m.group(1))], piece)
        link = LINK.search(piece)
        name = plain(piece)
        name = " ".join(re.sub(r"\(.*?\)", "", name).split()).strip(" .")
        if (
            not name
            or not name[:1].isupper()
            or len(name.split()) > 5
            or GENERIC_ROLE.search(name)
            or re.search(r"\[\[|\]\]|\{\{|\}\}", name)
        ):
            continue
        # A link to a section (`[[List of Archie Comics characters#Miss Geraldine Grundy|...]]`)
        # names a list or a group that can hold several characters, so the character is
        # left unlinked and keyed by its name within the show.
        page = link.group(1) if link and "#" not in link.group(1) else None
        out.append((name, clean_target(page) if page else None))
    return out


def cast(wikitext: str, known_actors: set[str]) -> list[tuple[str, str, str | None]]:
    """(actor, character, character page or None) from the article's cast sections."""
    out: list[tuple[str, str, str | None]] = []
    active = 0
    for line in wikitext.splitlines():
        stripped = line.strip()
        m = HEADING.match(stripped)
        if m:
            depth = len(m.group(1))
            if active and depth <= active:
                active = 0
            if not active and re.search(
                r"\b(cast|voices?|characters)\b", plain(m.group(2)), re.IGNORECASE
            ):
                active = depth
            continue
        if not active or not stripped.startswith("*"):
            continue
        body = (
            REF.sub("", stripped.lstrip("*"))
            .replace("'''", "")
            .replace("''", "")
            .strip()
        )
        voiced = re.match(
            r"(.+?)\s*(?:\(|–|—|-|:|,)\s*voiced by:?\s*(.+?)\)?\s*$",
            body,
            re.IGNORECASE,
        )
        as_form = re.match(r"(\[\[[^\]]+\]\]|[^\[]+?)\s+as\s+(.+)$", body)
        if voiced:
            actor = _person(voiced.group(2), known_actors, require_known=False)
            chars = _characters(voiced.group(1))[:1]
        elif as_form:
            actor = _person(
                as_form.group(1),
                known_actors,
                require_known="[[" not in as_form.group(1),
            )
            chars = _characters(as_form.group(2))
        else:
            dash = re.match(rf"(.+?){DASH}(\[\[[^\]]+\]\]|[^\[]+)$", body)
            if not dash:
                continue
            actor = _person(dash.group(2), known_actors, require_known=True)
            if actor not in known_actors:
                actor = None
            chars = _characters(dash.group(1))[:1]
        if actor:
            out.extend((actor, name, target) for name, target in chars)
    seen: set[tuple] = set()
    return [c for c in out if not (c in seen or seen.add(c))]


def is_animated(categories: list[str], box: dict[str, str]) -> bool:
    if any(
        re.search(r"animated|animation|cartoon", c, re.IGNORECASE) for c in categories
    ):
        return True
    return bool(re.search(r"animat|cartoon", box.get("genre", ""), re.IGNORECASE))


# Infobox words that describe a source instead of naming one: "''Characters'' by
# [[Nintendo]]", "A concept by ...", Robotech's "'''Part 1'''" list headings, and
# "MGM Cartoon Studio characters".
SOURCE_PROSE = re.compile(
    r"(?:an? |.+ )?characters?|(?:an? )?(?:concept|part \d+)", re.IGNORECASE
)


# The Based on template and its redirects: {{based on|...}}, {{based_on|...}}, {{basedon|...}}.
BASED_ON_TEMPLATE = re.compile(r"\{\{\s*based[ _]?on\s*\|", re.IGNORECASE)

# A link after a possessive names that maker's work, not another maker:
# "[[Blake Edwards]]'<br>[[The Pink Panther (film series)|films]]". The apostrophe follows a
# word or a link and stands alone, so a closing '' of italics never matches.
POSSESSIVE_LINK = re.compile(r"(?<=[\w\]])'s?(?!')(?:\s|<br\s*/?>)*\[\[[^\]]*\]\]")


def _source_link(m: re.Match) -> str:
    """A link to a list page, or one labeled as characters, read as its label.

    The page behind `[[List of Pac-Man video games|Pac-Man]]` is a list and the one behind
    `[[Metro-Goldwyn-Mayer cartoon studio|MGM Cartoon Studio characters]]` a studio; the
    label names the work, or shows it is only described.
    """
    target, label = m.group(1), m.group(2)
    if label and (target.startswith("List of ") or SOURCE_PROSE.fullmatch(plain(label))):
        return label
    return m.group(0)


def _works_by(text: str) -> tuple[list[str], list[str]]:
    """(works, makers) from "''Work'' by Maker" text, or (works, []) with no "by"."""
    if re.search(r"\bby\b", text):
        work, maker = re.split(r"\bby\b", text, maxsplit=1)
        return names(work), names(POSSESSIVE_LINK.sub("'", maker))
    return names(text), []


def based_on(value: str) -> list[tuple[str, list[str]]]:
    """(source work, its makers) pairs from an infobox based_on value.

    Each Based on template pairs its own works with its own makers, so a value holding
    two templates never credits one template's maker with the other's work.
    """
    value = LINK.sub(_source_link, REF.sub("", value or ""))
    groups: list[tuple[list[str], list[str]]] = []
    i = 0
    while m := BASED_ON_TEMPLATE.search(value, i):
        i = template_end(value, m.start())
        args = split_top(value[m.start() + 2 : i - 2])[1:]
        works, makers = _works_by(args[0]) if args else ([], [])
        # A named argument (`author=...`) is skipped; an "=" inside a nested template, such
        # as a footnote's `{{efn|name=Un|...}}`, leaves its argument a maker.
        makers += [n for a in args[1:] if "=" not in drop_templates(a) for n in names(a)]
        groups.append((works, makers))
    if not groups:
        groups.append(_works_by(value))
    pairs: list[tuple[str, list[str]]] = []
    for works, makers in groups:
        makers = list(dict.fromkeys(mk for mk in makers if not SOURCE_PROSE.fullmatch(mk)))
        pairs += [(w, makers) for w in works if not SOURCE_PROSE.fullmatch(w)]
    return pairs


def network_name(raw: str) -> str | None:
    """One name per broadcaster; None for home video, streaming and stray infobox text."""
    low = raw.lower()
    if "syndicat" in low:
        return "Syndication"
    if re.search(r"dvd|\+|^from \d|ryfle|undun|vhs|home video", low):
        return None
    if "disney channel" in low:
        return "Disney Channel"
    return NETWORK_ALIASES.get(raw, raw)


def genre_name(raw: str) -> str | None:
    low = raw.lower().replace("-", " ")
    if low.startswith("children"):
        return "Children's"
    if low in ("cartoon", "cartoon series", "live action"):
        return None
    return raw[:1].upper() + raw[1:].lower().replace("-", " ")


def is_series_page(title: str) -> bool:
    """False for per-season, episode-list and character-list pages."""
    return not re.search(
        r"\bseason \d+$|^List of |episodes$|characters$", title, re.IGNORECASE
    )


def aired_in_80s(record: dict, categories: list[str]) -> bool:
    """True when the show's run overlaps 1980 to 1989, from infobox years or debut categories."""
    first, last = record.get("first_year"), record.get("last_year")
    if first:
        return first <= 1989 and (last or first) >= 1980
    return any(re.search(r"\b198\d .*debuts", c) for c in categories)


def strip_disambiguator(title: str) -> str:
    return re.sub(r"\s*\((?:[^()]*)\)$", "", title)


def show_record(
    title: str, wikitext: str, categories: list[str], revid: int | None = None
) -> dict:
    box = infobox(wikitext)
    voices = names(box.get("voices", ""))
    roles = cast(wikitext, set(voices))

    def field(*keys: str, label: bool = False) -> list[str]:
        out: list[str] = []
        for k in keys:
            out += [
                n for n in names(box.get(k, ""), prefer_label=label) if n not in out
            ]
        return out

    networks = list(
        dict.fromkeys(
            n for n in map(network_name, field("network", "channel", label=True)) if n
        )
    )
    genres = list(
        dict.fromkeys(
            g
            for g in map(genre_name, field("genre", label=True))
            if g and "animat" not in g.lower()
        )
    )
    return {
        "key": title,
        "name": strip_disambiguator(title),
        "url": "https://en.wikipedia.org/wiki/"
        + urllib.parse.quote(title.replace(" ", "_")),
        "revid": revid,
        "first_year": year(box.get("first_aired") or box.get("released")),
        "last_year": year(box.get("last_aired")),
        "episodes": number(box.get("num_episodes")),
        "seasons": number(box.get("num_seasons")),
        "genres": genres,
        "voices": voices,
        "cast": roles,
        "studios": field(
            "company", "production_companies", "studio", "production_company"
        ),
        "distributors": field("distributor"),
        "creators": field("creator", "created_by"),
        "developers": field("developer", "developed_by"),
        "composers": field("composer", "theme_music_composer", "music"),
        "sources": based_on(box.get("based_on", "")),
        "networks": networks,
        "related": field("related"),
        "syndicated": "Syndication" in networks
        or any("syndicat" in c.lower() for c in categories),
    }


# --- graph derivation -------------------------------------------------------------------------


def one_character(page: str, names: set[str]) -> bool:
    """True when the names one show links to `page` are a single character's.

    Baby Kermit and Adult Kermit share "Kermit" with each other and with Kermit the Frog, and
    an alter ego (He-Man, Prince Adam) is named after the page. Bebop and Rocksteady share no
    word, and Hidea and Frank Frankenstone share a surname The Frankenstones holds only in the
    plural, so those are the members of a group page.
    """
    if len(names) < 2 or strip_disambiguator(page) in names:
        return True
    shared = set.intersection(*(set(n.lower().split()) for n in names))
    return bool(shared & set(strip_disambiguator(page).lower().split()))


def build_graph(shows: list[dict], airings: list[tuple[str, str, str, bool]]) -> dict:
    nodes: dict[tuple[str, str], dict] = {}
    rels: dict[tuple, dict] = {}

    def node(label: str, key: str, **props) -> str:
        entry = nodes.setdefault(
            (label, key), {"label": label, "key": key, "props": {}}
        )
        entry["props"].update({k: v for k, v in props.items() if v is not None})
        return key

    def rel(kind: str, a: tuple[str, str], b: tuple[str, str], **props) -> None:
        entry = rels.setdefault(
            (kind, a, b),
            {
                "type": kind,
                "from_label": a[0],
                "from": a[1],
                "to_label": b[0],
                "to": b[1],
                "props": {},
            },
        )
        for k, v in props.items():
            if isinstance(v, list):
                entry["props"][k] = sorted(set(entry["props"].get(k, [])) | set(v))
            elif isinstance(v, bool):
                entry["props"][k] = entry["props"].get(k, False) or v
            elif v is not None:
                entry["props"][k] = v

    def person(key: str) -> tuple[str, str]:
        return ("Person", node("Person", key, name=strip_disambiguator(key)))

    keys = {s["key"] for s in shows}
    for s in shows:
        show = (
            "Show",
            node(
                "Show",
                s["key"],
                name=s["name"],
                url=s["url"],
                revid=s["revid"],
                first_year=s["first_year"],
                last_year=s["last_year"],
                episodes=s["episodes"],
                seasons=s["seasons"],
                syndicated=s["syndicated"],
            ),
        )
        src = {"source": s["url"]}
        for actor in s["voices"] + [a for a, _, _ in s["cast"]]:
            rel("VOICED_IN", person(actor), show, **src)
        linked: dict[str, set[str]] = {}
        for _, name, target in s["cast"]:
            if target:
                linked.setdefault(target, set()).add(name)
        for actor, name, target in s["cast"]:
            # A page two of the show's characters link under unrelated names holds a group
            # (Bebop and Rocksteady), so each member is keyed by its name within the show.
            if target and not one_character(target, linked[target]):
                target = None
            key = target or f"{name} @ {s['key']}"
            char = ("Character", node("Character", key, name=name))
            rel("VOICES", person(actor), char, shows=[s["key"]], **src)
            rel("APPEARS_IN", char, show, **src)
        for kind, people in (
            ("CREATED", s["creators"]),
            ("DEVELOPED", s["developers"]),
            ("COMPOSED_FOR", s["composers"]),
        ):
            for p in people:
                rel(kind, person(p), show, **src)
        for kind, studios in (
            ("PRODUCED_BY", s["studios"]),
            ("DISTRIBUTED_BY", s["distributors"]),
        ):
            for st in studios:
                rel(
                    kind,
                    show,
                    ("Studio", node("Studio", st, name=strip_disambiguator(st))),
                    **src,
                )
        for work, makers in s["sources"]:
            w = ("Source", node("Source", work, name=strip_disambiguator(work)))
            rel("BASED_ON", show, w, **src)
            for maker in makers:
                rel(
                    "MADE_BY",
                    w,
                    ("Maker", node("Maker", maker, name=strip_disambiguator(maker))),
                    **src,
                )
        for g in s["genres"]:
            rel("HAS_GENRE", show, ("Genre", node("Genre", g, name=g)), **src)
        for net in s["networks"]:
            rel("AIRED_ON", show, ("Network", node("Network", net, name=net)), **src)
        for other in s["related"]:
            if other in keys and other != s["key"]:
                rel("RELATED_TO", show, ("Show", other), **src)
    for show_key, net, season, saturday in airings:
        if show_key not in keys:
            continue
        show, network = ("Show", show_key), ("Network", node("Network", net, name=net))
        rel("AIRED_ON", show, network, seasons=[season], saturday_morning=saturday)
        rel(
            "AIRED_IN",
            show,
            ("Season", node("Season", season, name=season, start_year=int(season[:4]))),
            network=net,
            saturday_morning=saturday,
        )
    return {
        "nodes": sorted(nodes.values(), key=lambda n: (n["label"], n["key"])),
        "rels": sorted(rels.values(), key=lambda r: (r["type"], r["from"], r["to"])),
    }


# --- Wikipedia access -------------------------------------------------------------------------


def progress(label: str, done: int, total: int, started: float) -> None:
    elapsed = time.monotonic() - started
    eta = elapsed / done * (total - done) if done else 0
    print(
        f"[{label}] {done}/{total} ({done * 100 // max(total, 1)}%), about {eta:.0f}s left",
        file=sys.stderr,
        flush=True,
    )


class Wiki:
    """MediaWiki API client with an on-disk cache, a fixed pause and backoff on refusals."""

    def __init__(self, cache: Path = CACHE, pause: float = 1.0):
        self.cache, self.pause, self.last = cache, pause, 0.0
        cache.mkdir(parents=True, exist_ok=True)

    def get(self, params: dict) -> dict:
        params = {**params, "format": "json", "formatversion": "2"}
        name = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[
            :24
        ]
        path = self.cache / f"{name}.json"
        if path.exists():
            return json.loads(path.read_text())
        body = urllib.parse.urlencode(params).encode()
        for wait in (0, 5, 15, 45, 90):
            time.sleep(max(wait, self.pause - (time.monotonic() - self.last)))
            self.last = time.monotonic()
            try:
                req = urllib.request.Request(API, data=body, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=60) as resp:
                    data = json.loads(resp.read())
                if "error" in data:
                    raise CartoonsError(f"Wikipedia API error: {data['error']}")
                path.write_text(json.dumps(data))
                return data
            except (
                urllib.error.HTTPError,
                urllib.error.URLError,
                json.JSONDecodeError,
            ) as exc:
                print(
                    f"[wiki] request refused or unreadable ({exc}); retrying",
                    file=sys.stderr,
                )
        raise CartoonsError(
            "Wikipedia kept refusing requests after five tries; rerun later"
        )

    def pages(self, titles: list[str], label: str) -> dict[str, dict]:
        """requested title -> {title, wikitext, categories, revid}; missing pages are left out."""
        out: dict[str, dict] = {}
        titles = sorted(set(titles))
        started = time.monotonic()
        for i in range(0, len(titles), 50):
            batch = titles[i : i + 50]
            params = {
                "action": "query",
                "prop": "revisions|categories",
                "rvprop": "content|ids",
                "rvslots": "main",
                "redirects": "1",
                "cllimit": "max",
                "clshow": "!hidden",
                "titles": "|".join(batch),
            }
            merged: dict[str, dict] = {}
            alias: dict[str, str] = {}
            cont: dict = {}
            while True:
                data = self.get({**params, **cont})
                q = data.get("query", {})
                for kind in ("normalized", "redirects"):
                    for m in q.get(kind, []):
                        alias[m["from"]] = m["to"]
                for p in q.get("pages", []):
                    if p.get("missing") or p.get("invalid"):
                        continue
                    entry = merged.setdefault(
                        p["title"], {"title": p["title"], "categories": []}
                    )
                    if p.get("revisions"):
                        rev = p["revisions"][0]
                        entry["wikitext"] = rev["slots"]["main"]["content"]
                        entry["revid"] = rev["revid"]
                    entry["categories"] += [c["title"] for c in p.get("categories", [])]
                if "continue" not in data:
                    break
                cont = data["continue"]
            for t in batch:
                final = t
                for _ in range(3):
                    final = alias.get(final, final)
                if final in merged and "wikitext" in merged[final]:
                    out[t] = merged[final]
            progress(label, min(i + 50, len(titles)), len(titles), started)
        return out

    def revisions(self, revids: list[int], label: str) -> dict[int, dict]:
        """revid -> {title, pageid, revid, wikitext, categories} for those exact revisions.

        The title is the page's current one, and the categories are the page's current
        ones: the API does not serve a past revision's categories.
        """
        out: dict[int, dict] = {}
        revids = sorted(set(revids))
        started = time.monotonic()
        for i in range(0, len(revids), 50):
            batch = revids[i : i + 50]
            params = {
                "action": "query",
                "prop": "revisions|categories",
                "rvprop": "content|ids",
                "rvslots": "main",
                "cllimit": "max",
                "clshow": "!hidden",
                "revids": "|".join(map(str, batch)),
            }
            categories: dict[int, list[str]] = {}
            cont: dict = {}
            while True:
                data = self.get({**params, **cont})
                q = data.get("query", {})
                bad = q.get("badrevids", {})
                if bad:
                    raise CartoonsError(f"Wikipedia has no revisions {sorted(map(int, bad))}")
                for p in q.get("pages", []):
                    cats = categories.setdefault(p["pageid"], [])
                    cats += [c["title"] for c in p.get("categories", [])]
                    for rev in p.get("revisions", []):
                        out[rev["revid"]] = {
                            "title": p["title"],
                            "pageid": p["pageid"],
                            "revid": rev["revid"],
                            "wikitext": rev["slots"]["main"]["content"],
                            "categories": cats,
                        }
                if "continue" not in data:
                    break
                cont = data["continue"]
            progress(label, min(i + 50, len(revids)), len(revids), started)
        missing = [r for r in revids if r not in out]
        if missing:
            raise CartoonsError(f"Wikipedia returned no content for revisions {missing}")
        return out

    def page_ids(self, titles: list[str], label: str) -> dict[str, int]:
        """requested title -> the page id it reaches after redirects; missing pages are left out."""
        out: dict[str, int] = {}
        titles = sorted(set(titles))
        started = time.monotonic()
        for i in range(0, len(titles), 50):
            batch = titles[i : i + 50]
            data = self.get(
                {"action": "query", "redirects": "1", "titles": "|".join(batch)}
            )
            q = data.get("query", {})
            alias = {m["from"]: m["to"] for k in ("normalized", "redirects") for m in q.get(k, [])}
            ids = {
                p["title"]: p["pageid"]
                for p in q.get("pages", [])
                if not (p.get("missing") or p.get("invalid"))
            }
            for t in batch:
                final = t
                for _ in range(3):
                    final = alias.get(final, final)
                if final in ids:
                    out[t] = ids[final]
            progress(label, min(i + 50, len(titles)), len(titles), started)
        return out

    def category(self, title: str, depth: int = 0) -> list[str]:
        """Page titles in a category, descending `depth` levels of subcategories."""
        members, cont = [], {}
        while True:
            data = self.get(
                {
                    "action": "query",
                    "list": "categorymembers",
                    "cmtitle": title,
                    "cmtype": "page|subcat",
                    "cmlimit": "500",
                    **cont,
                }
            )
            for m in data["query"]["categorymembers"]:
                if m["ns"] == 14:
                    if depth > 0 and not SKIP_SUBCATS.search(m["title"]):
                        members += self.category(m["title"], depth - 1)
                else:
                    members.append(m["title"])
            if "continue" not in data:
                return members
            cont = data["continue"]


# --- pipeline ---------------------------------------------------------------------------------


def schedule_listings(
    schedule_titles: dict[str, str], schedules: dict[str, dict]
) -> list[tuple[str, str, str, bool]]:
    """(linked title, network, season, on Saturday morning) for each show a schedule lists."""
    candidates: list[tuple[str, str, str, bool]] = []
    for season, title in schedule_titles.items():
        text = schedules[title]["wikitext"]
        saturday = section_links(text, "Saturday")
        for net, shows in by_network(text).items():
            candidates += [
                (t, NETWORK_ALIASES.get(net, net), season, t in saturday) for t in shows
            ]
    return candidates


def build(wiki: Wiki) -> dict:
    schedule_titles = {
        s: f"{s} United States network television schedule (daytime)" for s in SEASONS
    }
    schedules = wiki.pages(list(schedule_titles.values()), "schedules")
    missing = [s for s, t in schedule_titles.items() if t not in schedules]
    if missing:
        raise CartoonsError(f"schedule pages missing for seasons {missing}")
    candidates = schedule_listings(schedule_titles, schedules)
    category = sorted(
        set(wiki.category(ANIMATED_CATEGORY, depth=2))
        | set(wiki.category(SYNDICATED_CATEGORY))
    )
    print(
        f"[build] {len(candidates)} schedule listings, {len(category)} category pages "
        "(1980s animated series and first-run syndicated animation)",
        file=sys.stderr,
    )
    pages = wiki.pages([c[0] for c in candidates] + category, "shows")
    return assemble(pages, candidates, schedule_titles, schedules)


def assemble(
    pages: dict[str, dict],
    candidates: list[tuple[str, str, str, bool]],
    schedule_titles: dict[str, str],
    schedules: dict[str, dict],
) -> dict:
    """The graph from requested title -> page, in the sorted order Wiki.pages returns them."""
    scheduled = {c[0] for c in candidates}
    shows, airings, kept = [], [], set()
    for requested, page in pages.items():
        if page["title"] in kept or not is_series_page(page["title"]):
            continue
        box = infobox(page["wikitext"])
        if not is_animated(page["categories"], box):
            continue
        record = show_record(
            page["title"], page["wikitext"], page["categories"], page.get("revid")
        )
        if requested not in scheduled and not aired_in_80s(record, page["categories"]):
            continue
        kept.add(page["title"])
        shows.append(record)
    resolved = {t: p["title"] for t, p in pages.items()}
    for title, net, season, saturday in candidates:
        if resolved.get(title) in kept:
            airings.append((resolved[title], net, season, saturday))
    if not shows:
        raise CartoonsError("0 shows kept; the parsing or the filter is broken")
    graph = build_graph(shows, airings)
    graph["provenance"] = {
        "schedules": {
            s: {"title": t, "revid": schedules[t].get("revid")}
            for s, t in schedule_titles.items()
        },
        "category": ANIMATED_CATEGORY,
        "license": "Facts derived from English Wikipedia, CC BY-SA 4.0",
    }
    return graph


def recorded_pages(
    show_revids: dict[str, int],
    revisions: dict[int, dict],
    listing_ids: dict[str, int],
) -> dict[str, dict]:
    """Requested title -> page, as build met them, from the revisions a graph records.

    Each page takes its recorded key as its title, so a page renamed since the build keeps
    its key. A page is requested under its key (as a category member is) and under every
    schedule link whose page id is its own; build met them in sorted order.
    """
    by_pageid = {revisions[r]["pageid"]: key for key, r in show_revids.items()}
    requested = {key: key for key in show_revids}
    for title, pageid in listing_ids.items():
        if pageid in by_pageid:
            requested[title] = by_pageid[pageid]
    return {
        title: {**revisions[show_revids[key]], "title": key}
        for title, key in sorted(requested.items())
    }


def rebuild(wiki: Wiki, recorded: dict) -> dict:
    """The graph built again from the schedule and show revisions a graph.json records."""
    schedule_titles = {s: v["title"] for s, v in recorded["provenance"]["schedules"].items()}
    schedule_revids = {
        v["title"]: v["revid"] for v in recorded["provenance"]["schedules"].values()
    }
    show_revids = {
        n["key"]: n["props"]["revid"] for n in recorded["nodes"] if n["label"] == "Show"
    }
    revisions = wiki.revisions(
        list(schedule_revids.values()) + list(show_revids.values()), "revisions"
    )
    schedules = {t: revisions[r] for t, r in schedule_revids.items()}
    candidates = schedule_listings(schedule_titles, schedules)
    # A link naming a recorded key reached that page at build time; any other link is
    # resolved to its page id, which survives a rename.
    listings = {c[0] for c in candidates}
    listing_ids = {
        t: revisions[show_revids[t]]["pageid"] for t in listings if t in show_revids
    }
    listing_ids |= wiki.page_ids([t for t in listings if t not in show_revids], "listings")
    print(
        f"[rebuild] {len(candidates)} schedule listings, {len(show_revids)} recorded shows",
        file=sys.stderr,
    )
    graph = assemble(
        recorded_pages(show_revids, revisions, listing_ids),
        candidates,
        schedule_titles,
        schedules,
    )
    kept = sum(n["label"] == "Show" for n in graph["nodes"])
    if kept != len(show_revids):
        print(
            f"[rebuild] the filters kept {kept} of the {len(show_revids)} recorded shows",
            file=sys.stderr,
        )
    return graph


def graph_text(graph: dict) -> str:
    return json.dumps(graph, indent=1, ensure_ascii=False) + "\n"


LABELS = [
    "Show",
    "Person",
    "Studio",
    "Network",
    "Season",
    "Character",
    "Source",
    "Maker",
    "Genre",
]


RELATE_PIN = "relate-db==1.6.0"


def export_statements(graph: dict) -> list[tuple[str, dict]]:
    """(Cypher, parameters) that write the graph into an empty Relate store, in order."""
    statements: list[tuple[str, dict]] = [
        (
            f"CREATE CONSTRAINT cartoon_{label.lower()}_key IF NOT EXISTS "
            f"FOR (n:{label}) REQUIRE n.key IS UNIQUE",
            {},
        )
        for label in LABELS
    ]
    by_label: dict[str, list[dict]] = {}
    for n in graph["nodes"]:
        if n["label"] not in LABELS:
            raise CartoonsError(f"node label {n['label']!r} is not one of {LABELS}")
        by_label.setdefault(n["label"], []).append(
            {"key": n["key"], "props": n["props"]}
        )
    for label, rows in sorted(by_label.items()):
        statements.append(
            (
                f"UNWIND $rows AS row MERGE (n:{label} {{key: row.key}}) SET n += row.props",
                {"rows": rows},
            )
        )
    groups: dict[tuple, list[dict]] = {}
    for r in graph["rels"]:
        if not re.fullmatch(r"[A-Z_]+", r["type"]):
            raise CartoonsError(f"relationship type {r['type']!r} is not a plain name")
        groups.setdefault((r["type"], r["from_label"], r["to_label"]), []).append(
            {"a": r["from"], "b": r["to"], "props": r["props"]}
        )
    for (kind, fl, tl), rows in sorted(groups.items()):
        for j in range(0, len(rows), 2000):
            statements.append(
                (
                    f"UNWIND $rows AS row MATCH (a:{fl} {{key: row.a}}) MATCH (b:{tl} {{key: row.b}}) "
                    f"MERGE (a)-[r:{kind}]->(b) SET r += row.props",
                    {"rows": rows[j : j + 2000]},
                )
            )
    return statements


def export(graph: dict, store: Path) -> tuple[int, int]:
    """Write the graph to a fresh single-file Relate store; returns (nodes, relationships)."""
    try:
        import relate
    except ImportError:
        raise CartoonsError(
            f"the relate package is not installed; run with `uv run --no-project --with {RELATE_PIN}`"
        ) from None
    # A .rl suffix makes Relate create a single-file store. The store is built beside the
    # target and moved over it only once its counts check out, so a failed export leaves the
    # previous store in place.
    partial = store.with_name(f".{store.stem}.partial.rl")
    partial.unlink(missing_ok=True)
    store.parent.mkdir(parents=True, exist_ok=True)
    statements = export_statements(graph)
    conn = relate.connect(str(partial))
    try:
        started = time.monotonic()
        for i, (cypher, params) in enumerate(statements, 1):
            conn.execute(cypher, params)
            progress("export", i, len(statements), started)
        nodes = conn.execute("MATCH (n) RETURN count(n) AS n").fetchall()[0]["n"]
        rels = conn.execute("MATCH ()-[r]->() RETURN count(r) AS n").fetchall()[0]["n"]
    finally:
        conn.close()
    if (nodes, rels) != (len(graph["nodes"]), len(graph["rels"])):
        raise CartoonsError(
            f"{partial} holds {nodes} nodes and {rels} relationships; graph.json has "
            f"{len(graph['nodes'])} and {len(graph['rels'])}"
        )
    os.replace(partial, store)
    return nodes, rels


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["build", "rebuild", "export"])
    args = parser.parse_args(argv)
    try:
        if args.command != "build" and not OUT.exists():
            raise CartoonsError(f"{OUT.relative_to(REPO)} is missing; run build first")
        if args.command in ("build", "rebuild"):
            if args.command == "build":
                graph = build(Wiki(CACHE))
            else:
                graph = rebuild(Wiki(CACHE), json.loads(OUT.read_text(encoding="utf-8")))
            OUT.parent.mkdir(parents=True, exist_ok=True)
            OUT.write_text(graph_text(graph), encoding="utf-8")
            counts: dict[str, int] = {}
            for n in graph["nodes"]:
                counts[n["label"]] = counts.get(n["label"], 0) + 1
            print(
                f"[{args.command}] wrote {OUT.relative_to(REPO)}: {counts}, "
                f"{len(graph['rels'])} relationships"
            )
        else:
            nodes, rels = export(json.loads(OUT.read_text()), STORE)
            print(
                f"[export] wrote {STORE.relative_to(REPO)}: {nodes} nodes, {rels} relationships"
            )
    except CartoonsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
