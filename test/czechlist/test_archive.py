#!/usr/bin/env python3
"""Testy regálu archivovaných položek — `cz archive` a overlay (R-10, `T-389`).

Není to Rails test (minitest globuje `test/**/*_test.rb`, `.py` si nevšimne).
Pouští se ručně, vedle ostatních czechlist testů:

    python3 test/czechlist/test_archive.py

PROČ EXISTUJE. R-10 bere pryč rovnici, na které stálo všechno ostatní: „položka
projektu = řádek v živém souboru". Po archivaci žije většina ID **mimo** `CHECKLIST.md`,
a čtyři věci se tím můžou rozbít TIŠE — tj. tak, že `cz check` řekne OK a přijde se
na to až za desítky kol:

1. **`depends-on` na archivované ID** by vypadalo jako nesplněná závislost a `cz next`
   by následníka nikdy nepustil. Vypadá to jako „deadlock ve frontě", ne jako regrese.
2. **`cz stats`** by hlásil `done: 0` — a `pct` by spadlo z 64 % na nulu, což by
   vypadalo jako ztráta práce.
3. **Audit předchůdce (krok 2 kola)** by přestal fungovat den po migraci: předchůdce
   je skoro vždycky `[x]`, tedy přesně to, co odchází. `cz last` by ho přeskočil a
   ukázal na nějaké starší `[?]`. 84 REOPEN za 260 kol vzniklo v tomhle kroku.
4. **Deštníky** by nepoznaly, že jsou jejich děti hotové, a rodič by se nikdy nezavřel.

Ke každé z těch čtyř je tady třída. Navíc `TestArchiveRefusesToLie` kontroluje tu
verifikaci, která jediná stojí mezi „přesun" a „ztráta 71 KB textu".

⚠️ `TestUmbrellaFileResolution` je regresní osten: regál subchecklistu se jmenuje
`<jméno>_ARCHIVE.md` a je to SOUROZENEC vedle něj, takže vzoru `T-019-*.md` vyhovuje.
Bez vyloučení by první archivace dítěte deštníku udělala z rodiče E-UMBRELLA-AMBIGUOUS.

Pracuje výhradně nad dočasnými soubory ve vlastním tempdiru — na `CHECKLIST.md`,
`CHECKLIST_ARCHIVE.md` ani `czechlist/` nesahá.
"""
import argparse
import contextlib
import importlib.machinery
import importlib.util
import io
import os
import shutil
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


CZ = _load("cz_cli_archive", os.path.join(ROOT, "cz"))
R = CZ.R

HEAD = ("<!-- lcl:v1 -->\n# T\n\n## Meta\n- lang: cs\n- version: 0.1.0\n"
        "- round: 7\n- next-id: T-900\n- lock: none\n\n")


