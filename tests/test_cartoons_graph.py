# ABOUTME: Unit tests for the 1980s cartoons graph builder's wikitext parsing, graph derivation and export statements.
# ABOUTME: Fixtures are trimmed real wikitext shapes; no network, Wikipedia or Relate store is touched.
import contextlib
import io
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import cartoons_graph as cg  # noqa: E402

SCHEDULE = """==Schedule==
===Saturday===
{| class="wikitable"
| ''[[The Smurfs (1981 TV series)|The Smurfs]]''
| ''[[Saturday Supercade]]''
|}
===Sunday===
| ''[[Meet the Press]]''
==By network==
===[[American Broadcasting Company|ABC]]===
{{col-begin}}
'''Returning series'''
*''[[The Littles]]''
*''[[General Hospital]]''
'''New Series'''
*'''''[[Mighty Orbots]]'''''
'''Not Returning From 1983-84'''
*''[[Pac-Man (TV series)|Pac-Man]]''
{{col-end}}

===[[CBS]]===
'''Returning series'''
*''[[Saturday Supercade]]''
===[[NBC]]===
'''New series'''
*''[[The Smurfs (1981 TV series)|The Smurfs]]'' {{small|(reruns)}}
==See also==
"""

ARTICLE = """{{Short description|American animated series}}
{{Infobox television
| image = [[File:Logo.png|250px]]
| genre = [[Animation|Animated]] [[Science fiction]]
| creator = [[Bob Budiansky]]
| based_on = {{based on|[[Transformers (toy line)|Transformers]]|[[Hasbro]]}}
| voices = {{plainlist|
* [[Peter Cullen]]
* [[Frank Welker]]
* Chris Latta
}}
| composer = [[Johnny Douglas (composer)|Johnny Douglas]]
| network = [[First-run syndication|Syndication]]
| company = [[Sunbow Productions]]<br />[[Marvel Productions]]<br>[[Toei Animation]]
| num_episodes = 98<ref>cite</ref>
| first_aired = {{Start date|1984|9|17}}
| last_aired = {{End date|1987|11|11}}
}}
'''''The Transformers''''' is an animated series.

== Voice cast ==
* [[Peter Cullen]] as [[Optimus Prime]], Ironhide
* [[Frank Welker]] as [[Megatron]], Soundwave
* [[Grimlock]] (voiced by [[Gregg Berger]])
* Starscream – voiced by Chris Latta
* Narrator – [[Victor Caroli]]

== Production ==
* [[Someone Else]] as a producer note that is not cast
"""


def transformers_graph() -> dict:
    show = cg.show_record("The Transformers (TV series)", ARTICLE, [], revid=123)
    return cg.build_graph(
        [show],
        airings=[("The Transformers (TV series)", "Syndication", "1984–85", False)],
    )


class ScheduleTest(unittest.TestCase):
    def test_by_network_keeps_current_season_and_drops_not_returning(self):
        nets = cg.by_network(SCHEDULE)
        self.assertEqual(nets["ABC"], ["The Littles", "General Hospital", "Mighty Orbots"])
        self.assertEqual(nets["CBS"], ["Saturday Supercade"])
        self.assertEqual(nets["NBC"], ["The Smurfs (1981 TV series)"])

    def test_section_links_reads_only_the_named_section(self):
        self.assertEqual(
            cg.section_links(SCHEDULE, "Saturday"),
            {"The Smurfs (1981 TV series)", "Saturday Supercade"},
        )


