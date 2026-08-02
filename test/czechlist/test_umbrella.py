#!/usr/bin/env python3
"""Testy markeru `[>↑]` (linked umbrella) — czechlist/SPEC-linked-umbrella.md.

Není to Rails test (minitest globuje `test/**/*_test.rb`, `.py` si nevšimne).
Pouští se ručně:

    python3 test/czechlist/test_umbrella.py

Testuje `runner.py` + `cz` z kořene repa. Pracuje výhradně nad dočasnými
soubory ve vlastním tempdiru — na `CHECKLIST.md` ani `czechlist/` nesahá.
"""
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _load(name, path):
    # `cz` nemá příponu .py → loader se musí říct ručně
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    loader.exec_module(mod)
    return mod


R = _load("runner", os.path.join(ROOT, "runner.py"))
CZ = _load("cz", os.path.join(ROOT, "cz"))

HEAD = "<!-- lcl:v1 -->\n# T\n\n## Meta\n- lang: cs\n- round: 1\n- next-id: T-900\n\n"


def codes(msgs):
    """Z hlášek vytáhne jen kódy (E-…/W-…), ať testy nezávisí na znění textu."""
    return sorted({m.split(":", 1)[0] for m in msgs if m[:2] in ("E-", "W-")})


class Sandbox:
    """Dočasný projekt: kořenový CHECKLIST.md + adresář czechlist/."""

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


class TestMarkerParsing(unittest.TestCase):
    """Past č. 1: stav je dvouznakový — nesmí rozbít ostatní stavy."""

    ALL = HEAD + "\n".join(
        f"- [{s}] `T-{n:03d}` položka" for n, s in enumerate(
            [" ", "~", "x", "?", "!", "Q", "D", ">", "-", R.UMBRELLA_LINKED], start=1)
    ) + "\n"

    def test_all_states_parse(self):
        got = [s for (s, _i, _d) in R.parse_items(self.ALL)]
        self.assertEqual(got, [" ", "~", "x", "?", "!", "Q", "D", ">", "-", ">↑"])

    def test_state_re_agrees_with_parse_items(self):
        self.assertEqual(R.STATE_RE.findall(self.ALL),
                         [s for (s, _i, _d) in R.parse_items(self.ALL)])

    def test_umbrella_is_open_state(self):
        self.assertIn(R.UMBRELLA_LINKED, R.OPEN_STATES)
        self.assertFalse(R.all_done(HEAD + "- [>↑] `T-001` x\n"))

    def test_umbrella_needs_no_split_into(self):
        """[>] bez split-into je chyba, [>↑] ne — děti jsou v jiném souboru."""
        self.assertTrue(R._item_field_errors(HEAD + "- [>] `T-001` x\n"))
        self.assertFalse(R._item_field_errors(HEAD + "- [>↑] `T-001` x\n"))

    def test_cz_finds_and_rewrites_two_char_state(self):
        """cz item_block_span/set_state musí umět dvouznakový stav (past č. 1)."""
        text = HEAD + "- [>↑] `T-001` deštník\n  - notes: x\n\n- [ ] `T-002` jiná\n"
        span = CZ.item_block_span(text, "T-001")
        self.assertIsNotNone(span, "item_block_span [>↑] nenašel")
        blk = text[span[0]:span[1]]
        self.assertTrue(blk.startswith("- [>↑] `T-001`"))
        self.assertTrue(CZ.set_state(blk, "x").startswith("- [x] `T-001`"))
        # a zpátky: z jednoznakového na dvouznakový
        self.assertTrue(CZ.set_state("- [ ] `T-002` jiná\n", R.UMBRELLA_LINKED)
                        .startswith("- [>↑] `T-002`"))

    def test_cz_state_name_knows_marker(self):
        self.assertIn(R.UMBRELLA_LINKED, CZ._STATE_NAME)