def item(state, id_, title="titulek", extra=()):
    """Blok položky s povinným polem stavu — ať fixtury nepadají na lintu."""
    req = {"x": "  - proof: viz `a1b2c3d`", "-": "  - proof: zrušeno",
           "?": "  - verify: klikni", "!": "  - blocker: čeká",
           "Q": "  - questions: co?", "D": "  - dispute: špatně",
           ">": "  - split-into: T-901"}.get(state)
    lines = [f"- [{state}] `{id_}` {title}"]
    lines += list(extra)
    if req:
        lines.append(req)
    return "\n".join(lines) + "\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="czarch-")
        self.addCleanup(shutil.rmtree, self.dir, True)

    def write(self, rel, text):
        p = os.path.join(self.dir, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def archive(self, path, dry_run=False):
        """Spustí `cz archive` a vrátí (výstup, exit_code)."""
        buf = io.StringIO()
        code = 0
        try:
            with contextlib.redirect_stdout(buf):
                CZ.cmd_archive(path, argparse.Namespace(dry_run=dry_run))
        except SystemExit as e:
            code = e.code or 0
        return buf.getvalue(), code

    def read(self, path):
        with open(path, encoding="utf-8") as f:
            return f.read()


# --------------------------------------------------------------------------- #
#  1) Přesun, ne mazání ani kopie
# --------------------------------------------------------------------------- #
class TestArchiveIsAMove(Base):
    def setUp(self):
        super().setUp()
        body = (HEAD + "## Sekce A\n\n> - `INV-1` axiom sekce A\n\n"
                + item("x", "T-001", "hotová první")
                + "\n" + item(" ", "T-002", "živá")
                + "\n" + item("-", "T-003", "zrušená")
                + "\n## Sekce B\n\n> **Definition of Done:** zelená sada\n\n"
                + item("x", "T-004", "hotová druhá")
                + "\n" + item("Q", "T-005", "otázka"))
        self.path = self.write("CHECKLIST.md", body)
        self.before = self.read(self.path)

    def test_live_file_keeps_no_done_item(self):
        out, code = self.archive(self.path)
        self.assertEqual(code, 0, out)
        left = [(i, s) for (i, s, *_r) in CZ._slim_items(self.read(self.path))
                if s in ("x", "-")]
        self.assertEqual(left, [], "v živém souboru zůstala hotová položka")

    def test_moved_block_is_verbatim_in_the_shelf(self):
        blocks = {i: b for (i, _s, _a, _b2, b) in CZ._slim_items(self.before)}
        self.archive(self.path)
        shelf = self.read(R.archive_items_path(self.path))
        for id_ in ("T-001", "T-003", "T-004"):
            self.assertIn(blocks[id_].rstrip(), shelf, f"{id_} není v regálu verbatim")

    def test_no_id_is_lost_and_none_is_duplicated(self):
        self.archive(self.path)
        live = [i for (i, *_r) in CZ._slim_items(self.read(self.path))]
        shelf = [i for (i, *_r) in CZ._slim_items(
            self.read(R.archive_items_path(self.path)))]
        self.assertEqual(sorted(live + shelf),
                         sorted(i for (i, *_r) in CZ._slim_items(self.before)))
        self.assertEqual(len(set(live) & set(shelf)), 0, "ID žije v obou souborech")

    def test_order_of_remaining_items_survives(self):
        """Pořadí položek v souboru = pořadí práce (invariant, který se nesmí dotknout)."""
        self.archive(self.path)
        live = [i for (i, *_r) in CZ._slim_items(self.read(self.path))]
        self.assertEqual(live, ["T-002", "T-005"])

    def test_sections_invariants_and_dod_stay_in_the_live_file(self):
        self.archive(self.path)
        after = self.read(self.path)
        self.assertIn("## Sekce A", after)
        self.assertIn("## Sekce B", after)
        self.assertIn("`INV-1` axiom sekce A", after)
        self.assertIn("**Definition of Done:** zelená sada", after)

    def test_shelf_groups_items_under_their_original_section(self):
        self.archive(self.path)
        shelf = self.read(R.archive_items_path(self.path))
        a = shelf.index("## Sekce A")
        b = shelf.index("## Sekce B")
        self.assertLess(a, shelf.index("T-001"))
        self.assertLess(shelf.index("T-003"), b)
        self.assertLess(b, shelf.index("T-004"))

    def test_second_run_has_nothing_to_move(self):
        self.archive(self.path)
        out, code = self.archive(self.path)
        self.assertEqual(code, 0)
        self.assertIn("není žádná [x]/[-] položka", out)

    def test_dry_run_writes_nothing(self):
        out, code = self.archive(self.path, dry_run=True)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read(self.path), self.before)
        self.assertFalse(os.path.exists(R.archive_items_path(self.path)))

    def test_shelf_of_a_subchecklist_is_its_own_file(self):
        """Kdyby dítě deštníku psalo do regálu kořene, rollup by se ptal špatného souboru."""
        sub = self.write("czechlist/T-100-neco.md", HEAD + "## Kroky\n\n"
                         + item("x", "T-100.1"))
        self.assertNotEqual(R.archive_items_path(sub), R.archive_items_path(self.path))
        self.assertEqual(os.path.basename(R.archive_items_path(sub)),
                         "T-100-neco_ARCHIVE.md")

    def test_meta_key_overrides_the_naming_convention(self):
        p = self.write("C2.md", HEAD.replace("- lock: none",
                                             "- lock: none\n- archive-items: JINDE.md")
                       + "## S\n\n" + item("x", "T-010"))
        self.assertEqual(os.path.basename(R.archive_items_path(p)), "JINDE.md")


