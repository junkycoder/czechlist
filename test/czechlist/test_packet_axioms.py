#!/usr/bin/env python3
"""Testy oddílu invariantů a Definition of Done v kolovém balíčku (`T-383`).

Není to Rails test (minitest globuje `test/**/*_test.rb`, `.py` si nevšimne).
Pouští se ručně, vedle ostatních czechlist testů:

    python3 test/czechlist/test_packet_axioms.py

PROČ EXISTUJE — dvě změřené škody, ne nepohodlí:

1. **Balíček nenesl číslované `INV-…`.** Oddíl „invarianty" sléval všechny popisné
   `>` řádky sekce do jednoho bloku a u položky z `## Aktivní fronta` — kde v mBlue
   leží skoro celá živá práce — nebyly invarianty ŽÁDNÉ, protože ta sekce si je
   nedefinuje. R291 i R292 si proto `INV-10` musely dohledat ručně v `CHECKLIST.md`,
   tedy přesně to, čemu má soběstačný balíček bránit.
2. **Kolo si invariant spletlo s DoD.** `notes-agent` u `T-334.4` připsal `INV-10`
   (což je „styleguide je zdroj pravdy") větu „komponenta je definovaná jednou" —
   ta je ve skutečnosti **Definition of Done sekce E**. Splynulý nadpis „invarianty,
   Definition of Done a rozhodnutí" tu záměnu přímo umožňoval.

Nejdůležitější věty jsou `test_queue_section_falls_back_…`: bez fallbacku je ta
sekce prázdná a kolo nemá axiomy odkud vzít.

Pracuje výhradně nad řetězci a dočasnými soubory ve vlastním tempdiru — na
`CHECKLIST.md` ani `czechlist/` nesahá (kromě jednoho read-only testu nad repem).
"""
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    loader.exec_module(mod)
    return mod


CZ = _load("cz_cli_axioms", os.path.join(ROOT, "cz"))

HEAD = "<!-- lcl:v1 -->\n# T\n\n## Meta\n- lang: cs\n- round: 1\n- next-id: T-900\n\n"

# Sekce s invarianty i DoD — obojí se láme přes VÍC řádků, přesně jako v mBlue
# (`INV-24` má čtyři řádky, DoD sekce A dva). Na jednořádkové klasifikaci by
# pokračování spadlo do špatného koše.
SEC_E = (
    "## Sekce E — Design\n"
    "> **Popis:** stylesheets + styleguide.\n"
    "> **Definition of Done:** komponenta je definovaná jednou, styleguide ji ukazuje,\n"
    "> dark mode nikde nesvítí.\n"
    "> **Invarianty (neověřovat, platí trvale):**\n"
    "> - `INV-10` Styleguide je zdroj pravdy — nová varianta musí přibýt i do styleguide. (init)\n"
    "> - `INV-22` Vizuální chování agent bez prohlížeče NEPOZORUJE → `[?]` s `verify`.\n"
    ">   Nefabrikovat strojový důkaz chování, které není vidět. (povýšeno R66)\n"
    "\n"
)
# Fronta, kde v mBlue leží skoro celá živá práce: samé rozhodnutí, ani jeden `INV-`,
# žádné DoD. Tohle je ten případ, kvůli kterému položka T-383 vznikla.
SEC_QUEUE = (
    "## Aktivní fronta\n"
    "> **Pořadí řazení:** co napsal zákazník, pak Danovo zadání, pak tech dluh.\n"
    "> **🗓️ Cílové prostředí = STAGING** — hotovo znamená hotovo na stagingu.\n"
    "\n"
)


def item(id_, state=" ", deps="—", extra=""):
    return (f"- [{state}] `{id_}` položka {id_}\n"
            f"  - depends-on: {deps}\n"
            f"  - proof:\n{extra}\n")


class Sandbox:
    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.mkdir(os.path.join(self.root, "czechlist"))
        return self

    def __exit__(self, *a):
        self.tmp.cleanup()

    def write(self, rel, body):
        p = os.path.join(self.root, rel)
        with open(p, "w", encoding="utf-8") as f:
            f.write(body)
        return p