class ArticleTest(unittest.TestCase):
    def setUp(self):
        self.box = cg.infobox(ARTICLE)

    def test_infobox_is_brace_aware(self):
        self.assertTrue(self.box["num_episodes"].startswith("98"))
        self.assertIn("Chris Latta", self.box["voices"])
        self.assertEqual(self.box["company"].count("[["), 3)

    def test_names_prefers_link_targets_and_keeps_plain_items(self):
        self.assertEqual(
            cg.names(self.box["voices"]), ["Peter Cullen", "Frank Welker", "Chris Latta"]
        )
        self.assertEqual(
            cg.names(self.box["company"]),
            ["Sunbow Productions", "Marvel Productions", "Toei Animation"],
        )
        self.assertEqual(cg.names(self.box["composer"]), ["Johnny Douglas (composer)"])

    def test_years_from_date_templates(self):
        self.assertEqual(cg.year(self.box["first_aired"]), 1984)
        self.assertEqual(cg.year(self.box["last_aired"]), 1987)
        self.assertEqual(cg.number(self.box["num_episodes"]), 98)

    def test_cast_lines_parse_three_shapes_and_validate_dash_form(self):
        cast = cg.cast(ARTICLE, known_actors={"Peter Cullen", "Frank Welker", "Chris Latta"})
        self.assertIn(("Peter Cullen", "Optimus Prime", "Optimus Prime"), cast)
        self.assertIn(("Peter Cullen", "Ironhide", None), cast)
        self.assertIn(("Frank Welker", "Megatron", "Megatron"), cast)
        self.assertIn(("Gregg Berger", "Grimlock", "Grimlock"), cast)
        self.assertIn(("Chris Latta", "Starscream", None), cast)
        # A dash line whose actor is not in the infobox is ambiguous and dropped;
        # lines outside a cast section are never read.
        self.assertFalse(any(a == "Victor Caroli" for a, _, _ in cast))
        self.assertFalse(any(a == "Someone Else" for a, _, _ in cast))

    def test_cast_drops_generic_credits(self):
        text = "== Cast ==\n* [[Frank Welker]] as Additional voices, Announcer #2, Alien #1, Narrator\n"
        self.assertEqual(cg.cast(text, set()), [])

    def test_cast_splits_characters_only_outside_links_and_templates(self):
        text = (
            "== Cast ==\n"
            "* [[Russi Taylor]] as [[Huey, Dewey, and Louie Duck]] and Webby Vanderquack\n"
            "* [[John Erwin]] as [[He-Man|He-Man / Prince Adam]], [[Beast Man]], Plundor\n"
            "* [[Bettina Bush]] as Megan{{efn|Although Megan's surname, Williams, appears in "
            "the guide, it has never been used.}}\n"
            "* '''[[ALF (character)|Gordon (Gordo) Shumway / ALF]]''' (voiced by "
            "[[Paul Fusco]]) – The protagonist.\n"
        )
        self.assertEqual(
            cg.cast(text, set()),
            [
                ("Russi Taylor", "Huey, Dewey, and Louie Duck", "Huey, Dewey, and Louie Duck"),
                ("Russi Taylor", "Webby Vanderquack", None),
                ("John Erwin", "He-Man / Prince Adam", "He-Man"),
                ("John Erwin", "Beast Man", "Beast Man"),
                ("John Erwin", "Plundor", None),
                ("Bettina Bush", "Megan", None),
                ("Paul Fusco", "Gordon Shumway / ALF", "ALF (character)"),
            ],
        )

    def test_cast_link_to_a_section_of_a_page_is_not_the_characters_own_page(self):
        text = (
            "== Cast ==\n"
            "* [[Marvin Goldhar]] as [[List of Archie Comics characters#Mr. Waldo Weatherbee|"
            "Mr. Weatherbee]]\n"
            "* [[Linda Sorenson]] as [[List of Archie Comics characters#Miss Geraldine Grundy|"
            "Miss Grundy]]\n"
            "* [[Mandrake the Magician#Supporting|Lothar]] (voiced by [[Buster Jones]])\n"
        )
        self.assertEqual(
            cg.cast(text, set()),
            [
                ("Marvin Goldhar", "Mr. Weatherbee", None),
                ("Linda Sorenson", "Miss Grundy", None),
                ("Buster Jones", "Lothar", None),
            ],
        )

    def test_cast_drops_a_parenthetical_before_splitting_characters(self):
        # A comma, "and", semicolon or colon inside parentheses never splits a character,
        # so no name keeps half of a parenthetical.
        text = (
            "== Cast ==\n"
            "* [[Wesley Eure]] as [[Land of the Lost characters#The Marshalls|Rick Marshall]] "
            "(seasons 1 and 2)\n"
            "* [[Mel Blanc]] as Dino, Cavemouse (\"Dino and Cavemouse\" segments), "
            "Barney Rubble\n"
            "* [[Greg Berg]] as [[Fozzie Bear|Adult Fozzie]] (looped dialogue, 1984); "
            "Oon (alternate: Ohn)\n"
            "* Tye (in \"Harvest of Doom\", voiced by [[Bob Ridgely]])\n"
        )
        self.assertEqual(
            cg.cast(text, set()),
            [
                ("Wesley Eure", "Rick Marshall", None),
                ("Mel Blanc", "Dino", None),
                ("Mel Blanc", "Cavemouse", None),
                ("Mel Blanc", "Barney Rubble", None),
                ("Greg Berg", "Adult Fozzie", "Fozzie Bear"),
                ("Greg Berg", "Oon", None),
                ("Bob Ridgely", "Tye", None),
            ],
        )

    def test_names_skip_links_to_a_section_of_the_same_page(self):
        self.assertEqual(cg.names("[[#Voice cast|See below]]"), [])
        self.assertEqual(cg.names("See [[#Voice cast and characters|Voices]]"), [])
        self.assertEqual(cg.names("([[#Force Five series|see below]])"), [])
        self.assertEqual(cg.names("[[Peter Cullen]]<br>[[#Cast|others]]"), ["Peter Cullen"])

    def test_names_keep_a_plain_item_that_starts_with_and(self):
        self.assertEqual(
            cg.names("Toei Animation<br>and Tokyo Dōga"), ["Toei Animation", "Tokyo Dōga"]
        )
        self.assertEqual(cg.names("[[Hasbro]]<br>& Takara"), ["Hasbro", "Takara"])
        self.assertEqual(cg.names("[[Hasbro]]<br>and<br>Takara"), ["Hasbro", "Takara"])
        self.assertEqual(cg.names("Jim Henson<br>and others"), ["Jim Henson"])
        self.assertNotIn("Partners", cg.names("Lafferty, Harwood, and Partners<br>Milktrain"))

    def test_names_keep_a_comma_run_ending_in_and_as_one_name_on_a_list_line(self):
        self.assertEqual(
            cg.names("Lafferty, Harwood, and Partners<br>Milktrain Productions"),
            ["Lafferty, Harwood, and Partners", "Milktrain Productions"],
        )
        self.assertEqual(
            cg.names("* Lafferty, Harwood, and Partners\n* Milktrain"),
            ["Lafferty, Harwood, and Partners", "Milktrain"],
        )
        # One line is a list of its own, and linked names are separate names.
        self.assertEqual(cg.names("Ann Lee, Bo Ray, and Cy Moe"), ["Ann Lee", "Bo Ray"])
        self.assertEqual(
            cg.names("[[Ann Lee]], [[Bo Ray]], and [[Cy Moe]]<br>Dee"),
            ["Ann Lee", "Bo Ray", "Cy Moe", "Dee"],
        )
        self.assertEqual(cg.names("Ann Lee, Bo Ray<br>Dee"), ["Ann Lee", "Bo Ray", "Dee"])

    def test_based_on_drops_infobox_prose(self):
        # A maker whose work is only described ("Characters") pairs with nothing.
        self.assertEqual(cg.based_on("''Characters'' by [[Nintendo]]"), [])
        self.assertEqual(cg.based_on("A concept by Anthony Paul Productions"), [])
        self.assertEqual(cg.based_on("{{based on|Characters|[[Doug Wildey]]}}"), [])
        pairs = cg.based_on(
            "{{ubl|'''Part 1'''|''[[Super Dimension Fortress Macross]]''|(by [[Studio Nue]])"
            "|'''Part 2'''|''[[Super Dimension Cavalry Southern Cross]]''}}"
        )
        self.assertEqual([w for w, _ in pairs], ["Super Dimension Fortress Macross"])
        self.assertNotIn("Part 2", pairs[0][1])
        self.assertEqual(
            cg.based_on("{{based on|''The Puppy Who Wanted a Boy''|[[Jane Thayer]]}}"),
            [("The Puppy Who Wanted a Boy", ["Jane Thayer"])],
        )

    def test_based_on_reads_the_based_on_and_basedon_spellings(self):
        self.assertEqual(
            cg.based_on("{{based_on|''[[The Muppet Show]]''|Jim Henson}}"),
            [("The Muppet Show", ["Jim Henson"])],
        )
        self.assertEqual(
            cg.based_on("{{based_on|''[[Garfield]]'' and ''[[U.S. Acres]]''|Jim Davis}}"),
            [("Garfield", ["Jim Davis"]), ("U.S. Acres", ["Jim Davis"])],
        )
        self.assertEqual(cg.based_on("{{basedon|Characters|[[Doug Wildey]]}}"), [])
        self.assertEqual(
            cg.based_on("{{Basedon|''[[Jonny Quest (TV series)|Jonny Quest]]''|[[Doug Wildey]]}}"),
            [("Jonny Quest (TV series)", ["Doug Wildey"])],
        )

    def test_based_on_pairs_each_template_with_its_own_makers(self):
        self.assertEqual(
            cg.based_on(
                "{{based_on|''[[Mandrake the Magician]]''<br>''[[Phantom (character)|The Phantom]]''"
                "|[[Lee Falk]]}}<br>{{based_on|''[[Flash Gordon]]''|[[Alex Raymond]]}}"
            ),
            [
                ("Mandrake the Magician", ["Lee Falk"]),
                ("Phantom (character)", ["Lee Falk"]),
                ("Flash Gordon", ["Alex Raymond"]),
            ],
        )
        self.assertEqual(
            cg.based_on(
                "{{Plainlist|\n"
                "* {{based_on|''[[Looney Tunes]]'' and ''[[Merrie Melodies]]''"
                "|[[Warner Bros. Cartoons|Warner Bros.]]}}\n"
                "* {{based_on|''[[Bugs Bunny]]''|[[Tex Avery]]<br />[[Chuck Jones]]}}\n}}"
            ),
            [
                ("Looney Tunes", ["Warner Bros. Cartoons"]),
                ("Merrie Melodies", ["Warner Bros. Cartoons"]),
                ("Bugs Bunny", ["Tex Avery", "Chuck Jones"]),
            ],
        )
        self.assertEqual(
            cg.based_on(
                "{{based on|[[The Flintstones]]||[[William Hanna]]|[[Joseph Barbera]]}}"
                "{{based on|[[Thing (Marvel Comics)|Thing]]||[[Stan Lee]]|[[Jack Kirby]]}}"
            ),
            [
                ("The Flintstones", ["William Hanna", "Joseph Barbera"]),
                ("Thing (Marvel Comics)", ["Stan Lee", "Jack Kirby"]),
            ],
        )

    def test_based_on_reads_by_inside_a_template_argument(self):
        self.assertEqual(
            cg.based_on("{{Based on|''[[Popeye (comic strip)|Popeye]]'', <small>by [[E. C. Segar]]</small>}}"),
            [("Popeye (comic strip)", ["E. C. Segar"])],
        )
        self.assertEqual(
            cg.based_on("[[Justice League]] <br> by [[Gardner Fox]]"),
            [("Justice League", ["Gardner Fox"])],
        )

    def test_based_on_reads_the_label_of_a_list_page_or_a_characters_link(self):
        self.assertEqual(
            cg.based_on("{{based on|''[[List of Pac-Man video games|Pac-Man]]''|[[Toru Iwatani]]}}"),
            [("Pac-Man", ["Toru Iwatani"])],
        )
        self.assertEqual(
            cg.based_on(
                "{{Based on|[[List of Scooby-Doo characters|Characters]]|[[Hanna-Barbera Productions]]}}"
            ),
            [],
        )
        self.assertEqual(
            cg.based_on(
                "{{based on|''[[Droopy]]''|[[Tex Avery]]}}"
                "{{based on|[[Metro-Goldwyn-Mayer cartoon studio|MGM Cartoon Studio characters]]}}"
            ),
            [("Droopy", ["Tex Avery"])],
        )

    def test_based_on_keeps_a_maker_whose_footnote_holds_an_equals_sign(self):
        self.assertEqual(
            cg.based_on(
                "{{based on|''[[Beast King GoLion|Beast King Go-Lion]]''"
                "|Toei Animation<br>and Tokyo Dōga{{efn|name=Un|Uncredited}}}}"
            ),
            [("Beast King GoLion", ["Toei Animation", "Tokyo Dōga"])],
        )
        self.assertEqual(cg.based_on("{{based on|[[Shmoo]]|author=[[Al Capp]]}}"), [("Shmoo", [])])

    def test_based_on_skips_a_work_named_after_a_possessive_maker(self):
        self.assertEqual(
            cg.based_on(
                "''[[Pink Panther (character)|The Pink Panther]]'' created by [[David H. DePatie]]"
                "<br>[[Friz Freleng]]<br />and<br />[[Blake Edwards]]'<br>"
                "[[The Pink Panther (film series)|films]]"
            ),
            [("Pink Panther (character)", ["David H. DePatie", "Friz Freleng", "Blake Edwards"])],
        )
        self.assertEqual(
            cg.based_on("''[[Masters of the Universe]]''<br />by [[Mattel]]''<br>[[Hasbro]]"),
            [("Masters of the Universe", ["Mattel", "Hasbro"])],
        )