# --------------------------------------------------------------------------- #
#  2) depends-on na archivované ID — nejostřejší předpoklad R-10
# --------------------------------------------------------------------------- #
class TestDependsOnArchivedId(Base):
    def setUp(self):
        super().setUp()
        self.path = self.write("CHECKLIST.md", HEAD + "## S\n\n"
                               + item("x", "T-001", "hotová")
                               + "\n" + item(" ", "T-002", "následník",
                                             ["  - depends-on: T-001"]))
        self.archive(self.path)
        self.text = self.read(self.path)

    def test_dependency_is_gone_from_the_live_file(self):
        """Předpoklad testu: kdyby tam pořád byla, netestuje se nic. Pozor — `T-001`
        v souboru ZŮSTÁVÁ, ale jen jako text pole `depends-on`; jde o to, že už tam
        není jako POLOŽKA."""
        self.assertNotIn("T-001", [i for (i, *_r) in CZ._slim_items(self.text)])
        self.assertIn("depends-on: T-001", self.text)

    def test_next_actionable_still_releases_the_follower(self):
        self.assertEqual(R.next_actionable(self.text, self.path), "T-002")

    def test_without_path_the_dependency_looks_unmet(self):
        """Kontrapozice — bez regálu by `cz next` mlčel a vypadalo by to jako deadlock."""
        self.assertIsNone(R.next_actionable(self.text))

    def test_frontier_contains_the_follower(self):
        self.assertIn("T-002", R.actionable_frontier(self.text, self.path))

    def test_next_actionable_deep_returns_the_follower(self):
        nid, _f, _n = R.next_actionable_deep(self.text, self.path)
        self.assertEqual(nid, "T-002")

    def test_check_reports_no_error(self):
        self.assertEqual(R.lint(self.text, self.path), [])

    def test_packet_resolves_the_dependency_to_its_state(self):
        block = self.text[slice(*CZ.item_block_span(self.text, "T-002"))]
        deps = CZ._deps_resolved(self.text, block, self.path)
        self.assertEqual(len(deps), 1)
        self.assertIn("T-001 · [x]", deps[0])
        self.assertIn("(archiv)", deps[0])

    def test_cancelled_dependency_still_blocks(self):
        """`[-]` neodemyká ani v regálu — chování se archivací nesmí ZMĚNIT, ani k lepšímu."""
        p = self.write("C3.md", HEAD + "## S\n\n" + item("-", "T-011", "zrušená")
                       + "\n" + item(" ", "T-012", "čeká", ["  - depends-on: T-011"]))
        self.archive(p)
        self.assertIsNone(R.next_actionable(self.read(p), p))


# --------------------------------------------------------------------------- #
#  3) cz stats hlásí táž čísla
# --------------------------------------------------------------------------- #
class TestStatsStayIdentical(Base):
    def setUp(self):
        super().setUp()
        self.path = self.write("CHECKLIST.md", HEAD + "## Sekce A\n\n"
                               + item("x", "T-001") + "\n" + item("x", "T-002")
                               + "\n" + item("-", "T-003") + "\n" + item(" ", "T-004")
                               + "\n## Sekce B\n\n"
                               + item("?", "T-005") + "\n" + item("Q", "T-006"))
        self.before = CZ.gather_stats(self.path)
        self.archive(self.path)
        self.after = CZ.gather_stats(self.path)

    def test_counts_total_done_open_pct_are_unchanged(self):
        for k in ("counts", "counts_root", "total", "live", "done", "open", "pct"):
            self.assertEqual(self.before[k], self.after[k], f"cz stats {k} se změnilo")

    def test_done_did_not_collapse_to_zero(self):
        self.assertEqual(self.after["done"], 2)

    def test_section_rows_are_not_duplicated_by_the_shelf(self):
        names = [s["name"] for s in self.after["sections"]]
        self.assertEqual(names, [s["name"] for s in self.before["sections"]])
        self.assertEqual(len(names), len(set(names)), "sekce se v overlay zdvojila")

    def test_section_counts_survive(self):
        self.assertEqual([s["counts"] for s in self.after["sections"]],
                         [s["counts"] for s in self.before["sections"]])

    def test_archived_children_of_a_subchecklist_still_count(self):
        root = self.write("R.md", HEAD + "## S\n\n" + item(">↑", "T-100", "deštník"))
        sub = self.write("czechlist/T-100-neco.md", HEAD + "## Kroky\n\n"
                         + item("x", "T-100.1") + "\n" + item(" ", "T-100.2"))
        before = CZ.gather_stats(root)
        self.archive(sub)
        after = CZ.gather_stats(root)
        self.assertEqual(before["total"], after["total"])
        self.assertEqual(before["done"], after["done"])
        self.assertEqual(after["subchecklists"][0]["counts"], {"x": 1, " ": 1})