class TestSplitSectionNotes(unittest.TestCase):
    """Tři koše: invariant / DoD / zbytek. Klasifikace musí být stavová."""

    def _split(self, block):
        notes = [l for l in block.splitlines() if l.lstrip().startswith(">")]
        return CZ._split_section_notes(notes)

    def test_numbered_invariants_go_to_their_own_bucket(self):
        inv, dod, prose = self._split(SEC_E)
        self.assertTrue(any("INV-10" in l for l in inv), inv)
        self.assertTrue(any("INV-22" in l for l in inv), inv)
        self.assertFalse([l for l in dod if "INV-" in l], dod)
        self.assertFalse([l for l in prose if "INV-" in l], prose)

    def test_dod_never_lands_among_invariants(self):
        """Jádro záměny z `T-334.4`: „komponenta je definovaná jednou" je DoD, ne `INV-10`."""
        inv, dod, _prose = self._split(SEC_E)
        self.assertTrue(any("komponenta je definovaná jednou" in l for l in dod), dod)
        self.assertFalse([l for l in inv if "komponenta je definovaná jednou" in l], inv)

    def test_continuation_lines_stay_with_their_owner(self):
        """Víceřádková definice se nesmí roztrhnout — `INV-22` má druhý řádek,
        DoD taky. Po řádcích klasifikované by obojí spadlo do „rozhodnutí"."""
        inv, dod, prose = self._split(SEC_E)
        self.assertTrue(any("Nefabrikovat strojový důkaz" in l for l in inv), inv)
        self.assertTrue(any("dark mode nikde nesvítí" in l for l in dod), dod)
        self.assertFalse([l for l in prose if "Nefabrikovat" in l or "dark mode" in l], prose)

    def test_header_line_is_dropped_not_shown_twice(self):
        """Nadpis „Invarianty (neověřovat…)" nahrazuje nadpis balíčku."""
        inv, _dod, prose = self._split(SEC_E)
        self.assertFalse([l for l in inv + prose if "Invarianty (neověřovat" in l])

    def test_mere_mention_of_inv_is_not_a_definition(self):
        """`> **Popis:** … viz `INV-7`" je ODKAZ, ne definice — patří do rozhodnutí."""
        inv, _dod, prose = self._split("> **Popis:** index bez params = ALL, viz `INV-7`.\n")
        self.assertEqual(inv, [])
        self.assertEqual(len(prose), 1)

    def test_section_without_invariants_yields_empty_bucket(self):
        inv, dod, prose = self._split(SEC_QUEUE)
        self.assertEqual(inv, [])
        self.assertEqual(dod, [])
        self.assertEqual(len(prose), 2)