class FilterTest(unittest.TestCase):
    def test_is_animated_uses_categories_or_genre(self):
        self.assertTrue(cg.is_animated(["Category:1980s American animated television series"], {}))
        self.assertTrue(cg.is_animated([], {"genre": "[[Animation|Animated]] comedy"}))
        self.assertFalse(
            cg.is_animated(["Category:American soap operas"], {"genre": "[[Soap opera]]"})
        )

    def test_network_and_genre_names_merge_variants_and_drop_noise(self):
        for raw in ("Syndicated", "First run syndication", "first-run syndication"):
            self.assertEqual(cg.network_name(raw), "Syndication")
        self.assertEqual(cg.network_name("The Disney Channel"), "Disney Channel")
        self.assertEqual(cg.network_name("American Broadcasting Company"), "ABC")
        self.assertIsNone(cg.network_name("Disney DVD"))
        self.assertIsNone(cg.network_name("Disney+"))
        self.assertEqual(cg.genre_name("Children's television series"), "Children's")
        self.assertEqual(cg.genre_name("Comedy-drama"), cg.genre_name("Comedy drama"))
        self.assertIsNone(cg.genre_name("Cartoon series"))

    def test_is_series_page_drops_season_and_list_pages(self):
        self.assertTrue(cg.is_series_page("Teenage Mutant Ninja Turtles (1987 TV series)"))
        self.assertFalse(
            cg.is_series_page("Teenage Mutant Ninja Turtles (1987 TV series) season 1")
        )
        self.assertFalse(cg.is_series_page("List of DuckTales episodes"))

    def test_aired_in_80s_uses_years_then_debut_categories(self):
        self.assertTrue(cg.aired_in_80s({"first_year": 1983, "last_year": 1985}, []))
        self.assertTrue(cg.aired_in_80s({"first_year": 1977, "last_year": 1984}, []))
        self.assertFalse(cg.aired_in_80s({"first_year": 1992, "last_year": 1995}, []))
        self.assertFalse(cg.aired_in_80s({"first_year": 1975, "last_year": 1978}, []))
        debut = ["Category:1986 American animated television series debuts"]
        self.assertTrue(cg.aired_in_80s({"first_year": None, "last_year": None}, debut))
        self.assertFalse(cg.aired_in_80s({"first_year": None, "last_year": None}, []))