# --------------------------------------------------------------------------- #
#  4) Audit předchůdce (krok 2 kola) přežije migraci
# --------------------------------------------------------------------------- #
class TestPredecessorAudit(Base):
    def setUp(self):
        super().setUp()
        self.path = self.write("CHECKLIST.md", HEAD + "## S\n\n"
                               + item("?", "T-001", "starší, čeká na člověka")
                               + "\n" + item("x", "T-002", "předchůdce kola")
                               + "\n" + item(" ", "T-003", "na řadě"))
        self.write("CHECKLIST.md.log", "- R7 zavreno T-002 s proofem\n")

    def test_last_closed_finds_the_archived_predecessor(self):
        self.archive(self.path)
        found = CZ.last_closed(self.path)
        self.assertIsNotNone(found)
        self.assertEqual(found[0], "T-002")
        self.assertEqual(found[1], "x")

    def test_predecessor_block_comes_back_whole(self):
        self.archive(self.path)
        _i, _s, _l, block = CZ.last_closed(self.path)
        self.assertIn("`T-002`", block)
        self.assertIn("proof:", block)

    def test_packet_carries_the_predecessor(self):
        self.archive(self.path)
        packet, _notes = CZ.build_packet(self.path, ids=["T-003"])
        self.assertIsNotNone(packet["predecessor"])
        self.assertEqual(packet["predecessor"]["id"], "T-002")

    def test_batch_says_archived_instead_of_not_found(self):
        self.archive(self.path)
        _work, notes = CZ._batch_locate(self.path, self.read(self.path), ["T-002"])
        self.assertTrue(any("regálu" in n for n in notes), notes)


# --------------------------------------------------------------------------- #
#  5) Deštníky a subchecklisty fungují dál
# --------------------------------------------------------------------------- #
class TestUmbrellasSurvive(Base):
    def test_inline_umbrella_matures_with_archived_children(self):
        p = self.write("CHECKLIST.md", HEAD + "## S\n\n"
                       + item(">", "T-100", "rodič", ["  - split-into: T-101, T-102"])
                       + "\n" + item("x", "T-101", "dítě", ["  - parent: T-100"])
                       + "\n" + item("x", "T-102", "dítě", ["  - parent: T-100"]))
        self.assertEqual(R.closable_umbrellas(self.read(p)), ["T-100"])
        self.archive(p)
        self.assertEqual(R.closable_umbrellas(self.read(p), p), ["T-100"],
                         "archivované děti přestaly rodiče zavírat")

    def test_done_parent_with_open_archived_child_is_still_an_error(self):
        """Kontrola nesmí archivací TIŠE přestat platit."""
        p = self.write("CHECKLIST.md", HEAD + "## S\n\n"
                       + item("x", "T-100", "rodič")
                       + "\n" + item(" ", "T-101", "dítě", ["  - parent: T-100"]))
        shelf = R.archive_items_path(p)
        self.write(os.path.basename(shelf), "# regál\n\n## S\n\n"
                   + item("x", "T-200", "jiná hotová"))
        errs = R.lint(self.read(p), p)
        self.assertTrue(any("umbrella T-100" in e for e in errs), errs)

    def test_linked_umbrella_with_all_children_archived_lints_clean(self):
        root = self.write("CHECKLIST.md", HEAD + "## S\n\n"
                          + item(">↑", "T-100", "deštník"))
        sub = self.write("czechlist/T-100-neco.md", HEAD + "## Kroky\n\n"
                         + item("x", "T-100.1") + "\n" + item("x", "T-100.2"))
        self.archive(sub)
        self.assertEqual(R.lint(self.read(root), root), [])
        self.assertEqual(R.lint(self.read(sub), sub), [])