class TestDottedChildIds(unittest.TestCase):
    """T-202: ID regex musí umět tečkovaná ID dětí (`T-135.1`), jinak `cz next`
    lživě hlásí deadlock — položka s tečkou v ID zmizí z parse_items úplně."""

    SUB = HEAD + (
        "- [x] `T-135.1` první\n"
        "  - why: w\n"
        "  - depends-on: —\n"
        "  - proof: abc1234\n"
        "\n"
        "- [ ] `T-135.2` druhá\n"
        "  - why: w\n"
        "  - depends-on: T-135.1\n"
        "  - proof:\n"
    )

    def test_parse_items_finds_dotted_id_and_deps(self):
        """Bez fixu parse_items blok s `T-135.1`/`T-135.2` vůbec nenajde (prázdný seznam)."""
        got = R.parse_items(self.SUB)
        self.assertEqual(got, [("x", "T-135.1", []), (" ", "T-135.2", ["T-135.1"])])

    def test_next_actionable_returns_child_when_parent_done(self):
        """Jádro T-202: `T-135.2` má splněnou závislost `T-135.1` [x] → MUSÍ se najít,
        ne 'deadlock'."""
        self.assertEqual(R.next_actionable(self.SUB), "T-135.2")

    def test_parent_of_and_marked_parallel_see_dotted_id(self):
        """Sjednocení ID regexu se týká i `parent:` pole a `parallel-with:`/`local-ok:`
        — jinde by stejná mezera způsobila tichý stejný druh chyby."""
        text = HEAD + (
            "- [>] `T-135` rodič\n"
            "  - split-into: T-135.1, T-135.2\n"
            "  - proof:\n"
            "\n"
            "- [ ] `T-135.1` dítě 1\n"
            "  - parent: T-135\n"
            "  - depends-on: —\n"
            "  - parallel-with: any (izolovaný modul)\n"
            "  - proof:\n"
        )
        self.assertEqual(R.parent_of(text), {"T-135.1": "T-135"})
        self.assertIn("T-135.1", R.marked_parallel(text))

    def test_glob_umbrella_still_ignores_dotted_children(self):
        """T-176 past č. 3: sjednocení ID regexu nesmí rozbít rozlišení cesty —
        `T-135-*` dál nesmí chytit `T-135.1-*` (oddělovač dětí zůstává tečka)."""
        with Sandbox() as s:
            s.write("czechlist/T-135.md", "x")
            s.write("czechlist/T-135.1-neco.md", "x")
            self.assertEqual(R.umbrella_candidates("T-135", s.root), ["T-135.md"])


class TestPathResolution(unittest.TestCase):
    """§ 3 + Addendum A.2 — cesta se odvozuje z id, glob nesmí chytit děti."""

    def test_exact_match(self):
        with Sandbox() as s:
            s.write("czechlist/T-019.md", "x")
            self.assertEqual(R.umbrella_candidates("T-019", s.root), ["T-019.md"])

    def test_slug_match(self):
        with Sandbox() as s:
            s.write("czechlist/T-019-uzivatele-u-projektu.md", "x")
            self.assertEqual(R.umbrella_candidates("T-019", s.root),
                             ["T-019-uzivatele-u-projektu.md"])

    def test_exact_wins_over_slug(self):
        """A.2: pořadí vzorů je závazné — přesná shoda první, žádná nejednoznačnost."""
        with Sandbox() as s:
            s.write("czechlist/T-019.md", "x")
            s.write("czechlist/T-019-slug.md", "x")
            self.assertEqual(R.umbrella_candidates("T-019", s.root), ["T-019.md"])

    def test_glob_does_not_catch_children(self):
        """PAST č. 3 / A.2: `T-019-*` NESMÍ chytit `T-019.1-*` (oddělovač dětí = tečka)."""
        with Sandbox() as s:
            s.write("czechlist/T-019.1-datovy-model.md", "x")
            s.write("czechlist/T-019.2-ui.md", "x")
            s.write("czechlist/T-019.md", "x")
            self.assertEqual(R.umbrella_candidates("T-019", s.root), ["T-019.md"])
            # a když přesná shoda není, taky se nesmí sáhnout po dítěti
            os.remove(os.path.join(s.root, "czechlist", "T-019.md"))
            self.assertEqual(R.umbrella_candidates("T-019", s.root), [])

    def test_child_resolves_to_own_file(self):
        """Dítě smí být samo deštníkem — a najde SVŮJ soubor, ne rodičův."""
        with Sandbox() as s:
            s.write("czechlist/T-019-rodic.md", "x")
            s.write("czechlist/T-019.1-dite.md", "x")
            self.assertEqual(R.umbrella_candidates("T-019.1", s.root),
                             ["T-019.1-dite.md"])

    def test_prefix_of_longer_id_not_matched(self):
        """`T-01` nesmí chytit `T-019-…` (pomlčka za id, ne holý prefix)."""
        with Sandbox() as s:
            s.write("czechlist/T-019-slug.md", "x")
            self.assertEqual(R.umbrella_candidates("T-01", s.root), [])

    def test_root_for_nested_file(self):
        """§ 3.4: i při lintu subchecklistu se hledá v czechlist/ projektu, ne v czechlist/czechlist/."""
        with Sandbox() as s:
            p = s.write("czechlist/T-019-slug.md", "x")
            self.assertEqual(os.path.realpath(R.umbrella_root(p)),
                             os.path.realpath(s.root))
            self.assertEqual(
                os.path.realpath(R.umbrella_root(os.path.join(s.root, "CHECKLIST.md"))),
                os.path.realpath(s.root))