class BuildGraphTest(unittest.TestCase):
    def test_build_graph_links_shows_people_studios_and_characters(self):
        graph = transformers_graph()
        keys = {(n["label"], n["key"]) for n in graph["nodes"]}
        self.assertIn(("Show", "The Transformers (TV series)"), keys)
        self.assertIn(("Person", "Frank Welker"), keys)
        self.assertIn(("Studio", "Sunbow Productions"), keys)
        self.assertIn(("Character", "Megatron"), keys)
        # An unlinked character is scoped to its show so equal names never merge.
        self.assertIn(("Character", "Ironhide @ The Transformers (TV series)"), keys)
        self.assertIn(("Source", "Transformers (toy line)"), keys)
        rels = {(r["type"], r["from"], r["to"]) for r in graph["rels"]}
        self.assertIn(("VOICED_IN", "Frank Welker", "The Transformers (TV series)"), rels)
        self.assertIn(("VOICES", "Frank Welker", "Megatron"), rels)
        self.assertIn(("APPEARS_IN", "Megatron", "The Transformers (TV series)"), rels)
        self.assertIn(("PRODUCED_BY", "The Transformers (TV series)", "Toei Animation"), rels)
        self.assertIn(("CREATED", "Bob Budiansky", "The Transformers (TV series)"), rels)
        self.assertIn(("BASED_ON", "The Transformers (TV series)", "Transformers (toy line)"), rels)
        self.assertIn(("AIRED_ON", "The Transformers (TV series)", "Syndication"), rels)
        # Hasbro is the toy line's maker, not a source work, so it is not a Source node.
        self.assertNotIn(("Source", "Hasbro"), keys)

    def test_each_source_is_made_by_its_own_makers_only(self):
        article = (
            "{{Infobox television\n"
            "| based_on = {{based_on|''[[Mandrake the Magician]]''<br>''[[Phantom (character)|The Phantom]]''"
            "|[[Lee Falk]]}}<br>{{based_on|''[[Flash Gordon]]''|[[Alex Raymond]]}}\n"
            "}}\n"
        )
        show = cg.show_record("Defenders of the Earth", article, [], revid=1)
        graph = cg.build_graph([show], airings=[])
        keys = {(n["label"], n["key"]) for n in graph["nodes"]}
        rels = {(r["type"], r["from"], r["to"]) for r in graph["rels"]}
        self.assertIn(("BASED_ON", "Defenders of the Earth", "Flash Gordon"), rels)
        self.assertIn(("MADE_BY", "Flash Gordon", "Alex Raymond"), rels)
        self.assertNotIn(("MADE_BY", "Flash Gordon", "Lee Falk"), rels)
        self.assertIn(("MADE_BY", "Phantom (character)", "Lee Falk"), rels)
        self.assertNotIn(("MADE_BY", "Phantom (character)", "Alex Raymond"), rels)
        self.assertNotIn(("Source", "Alex Raymond"), keys)
        self.assertNotIn(("Source", "Lee Falk"), keys)

    def test_characters_linked_into_one_list_page_keep_their_own_nodes(self):
        article = (
            "== Cast ==\n"
            "* [[Marvin Goldhar]] as [[List of Archie Comics characters#Mr. Waldo Weatherbee|"
            "Mr. Weatherbee]]\n"
            "* [[Linda Sorenson]] as [[List of Archie Comics characters#Miss Geraldine Grundy|"
            "Miss Grundy]]\n"
        )
        graph = cg.build_graph([cg.show_record("The New Archies", article, [])], [])
        chars = {n["key"]: n["props"]["name"] for n in graph["nodes"] if n["label"] == "Character"}
        self.assertEqual(
            chars,
            {
                "Mr. Weatherbee @ The New Archies": "Mr. Weatherbee",
                "Miss Grundy @ The New Archies": "Miss Grundy",
            },
        )
        rels = {(r["type"], r["from"], r["to"]) for r in graph["rels"]}
        self.assertIn(("VOICES", "Linda Sorenson", "Miss Grundy @ The New Archies"), rels)
        self.assertIn(("VOICES", "Marvin Goldhar", "Mr. Weatherbee @ The New Archies"), rels)

    def test_characters_linked_into_one_group_page_keep_their_own_nodes(self):
        article = (
            "== Characters ==\n"
            "** '''[[Bebop and Rocksteady|Rocksteady]]''' (voiced by [[Cam Clarke]]) – One of "
            "Shredder's incompetent, oafish henchmen.\n"
            "** '''[[Bebop and Rocksteady|Bebop]]''' (voiced by [[Barry Gordon]] in most "
            "episodes) – An African-American male with a mohawk.\n"
        )
        show = cg.show_record("Teenage Mutant Ninja Turtles (1987 TV series)", article, [])
        graph = cg.build_graph([show], [])
        chars = {n["key"]: n["props"]["name"] for n in graph["nodes"] if n["label"] == "Character"}
        self.assertEqual(
            chars,
            {
                "Rocksteady @ Teenage Mutant Ninja Turtles (1987 TV series)": "Rocksteady",
                "Bebop @ Teenage Mutant Ninja Turtles (1987 TV series)": "Bebop",
            },
        )
        rels = {(r["type"], r["from"], r["to"]) for r in graph["rels"]}
        self.assertIn(
            ("VOICES", "Cam Clarke", "Rocksteady @ Teenage Mutant Ninja Turtles (1987 TV series)"),
            rels,
        )
        self.assertIn(
            ("VOICES", "Barry Gordon", "Bebop @ Teenage Mutant Ninja Turtles (1987 TV series)"),
            rels,
        )

    def test_one_character_linked_under_two_names_keeps_one_node(self):
        # Baby Kermit and Adult Kermit share "Kermit" with each other and the page, and the
        # other show's Kermit the Frog links the same page, so all three are one character.
        babies = (
            "== Cast ==\n"
            "* [[Frank Welker]] as [[Kermit the Frog|Baby Kermit]], [[Kermit the Frog|Adult "
            "Kermit]], [[Beaker (Muppet)|Baby Beaker]]\n"
        )
        monsters = "== Cast ==\n*[[Jim Henson]] as [[Kermit the Frog]] and [[Dr. Teeth]]\n"
        graph = cg.build_graph(
            [
                cg.show_record("Muppet Babies (1984 TV series)", babies, []),
                cg.show_record("Little Muppet Monsters", monsters, []),
            ],
            [],
        )
        chars = {n["key"] for n in graph["nodes"] if n["label"] == "Character"}
        self.assertEqual(chars, {"Kermit the Frog", "Beaker (Muppet)", "Dr. Teeth"})
        rels = {(r["type"], r["from"], r["to"]) for r in graph["rels"]}
        self.assertIn(("APPEARS_IN", "Kermit the Frog", "Muppet Babies (1984 TV series)"), rels)
        self.assertIn(("APPEARS_IN", "Kermit the Frog", "Little Muppet Monsters"), rels)

    def test_one_character_reads_shared_words_and_the_page_name(self):
        self.assertTrue(cg.one_character("Kermit the Frog", {"Baby Kermit", "Adult Kermit"}))
        self.assertTrue(cg.one_character("Baby Pac-Man", {"Pac-Baby"}))
        # An alter ego: one of the names is the page's own name.
        self.assertTrue(cg.one_character("He-Man", {"He-Man", "Prince Adam"}))
        self.assertFalse(cg.one_character("Chip 'n' Dale", {"Chip", "Dale"}))
        self.assertFalse(
            cg.one_character("Ghosts (Pac-Man)", {"Inky", "Blinky", "Pinky", "Clyde", "Sue"})
        )
        # A family surname the page holds only in the plural names the group's members.
        self.assertFalse(
            cg.one_character(
                "The Frankenstones", {"Hidea Frankenstone", "Frank Frankenstone"}
            )
        )

    def test_show_carries_its_page_and_revision(self):
        graph = transformers_graph()
        show = next(n for n in graph["nodes"] if n["label"] == "Show")
        self.assertEqual(
            show["props"]["url"], "https://en.wikipedia.org/wiki/The_Transformers_%28TV_series%29"
        )
        self.assertEqual(show["props"]["revid"], 123)
        voiced = next(r for r in graph["rels"] if r["type"] == "VOICED_IN")
        self.assertEqual(voiced["props"]["source"], show["props"]["url"])