class TestUmbrellaFileResolution(Base):
    """⚠️ Regresní osten. Regál subchecklistu je `<jméno>_ARCHIVE.md` — sourozenec ve
    stejném adresáři a se stejným prefixem, takže vzoru `T-019-*.md` VYHOVUJE. Bez
    vyloučení by první archivace dítěte udělala z rodiče E-UMBRELLA-AMBIGUOUS a
    `cz next` by ho přestal umět rozbalit. Selhalo by to tiše — deštník by se jen
    „přeskočil s hláškou"."""

    def setUp(self):
        super().setUp()
        self.root = self.write("CHECKLIST.md", HEAD + "## S\n\n"
                               + item(">↑", "T-019", "deštník"))
        self.sub = self.write("czechlist/T-019-uzivatele.md", HEAD + "## Kroky\n\n"
                              + item("x", "T-019.1") + "\n" + item(" ", "T-019.2"))
        self.archive(self.sub)

    def test_shelf_is_not_a_candidate_file(self):
        cands = R.umbrella_candidates("T-019", self.dir)
        self.assertEqual(cands, ["T-019-uzivatele.md"], cands)

    def test_umbrella_is_not_ambiguous(self):
        self.assertEqual(R.lint(self.read(self.root), self.root), [])

    def test_next_still_drills_down_into_the_child(self):
        nid, _f, notes = R.next_actionable_deep(self.read(self.root), self.root)
        self.assertEqual(nid, "T-019.2", notes)

    def test_dot_separator_for_children_still_holds(self):
        """Oddělovač dětí je TEČKA, slugu POMLČKA — regál na tom nic nemění."""
        self.assertTrue(os.path.exists(
            os.path.join(self.dir, "czechlist", "T-019-uzivatele_ARCHIVE.md")))
        self.assertIn("T-019.1", self.read(
            os.path.join(self.dir, "czechlist", "T-019-uzivatele_ARCHIVE.md")))


# --------------------------------------------------------------------------- #
#  6) Verifikace kousne — jinak je celá archivace jen elegantní mazání
# --------------------------------------------------------------------------- #
class TestArchiveRefusesToLie(Base):
    def setUp(self):
        super().setUp()
        self.text = (HEAD + "## S\n\n> - `INV-9` axiom\n\n"
                     + item("x", "T-001") + "\n" + item(" ", "T-002"))
        self.path = self.write("CHECKLIST.md", self.text)
        self.plan = CZ._archive_plan(self.text)
        self.new = self.text[:self.plan[0]["start"]] + self.text[self.plan[0]["end"]:]

    def _diffs(self, new=None, shelf=""):
        return CZ._archive_diffs(self.path, self.text, new if new is not None else self.new,
                                 "", shelf, self.plan)

    def test_clean_move_reports_no_difference(self):
        shelf = CZ._archive_merge("", "T", "CHECKLIST.md", self.plan)
        self.assertEqual(self._diffs(shelf=shelf), [])

    def test_block_missing_from_the_shelf_is_reported(self):
        self.assertTrue(any("verbatim" in d for d in self._diffs(shelf="# prázdný regál\n")))

    def test_lost_invariant_is_reported(self):
        broken = self.new.replace("> - `INV-9` axiom\n", "")
        shelf = CZ._archive_merge("", "T", "CHECKLIST.md", self.plan)
        self.assertTrue(any("INV" in d or "popisný" in d
                            for d in self._diffs(new=broken, shelf=shelf)))

    def test_lost_section_is_reported(self):
        broken = self.new.replace("## S\n", "")
        shelf = CZ._archive_merge("", "T", "CHECKLIST.md", self.plan)
        self.assertTrue(any("sekce" in d for d in self._diffs(new=broken, shelf=shelf)))

    def test_done_item_left_behind_is_reported(self):
        shelf = CZ._archive_merge("", "T", "CHECKLIST.md", self.plan)
        self.assertTrue(any("zůstalo" in d or "dvakrát" in d
                            for d in self._diffs(new=self.text, shelf=shelf)))

    def test_reordering_the_remaining_items_is_reported(self):
        text = (HEAD + "## S\n\n" + item("x", "T-001") + "\n" + item(" ", "T-002")
                + "\n" + item(" ", "T-003"))
        path = self.write("C4.md", text)
        plan = CZ._archive_plan(text)
        good = text[:plan[0]["start"]] + text[plan[0]["end"]:]
        swapped = (HEAD + "## S\n\n" + item(" ", "T-003") + "\n" + item(" ", "T-002"))
        shelf = CZ._archive_merge("", "T", "C4.md", plan)
        self.assertEqual(CZ._archive_diffs(path, text, good, "", shelf, plan), [])
        self.assertTrue(any("pořadí" in d for d in
                            CZ._archive_diffs(path, text, swapped, "", shelf, plan)))