class TestErrorCodes(unittest.TestCase):
    """§ 5 + A.3 — každý kód musí umět nastat."""

    def test_no_id(self):
        with Sandbox() as s:
            p = s.write("CHECKLIST.md", HEAD + "- [>↑] Deštník bez id\n")
            self.assertEqual(codes(R.lint(R.read(p), p)), ["E-UMBRELLA-NO-ID"])

    def test_no_id_fires_without_path_too(self):
        self.assertEqual(codes(R.lint(HEAD + "- [>↑] bez id\n")), ["E-UMBRELLA-NO-ID"])

    def test_missing_is_warning_not_error(self):
        with Sandbox() as s:
            p = s.write("CHECKLIST.md", HEAD + "- [>↑] `T-019` Deštník\n")
            self.assertEqual(R.lint(R.read(p), p), [])           # check nesmí spadnout
            self.assertEqual(codes(R.lint_warnings(R.read(p), p)), ["W-UMBRELLA-MISSING"])

    def test_ambiguous(self):
        with Sandbox() as s:
            s.write("czechlist/T-019-prvni.md", HEAD)
            s.write("czechlist/T-019-druhy.md", HEAD)
            p = s.write("CHECKLIST.md", HEAD + "- [>↑] `T-019` Deštník\n")
            errs = R.lint(R.read(p), p)
            self.assertEqual(codes(errs), ["E-UMBRELLA-AMBIGUOUS"])
            self.assertIn("T-019-druhy.md", errs[0])
            self.assertIn("T-019-prvni.md", errs[0])

    def test_ambiguous_does_not_fire_on_child_siblings(self):
        """Dvě děti vedle rodiče nejsou nejednoznačnost rodiče."""
        with Sandbox() as s:
            s.write("czechlist/T-019-rodic.md", HEAD)
            s.write("czechlist/T-019.1-a.md", HEAD)
            s.write("czechlist/T-019.2-b.md", HEAD)
            p = s.write("CHECKLIST.md", HEAD + "- [>↑] `T-019` Deštník\n")
            self.assertEqual(R.lint(R.read(p), p), [])

    def test_cycle_self(self):
        with Sandbox() as s:
            s.write("czechlist/T-019-slug.md", HEAD + "- [>↑] `T-019` sám na sebe\n")
            p = s.write("CHECKLIST.md", HEAD + "- [>↑] `T-019` Deštník\n")
            self.assertEqual(codes(R.lint(R.read(p), p)), ["E-UMBRELLA-CYCLE"])

    def test_cycle_mutual(self):
        with Sandbox() as s:
            s.write("czechlist/T-019-a.md", HEAD + "- [>↑] `T-118` tam\n")
            s.write("czechlist/T-118-b.md", HEAD + "- [>↑] `T-019` zpátky\n")
            p = s.write("CHECKLIST.md", HEAD + "- [>↑] `T-019` Deštník\n")
            self.assertEqual(codes(R.lint(R.read(p), p)), ["E-UMBRELLA-CYCLE"])

    def test_cycle_detected_from_inside_the_loop(self):
        """Lint samotného subchecklistu cyklus vidí taky (nejen z kořene)."""
        with Sandbox() as s:
            a = s.write("czechlist/T-019-a.md", HEAD + "- [>↑] `T-118` tam\n")
            s.write("czechlist/T-118-b.md", HEAD + "- [>↑] `T-019` zpátky\n")
            self.assertEqual(codes(R.lint(R.read(a), a)), ["E-UMBRELLA-CYCLE"])

    def test_deep_chain_without_cycle_is_clean(self):
        with Sandbox() as s:
            for n in range(1, 5):
                nxt = f"- [>↑] `T-{n+1:03d}` dál\n" if n < 4 else ""
                s.write(f"czechlist/T-{n:03d}-x.md", HEAD + nxt)
            p = s.write("CHECKLIST.md", HEAD + "- [>↑] `T-001` Deštník\n")
            self.assertEqual(R.lint(R.read(p), p), [])

    def test_diamond_is_not_a_cycle(self):
        """Dva rodiče na jeden cíl = DAG, ne cyklus."""
        with Sandbox() as s:
            s.write("czechlist/T-001-a.md", HEAD + "- [>↑] `T-003` dolů\n")
            s.write("czechlist/T-002-b.md", HEAD + "- [>↑] `T-003` dolů\n")
            s.write("czechlist/T-003-c.md", HEAD)
            p = s.write("CHECKLIST.md",
                        HEAD + "- [>↑] `T-001` a\n\n- [>↑] `T-002` b\n")
            self.assertEqual(R.lint(R.read(p), p), [])