class RebuildTest(unittest.TestCase):
    # A recorded show whose page was renamed after the build: its revision now reports the new
    # title, and a schedule links it through a redirect that resolves to the same page id.
    REVISIONS = {
        11: {"title": "The Littles", "pageid": 1, "revid": 11, "wikitext": ARTICLE,
             "categories": []},
        22: {"title": "Mighty Orbots (TV series)", "pageid": 2, "revid": 22, "wikitext": ARTICLE,
             "categories": []},
    }

    def test_recorded_pages_map_revisions_back_to_their_recorded_keys(self):
        pages = cg.recorded_pages(
            {"The Littles": 11, "Mighty Orbots": 22},
            self.REVISIONS,
            {"Mighty Orbots": 2, "Orbots": 2, "General Hospital": 9},
        )
        # Every requested title in sorted order, as Wiki.pages returns them to build.
        self.assertEqual(list(pages), ["Mighty Orbots", "Orbots", "The Littles"])
        self.assertEqual(pages["Orbots"]["title"], "Mighty Orbots")
        self.assertEqual(pages["Mighty Orbots"]["revid"], 22)
        self.assertEqual(pages["The Littles"]["title"], "The Littles")
        self.assertNotIn("General Hospital", pages)

    def test_assemble_credits_airings_to_the_recorded_key(self):
        titles = {"1984–85": "1984–85 schedule"}
        schedules = {"1984–85 schedule": {"wikitext": SCHEDULE, "revid": 5}}
        candidates = cg.schedule_listings(titles, schedules)
        pages = cg.recorded_pages(
            {"The Littles": 11, "Mighty Orbots": 22},
            self.REVISIONS,
            {"The Littles": 1, "Mighty Orbots": 2},
        )
        graph = cg.assemble(pages, candidates, titles, schedules)
        shows = {n["key"] for n in graph["nodes"] if n["label"] == "Show"}
        self.assertEqual(shows, {"The Littles", "Mighty Orbots"})
        aired = {(r["from"], r["to"]) for r in graph["rels"] if r["type"] == "AIRED_IN"}
        self.assertEqual(aired, {("The Littles", "1984–85"), ("Mighty Orbots", "1984–85")})
        self.assertEqual(
            graph["provenance"]["schedules"], {"1984–85": {"title": "1984–85 schedule", "revid": 5}}
        )