class TestShelfLintRules(Base):
    def _lint(self, shelf_body):
        path = self.write("CHECKLIST.md", HEAD + "## S\n\n" + item(" ", "T-002"))
        self.write("CHECKLIST_ARCHIVE.md", "# regál\n\n## S\n\n" + shelf_body)
        return R.lint(self.read(path), path)

    def test_id_in_both_files_is_an_error(self):
        path = self.write("CHECKLIST.md", HEAD + "## S\n\n" + item("x", "T-001"))
        self.write("CHECKLIST_ARCHIVE.md", "# regál\n\n## S\n\n" + item("x", "T-001"))
        self.assertTrue(any("E-ARCHIVE-DUP" in e for e in R.lint(self.read(path), path)))

    def test_duplicate_id_inside_the_shelf_is_an_error(self):
        errs = self._lint(item("x", "T-001") + "\n" + item("x", "T-001"))
        self.assertTrue(any("E-ARCHIVE-DUP" in e for e in errs), errs)

    def test_open_item_in_the_shelf_is_an_error(self):
        errs = self._lint(item("Q", "T-001"))
        self.assertTrue(any("E-ARCHIVE-OPEN" in e for e in errs), errs)

    def test_done_without_proof_is_still_an_error_in_the_shelf(self):
        errs = self._lint("- [x] `T-001` bez důkazu\n")
        self.assertTrue(any("proof" in e for e in errs), errs)

    def test_clean_shelf_lints_clean(self):
        self.assertEqual(self._lint(item("x", "T-001")), [])


class TestValidateTreatsArchivingAsAMove(Base):
    def test_archived_id_is_not_reported_as_lost(self):
        before = HEAD + "## S\n\n" + item("x", "T-001") + "\n" + item(" ", "T-002")
        path = self.write("CHECKLIST.md", before)
        self.archive(path)
        after = self.read(path).replace("- round: 7", "- round: 8")
        self.assertEqual([e for e in R.validate(before, after, path) if "zmizela" in e], [])

    def test_mention_of_a_foreign_id_moves_with_the_block(self):
        """⚠️ `item_ids` bere KAŽDÉ backtickované ID, i pouhou zmínku v cizím poli.
        Když se s archivovaným blokem odstěhuje zmínka o `T-315.4` (dítě subchecklistu,
        které v kořeni nikdy položkou nebylo), nesmí to vypadat jako ztracené ID.
        Chyceno `cz check --since` na ostré migraci mBlue, ne v testu."""
        before = (HEAD + "## S\n\n"
                  + item("x", "T-001", "hotová", ["  - notes-agent: viz `T-315.4`"])
                  + "\n" + item(" ", "T-002"))
        path = self.write("CHECKLIST.md", before)
        self.archive(path)
        after = self.read(path).replace("- round: 7", "- round: 8")
        self.assertNotIn("T-315.4", after)
        self.assertEqual([e for e in R.validate(before, after, path) if "zmizela" in e], [])

    def test_really_lost_id_is_still_reported(self):
        before = HEAD + "## S\n\n" + item("x", "T-001") + "\n" + item(" ", "T-002")
        path = self.write("CHECKLIST.md", before)
        after = (HEAD + "## S\n\n" + item("x", "T-001")).replace("- round: 7", "- round: 8")
        self.assertTrue(any("zmizela" in e for e in R.validate(before, after, path)))


class TestNoShelfNoChange(Base):
    """Projekt bez regálu se musí chovat PŘESNĚ jako před R-10 — jinak by se migrace
    nedala zavádět po kouskách a upstream by ji nesměl vydat."""

    def setUp(self):
        super().setUp()
        self.text = HEAD + "## S\n\n" + item("x", "T-001") + "\n" + item(" ", "T-002")
        self.path = self.write("CHECKLIST.md", self.text)

    def test_read_overlay_is_the_file_itself(self):
        self.assertEqual(R.read_overlay(self.path), self.text)

    def test_archived_sets_are_empty(self):
        self.assertEqual(R.archived_ids(self.path), set())
        self.assertEqual(R.archived_done_ids(self.path), set())

    def test_done_ids_with_and_without_path_agree(self):
        self.assertEqual(R.done_ids(self.text), R.done_ids(self.text, self.path))

    def test_lint_adds_no_archive_finding(self):
        self.assertEqual(R.lint(self.text, self.path), R.lint(self.text))


if __name__ == "__main__":
    unittest.main(verbosity=2)