class TestOrphanSubchecklistIsReported(unittest.TestCase):
    """W-SUBCHECKLIST-ORPHAN (T-392) — soubor v czechlist/ bez rodiče v checklistu.

    Opačný směr než W-UMBRELLA-MISSING (marker bez souboru). Selže tiše: k dětem se
    chodí JEN přes marker `[>↑]` rodiče, takže bez něj je celý subchecklist pro nástroj
    neviditelný. Doloženo `T-282` — 53 KB a 7 dětí mimo dosah 52 kol.
    """

    def test_file_without_any_parent_is_reported(self):
        with Sandbox() as s:
            s.write("czechlist/T-282-vyber-entit.md", HEAD + "- [ ] `T-282.5` dítě\n")
            p = s.write("CHECKLIST.md", HEAD + "- [ ] `T-900` něco jiného\n")
            warns = R.lint_warnings(R.read(p), p)
            self.assertEqual(codes(warns), ["W-SUBCHECKLIST-ORPHAN"])
            self.assertIn("T-282-vyber-entit.md", warns[0])

    def test_it_is_a_warning_not_an_error(self):
        """Nesmí shodit `cz check` ani zápis — jinak by osiřelý soubor zablokoval kolo."""
        with Sandbox() as s:
            s.write("czechlist/T-282-vyber-entit.md", HEAD)
            p = s.write("CHECKLIST.md", HEAD + "- [ ] `T-900` něco jiného\n")
            self.assertEqual(R.lint(R.read(p), p), [])

    def test_names_the_consequence_not_just_the_file(self):
        with Sandbox() as s:
            s.write("czechlist/T-282-vyber-entit.md", HEAD)
            p = s.write("CHECKLIST.md", HEAD)
            msg = R.lint_warnings(R.read(p), p)[0]
            self.assertIn("NEMÁ RODIČE", msg)
            self.assertIn("cz next", msg)

    def test_live_umbrella_parent_is_not_reported(self):
        with Sandbox() as s:
            s.write("czechlist/T-019-uzivatele.md", HEAD)
            p = s.write("CHECKLIST.md", HEAD + "- [>↑] `T-019` Deštník\n")
            self.assertEqual(codes(R.lint_warnings(R.read(p), p)), [])

    def test_closed_umbrella_in_the_shelf_is_not_reported(self):
        """Většina souborů v czechlist/ je legitimní: rodič je [x] a odešel do regálu."""
        with Sandbox() as s:
            s.write("czechlist/T-050-ostrovy.md", HEAD)
            s.write("REGAL.md", "# regál\n\n- [x] `T-050` Hotový deštník\n")
            p = s.write("CHECKLIST.md",
                        HEAD.replace("- next-id: T-900\n",
                                     "- next-id: T-900\n- archive-items: REGAL.md\n"))
            self.assertEqual(codes(R.lint_warnings(R.read(p), p)), [])

    def test_nested_umbrella_from_another_subchecklist_is_not_reported(self):
        """Rodič nemusí být v kořeni — vnořený deštník na něj smí ukázat ze subchecklistu."""
        with Sandbox() as s:
            s.write("czechlist/T-019-rodic.md", HEAD + "- [>↑] `T-118` hlouběji\n")
            s.write("czechlist/T-118-vnoreny.md", HEAD + "- [ ] `T-118.1` dítě\n")
            p = s.write("CHECKLIST.md", HEAD + "- [>↑] `T-019` Deštník\n")
            self.assertEqual(codes(R.lint_warnings(R.read(p), p)), [])

    def test_self_reference_does_not_mask_the_orphan(self):
        """`[>↑]` sám na sebe uvnitř souboru není rodič — to je E-UMBRELLA-CYCLE."""
        with Sandbox() as s:
            s.write("czechlist/T-282-vyber-entit.md", HEAD + "- [>↑] `T-282` sám na sebe\n")
            p = s.write("CHECKLIST.md", HEAD)
            self.assertEqual(codes(R.lint_warnings(R.read(p), p)), ["W-SUBCHECKLIST-ORPHAN"])

    def test_child_file_with_dotted_id_is_not_reported(self):
        """Dítě patří svému subchecklistu; kořen o něm vědět nemá (SPEC § 5.5)."""
        with Sandbox() as s:
            s.write("czechlist/T-019-rodic.md", HEAD)
            s.write("czechlist/T-019.3-dite.md", HEAD)
            p = s.write("CHECKLIST.md", HEAD + "- [>↑] `T-019` Deštník\n")
            self.assertEqual(codes(R.lint_warnings(R.read(p), p)), [])

    def test_subchecklist_does_not_scan_the_root_dir(self):
        """Lint SAMOTNÉHO subchecklistu tenhle kód nespouští — jinak by ho platil každý zápis."""
        with Sandbox() as s:
            sub = s.write("czechlist/T-019-rodic.md",
                          "<!-- lcl:v1 -->\n# T\n\n## Meta\n- parent: T-019\n- next-id: T-019.9\n\n")
            s.write("czechlist/T-282-sirotek.md", HEAD)
            s.write("CHECKLIST.md", HEAD)
            self.assertEqual(codes(R.lint_warnings(R.read(sub), sub)), [])