class ExportStatementsTest(unittest.TestCase):
    def setUp(self):
        self.graph = transformers_graph()
        self.statements = cg.export_statements(self.graph)

    def test_constraints_come_first_one_per_label(self):
        constraints = [c for c, _ in self.statements if c.startswith("CREATE CONSTRAINT")]
        self.assertEqual(len(constraints), len(cg.LABELS))
        self.assertEqual([c for c, _ in self.statements[: len(cg.LABELS)]], constraints)
        self.assertIn(
            "CREATE CONSTRAINT cartoon_show_key IF NOT EXISTS FOR (n:Show) REQUIRE n.key IS UNIQUE",
            constraints,
        )

    def test_every_node_and_relationship_is_written_once(self):
        node_rows = [
            row
            for c, p in self.statements
            if c.startswith("UNWIND") and "MERGE (n:" in c
            for row in p["rows"]
        ]
        rel_rows = [
            row for c, p in self.statements if "MERGE (a)-[r:" in c for row in p["rows"]
        ]
        self.assertEqual(len(node_rows), len(self.graph["nodes"]))
        self.assertEqual(len(rel_rows), len(self.graph["rels"]))

    def test_nodes_are_written_before_relationships(self):
        kinds = ["rel" if "MERGE (a)-[r:" in c else "other" for c, _ in self.statements]
        self.assertEqual(kinds, sorted(kinds, key=lambda k: k == "rel"))

    def test_relationship_statement_names_its_labels_and_type(self):
        self.assertIn(
            "UNWIND $rows AS row MATCH (a:Person {key: row.a}) MATCH (b:Character {key: row.b}) "
            "MERGE (a)-[r:VOICES]->(b) SET r += row.props",
            [c for c, _ in self.statements],
        )

    def test_large_groups_are_split_into_batches_of_2000(self):
        graph = {
            "nodes": [],
            "rels": [
                {"type": "VOICED_IN", "from_label": "Person", "from": f"p{i}",
                 "to_label": "Show", "to": "s", "props": {}}
                for i in range(4500)
            ],
        }
        sizes = [len(p["rows"]) for c, p in cg.export_statements(graph) if "rows" in p]
        self.assertEqual(sizes, [2000, 2000, 500])

    def test_unknown_label_and_odd_type_are_refused(self):
        with self.assertRaisesRegex(cg.CartoonsError, "not one of"):
            cg.export_statements(
                {"nodes": [{"label": "Robot", "key": "x", "props": {}}], "rels": []}
            )
        with self.assertRaisesRegex(cg.CartoonsError, "not a plain name"):
            cg.export_statements(
                {"nodes": [], "rels": [{"type": "X]->() DETACH DELETE (", "from_label": "Show",
                                        "from": "a", "to_label": "Show", "to": "b", "props": {}}]}
            )


class MainTest(unittest.TestCase):
    def test_export_without_graph_json_fails_with_a_clear_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = pathlib.Path(tmp) / "graph.json"
            err = io.StringIO()
            with mock.patch.object(cg, "OUT", missing), mock.patch.object(
                cg, "REPO", pathlib.Path(tmp)
            ), contextlib.redirect_stderr(err):
                code = cg.main(["export"])
        self.assertEqual(code, 1)
        self.assertEqual(err.getvalue(), "error: graph.json is missing; run build first\n")

    def test_rebuild_without_graph_json_fails_with_a_clear_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = pathlib.Path(tmp) / "graph.json"
            err = io.StringIO()
            with mock.patch.object(cg, "OUT", missing), mock.patch.object(
                cg, "REPO", pathlib.Path(tmp)
            ), contextlib.redirect_stderr(err):
                code = cg.main(["rebuild"])
        self.assertEqual(code, 1)
        self.assertEqual(err.getvalue(), "error: graph.json is missing; run build first\n")


if __name__ == "__main__":
    unittest.main()