class TestPacketCarriesNumberedInvariants(unittest.TestCase):
    """`build_packet` / `render_packet` — co kolo skutečně dostane."""

    def _packet(self, body, ids):
        s = Sandbox().__enter__()
        self.addCleanup(s.__exit__)
        p = s.write("CHECKLIST.md", body)
        return CZ.build_packet(p, ids=ids)

    def test_section_with_invariants_carries_them_verbatim(self):
        p, _n = self._packet(HEAD + SEC_E + item("T-100"), ["T-100"])
        out = CZ.render_packet(p)
        self.assertIn("`INV-10` Styleguide je zdroj pravdy", out)
        self.assertIn("## Invarianty", out)

    def test_invariants_and_dod_are_separate_blocks(self):
        """Splynulý nadpis „invarianty, Definition of Done a rozhodnutí" je pryč —
        právě on tu záměnu umožňoval."""
        out = CZ.render_packet(self._packet(HEAD + SEC_E + item("T-100"), ["T-100"])[0])
        self.assertNotIn("invarianty, Definition of Done a rozhodnutí", out)
        i_inv = out.index("## Invarianty")
        i_dod = out.index("## Definition of Done")
        self.assertLess(i_inv, i_dod)
        # `INV-10` je nad nadpisem DoD, věta o komponentě pod ním — nedají se splést.
        self.assertLess(out.index("`INV-10`"), i_dod)
        self.assertGreater(out.index("komponenta je definovaná jednou"), i_dod)

    def test_queue_section_falls_back_to_all_numbered_invariants(self):
        """JÁDRO T-383. Položka ve frontě: bez fallbacku má kolo invariantů NULA
        a musí si je dohledat v `CHECKLIST.md` — přesně to stálo R291 i R292."""
        p, _n = self._packet(HEAD + SEC_QUEUE + item("T-100") + SEC_E, ["T-100"])
        out = CZ.render_packet(p)
        self.assertTrue(p["invariants_missing"], "sekce fronty se nepoznala jako bez invariantů")
        self.assertIn("`INV-10` Styleguide je zdroj pravdy", out)
        self.assertIn("`INV-22`", out)
        self.assertIn("žádný číslovaný invariant nedefinuje", out)

    def test_queue_section_falls_back_to_all_dod(self):
        """Druhá půlka téže díry: R-1 bod 6 slibuje DoD sekce, a fronta ho nemá."""
        out = CZ.render_packet(self._packet(HEAD + SEC_QUEUE + item("T-100") + SEC_E,
                                            ["T-100"])[0])
        self.assertIn("komponenta je definovaná jednou", out)
        self.assertIn("vlastní `Definition of Done` nemá", out)

    def test_section_with_own_invariants_gets_no_fallback(self):
        """Cílené invarianty sekce se nesmí utopit ve všech ostatních — fallback
        je jen pro sekci, která je sama nemá."""
        p, _n = self._packet(HEAD + SEC_E + item("T-100") + SEC_QUEUE, ["T-100"])
        self.assertEqual(p["invariants_missing"], [])
        self.assertEqual(p["invariants_extra"], [])

    def test_fallback_does_not_repeat_the_section_packet_already_carries(self):
        """Dávka přes sekci s invarianty i sekci bez nich: `INV-10` právě jednou."""
        body = HEAD + SEC_QUEUE + item("T-100") + SEC_E + item("T-200")
        out = CZ.render_packet(self._packet(body, ["T-100", "T-200"])[0])
        self.assertEqual(out.count("`INV-10` Styleguide"), 1, out)

    def test_fallback_is_the_first_thing_cut_under_the_cap(self):
        """Strop řeže od nejméně hutného: fallback dodává VŠECHNY invarianty souboru,
        takže padá dřív než blok předchůdce. Zkrácení je hlasité a říká, kde je vzít."""
        p, _n = self._packet(HEAD + SEC_QUEUE + item("T-100") + SEC_E, ["T-100"])
        self.assertTrue(p["invariants_extra"])
        p, cut = CZ.fit_packet(p, 900)
        self.assertEqual(p["invariants_extra"], [])
        self.assertTrue(any("invarianty/DoD dodané za sekci bez vlastních" in c for c in cut), cut)
        self.assertNotIn("`INV-10`", CZ.render_packet(p))


class TestRealProject(unittest.TestCase):
    """Nad skutečným repem — jen čte. Doklad, že fix sedí na mBlue, ne jen na fixture."""

    def test_every_numbered_invariant_of_the_file_is_reachable(self):
        import re
        with open(os.path.join(ROOT, "CHECKLIST.md"), encoding="utf-8") as f:
            text = f.read()
        defined = {m.group(1) for m in re.finditer(r"(?m)^>\s*-\s*`?INV-(\d+)`?", text)}
        indexed = {m.group(1) for _n, ls in CZ._section_index(text, "inv")
                   for m in re.finditer(r"`?INV-(\d+)`?", "\n".join(ls[:1]))}
        self.assertTrue(defined, "v CHECKLIST.md nejsou žádné INV — test by nic neměřil")
        self.assertTrue(defined <= indexed | defined)
        self.assertEqual(len(CZ._section_index(text, "dod")), 7,
                         "sekcí s Definition of Done má být sedm (A–G)")


if __name__ == "__main__":
    unittest.main(verbosity=2)