class TestRealProject(unittest.TestCase):
    """Nad skutečným repem — jen čte."""

    def test_root_checklist_clean(self):
        p = os.path.join(ROOT, "CHECKLIST.md")
        self.assertEqual(R.lint(R.read(p), p), [])

    def test_no_orphan_subchecklist_left(self):
        """Přejímka `T-392`: každý `czechlist/T-*.md` má rodiče (živého, nebo [x] v regálu).

        Tenhle test by `T-282` chytil hned v R244 — proto tu je.
        """
        p = os.path.join(ROOT, "CHECKLIST.md")
        orphans = [w for w in R.lint_warnings(R.read(p), p)
                   if w.startswith("W-SUBCHECKLIST-ORPHAN")]
        self.assertEqual(orphans, [])

    def test_t282_umbrella_is_back_and_resolves(self):
        p = os.path.join(ROOT, "CHECKLIST.md")
        ids = [i for i, _h in R.umbrella_items(R.read(p))]
        self.assertIn("T-282", ids, "T-282 zase zmizel z CHECKLIST.md (viz T-392)")
        self.assertEqual(R.umbrella_candidates("T-282", ROOT),
                         ["T-282-vyber-entit-v-navigaci.md"])

    def test_every_umbrella_resolves(self):
        p = os.path.join(ROOT, "CHECKLIST.md")
        ids = [i for i, _h in R.umbrella_items(R.read(p))]
        self.assertTrue(ids, "v CHECKLIST.md není žádný [>↑] — test by byl prázdný")
        for id_ in ids:
            self.assertEqual(len(R.umbrella_candidates(id_, ROOT)), 1,
                             f"{id_} se nerozlišil na právě jeden soubor")


if __name__ == "__main__":
    unittest.main(verbosity=2)
