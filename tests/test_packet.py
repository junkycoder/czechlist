#!/usr/bin/env python3
"""R-1 — kolový balíček (`cz next --packet`).

    python3 tests/test_packet.py

PROČ EXISTUJE: kolo v mBlue platilo ~90–110k tokenů vstupní daně, než napsalo první
řádek kódu — načetlo celý `CHECKLIST.md` (262 KB), a protože ten se nevejde do jednoho
čtení (limit 256 KB), grepovalo po částech a stavělo si obraz z výseku. Balíček je
soběstačný vstup pro JEDNO kolo: kolo pak `CHECKLIST.md` neotvírá vůbec.

Pracuje výhradně nad dočasnými soubory ve vlastním tempdiru.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CZ = os.path.join(ROOT, "cz")

MAIN = """<!-- lcl:v1 -->
# Projekt

## Meta
- lang: cs
- round: 261
- next-id: T-900
- version: 0.1.0
- lock: none

## Sekce A — první
> **Definition of Done:** sekce A je hotová, když projde audit.
> Invariant `INV-1`: čísla se formátují s nedělitelnou mezerou.

- [x] `T-001` hotová položka
  - depends-on: —
  - proof: viz `a1b2c3d4e5f`

- [ ] `T-002` položka k práci
  - depends-on: T-001
  - why: protože to Dan chtěl
  - kontext: archiv → [ARCHIV.md](ARCHIV.md#t-002)
  - notes-agent: pozor na light mód
  - proof:

- [ ] `T-003` další v pořadí
  - depends-on: —
  - proof:

## Sekce B — druhá
> Invariant `INV-2`: nikdy nesahat na produkci.

- [ ] `T-004` položka z jiné sekce
  - depends-on: —
  - proof:
"""

ARCHIV = """# Archiv

### T-002

**ZADÁNÍ (Dan, doslova):** „udělej to poradne"

Dlouhý kontext, který v živém souboru nemá co dělat.

### T-004

Kontext čtvrté položky.
"""


class Sandbox:
    def __init__(self, main=MAIN, archiv=ARCHIV, log="- R260 · a · done T-001\n"):
        self.main, self.archiv, self.log = main, archiv, log

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.path = os.path.join(self.root, "CHECKLIST.md")
        self._w("CHECKLIST.md", self.main)
        if self.archiv is not None:
            self._w("ARCHIV.md", self.archiv)
        if self.log is not None:
            self._w("CHECKLIST.md.log", self.log)
        return self

    def __exit__(self, *a):
        self.tmp.cleanup()

    def _w(self, name, text):
        p = os.path.join(self.root, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def cz(self, *args):
        return subprocess.run([sys.executable, CZ, "-f", self.path, *args],
                              capture_output=True, text=True, cwd=self.root)

    def packet(self, *args):
        r = self.cz("next", "--packet", *args)
        assert r.returncode == 0, r.stderr
        return r.stdout


class TestPacketContents(unittest.TestCase):
    """Sedm bodů zadání + osmý (audit předchůdce), na kterém stojí LCL krok 2."""

    def test_1_meta_is_present(self):
        out = Sandbox().__enter__().packet()
        for key in ("round: 261", "next-id: T-900", "lock: none", "version: 0.1.0"):
            self.assertIn(key, out)

    def test_2_item_is_verbatim_including_notes_agent(self):
        with Sandbox() as s:
            out = s.packet()
            self.assertIn("T-002", out)
            self.assertIn("notes-agent: pozor na light mód", out)
            self.assertIn("why: protože to Dan chtěl", out)

    def test_3_kontext_is_resolved_inline_not_a_link(self):
        with Sandbox() as s:
            out = s.packet()
            self.assertIn("udělej to poradne", out, "blok z archivu má být vložený INLINE")

    def test_3b_kontext_of_another_item_is_not_pulled_in(self):
        with Sandbox() as s:
            self.assertNotIn("Kontext čtvrté položky", s.packet())

    def test_4_depends_on_is_resolved_to_state_and_title(self):
        with Sandbox() as s:
            out = s.packet()
            self.assertIn("T-001 · [x] · hotová položka", out,
                          "depends-on má být ID · stav · titulek, ne jen ID")

    def test_5_invariants_of_the_section_are_included(self):
        with Sandbox() as s:
            self.assertIn("INV-1", s.packet())

    def test_5b_invariants_of_other_sections_are_not(self):
        with Sandbox() as s:
            self.assertNotIn("INV-2", s.packet(),
                             "sekce, které se položka netýká, do balíčku nepatří")

    def test_6_definition_of_done_of_the_section(self):
        with Sandbox() as s:
            self.assertIn("Definition of Done", s.packet())

    def test_7_last_three_log_lines(self):
        log = "".join(f"- R{i} · a · kolo {i}\n" for i in range(250, 261))
        with Sandbox(log=log) as s:
            out = s.packet()
            for i in (258, 259, 260):
                self.assertIn(f"kolo {i}", out)
            self.assertNotIn("kolo 257", out, "z logu patří do balíčku poslední TŘI řádky")

    def test_8_predecessor_block_for_the_audit(self):
        """Bez bloku předchůdce nemá kolo jak udělat krok 2 a stejně si otevře
        CHECKLIST.md — čímž balíček ztrácí smysl. 84 REOPEN za 260 kol vzniklo tady."""
        with Sandbox() as s:
            out = s.packet()
            self.assertIn("Audit předchůdce", out)
            self.assertIn("T-001", out)
            self.assertIn("a1b2c3d4e5f", out, "proof předchůdce má být vidět")


class TestPacketExcludes(unittest.TestCase):
    """Co v balíčku SCHVÁLNĚ není."""

    def test_other_items_are_not_included(self):
        with Sandbox() as s:
            out = s.packet()
            self.assertNotIn("T-003", out, "ostatní položky do balíčku nepatří")
            self.assertNotIn("T-004", out)

    def test_whole_archive_is_not_included(self):
        with Sandbox() as s:
            self.assertNotIn("Kontext čtvrté položky", s.packet())

    def test_log_history_is_not_included(self):
        log = "".join(f"- R{i} · a · kolo {i}\n" for i in range(1, 261))
        with Sandbox(log=log) as s:
            self.assertNotIn("kolo 1 ", s.packet())


class TestPacketIsSelfSufficient(unittest.TestCase):
    def test_packet_is_far_smaller_than_the_checklist(self):
        with Sandbox() as s:
            self.assertLess(len(s.packet().encode()), len(MAIN.encode()) * 2)

    def test_says_which_file_the_round_happens_in(self):
        with Sandbox() as s:
            self.assertIn("CHECKLIST.md", s.packet())


class TestUmbrellaChild(unittest.TestCase):
    """Deštník `[>↑]`: položka žije v subchecklistu (invarianty 6 a 9)."""

    MAIN = MAIN.replace("- [ ] `T-002` položka k práci",
                        "- [>↑] `T-002` deštník").replace(
        "  - why: protože to Dan chtěl\n", "").replace(
        "  - kontext: archiv → [ARCHIV.md](ARCHIV.md#t-002)\n", "").replace(
        "  - notes-agent: pozor na light mód\n", "")
    SUB = """<!-- lcl:v1 -->
# T-002

## Meta
- round: 0
- next-id: T-002.3
- lock: none

## Fronta

- [ ] `T-002.1` dítě deštníku
  - depends-on: —
  - proof:
"""

    def _sandbox(self):
        s = Sandbox(main=self.MAIN).__enter__()
        s._w(os.path.join("czechlist", "T-002-destnik.md"), self.SUB)
        return s

    def test_packet_is_built_for_the_child_not_the_umbrella(self):
        s = self._sandbox()
        try:
            out = s.packet()
            self.assertIn("T-002.1", out)
            self.assertIn("czechlist/T-002-destnik.md", out)
        finally:
            s.__exit__()

    def test_round_comes_from_the_root_not_the_subchecklist(self):
        """Čítač kola je jeden pro celou smyčku. Subchecklist má `round: 0` a brát ho
        odtamtud znamená hlásit „kolo 0", když jich proběhlo 261."""
        s = self._sandbox()
        try:
            self.assertIn("round: 261", s.packet())
        finally:
            s.__exit__()

    def test_next_id_comes_from_the_child_series(self):
        """Globální next-id se kvůli dětem neposouvá (invariant 8)."""
        s = self._sandbox()
        try:
            self.assertIn("next-id: T-002.3", s.packet())
        finally:
            s.__exit__()


class TestBatch(unittest.TestCase):
    """Přejímka: `--batch` se seznamem ID vrátí balíček, kde je každý invariant
    a každý řádek DoD PRÁVĚ JEDNOU."""

    def test_batch_contains_all_requested_items(self):
        with Sandbox() as s:
            r = s.cz("next", "--batch", "T-002,T-003,T-004")
            self.assertEqual(r.returncode, 0, r.stderr)
            for i in ("T-002", "T-003", "T-004"):
                self.assertIn(i, r.stdout)

    def test_invariants_are_deduplicated(self):
        with Sandbox() as s:
            out = s.cz("next", "--batch", "T-002,T-003").stdout
            self.assertEqual(out.count("INV-1"), 1,
                             "invariant sdílené sekce se nesmí opakovat u každé položky")

    def test_definition_of_done_is_deduplicated(self):
        with Sandbox() as s:
            out = s.cz("next", "--batch", "T-002,T-003").stdout
            self.assertEqual(out.count("Definition of Done:"), 1)

    def test_both_sections_appear_when_batch_spans_them(self):
        with Sandbox() as s:
            out = s.cz("next", "--batch", "T-002,T-004").stdout
            self.assertIn("INV-1", out)
            self.assertIn("INV-2", out)

    def test_unknown_id_is_reported_not_silently_dropped(self):
        with Sandbox() as s:
            r = s.cz("next", "--batch", "T-002,T-999")
            self.assertIn("T-999", r.stdout + r.stderr)

    def test_empty_batch_is_an_error(self):
        with Sandbox() as s:
            self.assertNotEqual(s.cz("next", "--batch", " ,, ").returncode, 0)


class TestMaxKb(unittest.TestCase):
    """Strop nesmí zastavit kolo, dokud je co zkrátit — a zkracovat musí HLASITĚ."""

    BIG = MAIN
    BIGARCH = ARCHIV.replace("Dlouhý kontext, který v živém souboru nemá co dělat.",
                             "\n".join(f"řádek kontextu {i}" for i in range(800)))

    def test_oversized_kontext_is_truncated_not_fatal(self):
        with Sandbox(archiv=self.BIGARCH) as s:
            r = s.cz("next", "--packet", "--max-kb", "5")
            self.assertEqual(r.returncode, 0, "strop nesmí zastavit kolo, když jde zkrátit")
            self.assertIn("ZKRÁCENO", r.stdout, "zkrácení musí být hlasité, ne tiché")

    def test_truncation_points_to_where_the_rest_is(self):
        with Sandbox(archiv=self.BIGARCH) as s:
            out = s.cz("next", "--packet", "--max-kb", "5").stdout
            self.assertIn("ARCHIV.md", out)

    def test_item_block_itself_is_never_truncated(self):
        with Sandbox(archiv=self.BIGARCH) as s:
            out = s.cz("next", "--packet", "--max-kb", "5").stdout
            self.assertIn("notes-agent: pozor na light mód", out,
                          "položka je to, kvůli čemu balíček vzniká — nezkracuje se")

    def test_impossible_cap_fails_loudly_and_prints_nothing(self):
        with Sandbox() as s:
            r = s.cz("next", "--packet", "--max-kb", "1")
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("E-PACKET-TOO-BIG", r.stderr)
            self.assertNotIn("notes-agent", r.stdout, "při pádu se nevypisuje nic")

    def test_error_says_what_inflated_it(self):
        with Sandbox() as s:
            err = s.cz("next", "--packet", "--max-kb", "1").stderr
            self.assertIn("položka", err)

    def test_meta_can_set_the_cap(self):
        with Sandbox(main=MAIN.replace("- lock: none", "- lock: none\n- max-packet-kb: 1")) as s:
            self.assertNotEqual(s.cz("next", "--packet").returncode, 0)

    def test_does_not_hang_on_repeated_shrinking(self):
        """Regrese: zkrácený blok bývá pořád největší, takže se bez zábrany řezal
        donekonečna a příkaz se zasekl."""
        with Sandbox(archiv=self.BIGARCH) as s:
            r = subprocess.run([sys.executable, CZ, "-f", s.path, "next", "--packet",
                                "--max-kb", "5"], capture_output=True, text=True,
                               cwd=s.root, timeout=30)
            self.assertEqual(r.returncode, 0)


class TestOutputForms(unittest.TestCase):
    def test_out_writes_a_file(self):
        with Sandbox() as s:
            dst = os.path.join(s.root, "packet.md")
            r = s.cz("next", "--packet", "--out", dst)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(dst, encoding="utf-8") as f:
                self.assertIn("T-002", f.read())

    def test_json_is_machine_readable(self):
        with Sandbox() as s:
            d = json.loads(s.packet("--json"))
            self.assertEqual(d["round"], 261)
            self.assertEqual([i["id"] for i in d["items"]], ["T-002"])
            self.assertEqual(d["predecessor"]["id"], "T-001")
            self.assertTrue(d["items"][0]["kontext"], "kontext má být rozřešený i v json")

    def test_plain_next_still_prints_just_the_block(self):
        """Bez --packet se `cz next` nesmí chovat jinak než dřív."""
        with Sandbox() as s:
            out = s.cz("next").stdout
            self.assertIn("T-002", out)
            self.assertNotIn("Kolový balíček", out)
            self.assertNotIn("Audit předchůdce", out)


class TestDegradesGracefully(unittest.TestCase):
    def test_missing_archive_is_reported_not_fatal(self):
        with Sandbox(archiv=None) as s:
            r = s.cz("next", "--packet")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("nerozřešeno", r.stdout)

    def test_missing_anchor_is_reported_not_fatal(self):
        with Sandbox(archiv="# Archiv\n\n### T-999\n\nnic\n") as s:
            r = s.cz("next", "--packet")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("nerozřešeno", r.stdout)

    def test_empty_log_is_not_fatal(self):
        with Sandbox(log="") as s:
            self.assertEqual(s.cz("next", "--packet").returncode, 0)

    def test_no_predecessor_is_not_fatal(self):
        main = MAIN.replace("- [x] `T-001` hotová položka", "- [ ] `T-001` nehotová")
        with Sandbox(main=main, log="") as s:
            self.assertEqual(s.cz("next", "--packet").returncode, 0)


class TestDefaultCapDoesNotCutTheAudit(unittest.TestCase):
    """Výchozí strop byl 20 KB; měření na 127 otevřených položkách ostrého nasazení
    ukázalo, že při něm 3 balíčky přetečou — a VŠECHNY tři řezy jdou do bloku
    předchůdce nebo rozřešeného kontextu, tedy do vstupu pro krok 2 a krok 4.
    Medián se zvednutím na 32 KB nezmění (+83 B), takže typické kolo neplatí nic."""

    def test_default_is_32(self):
        import importlib.machinery, importlib.util
        loader = importlib.machinery.SourceFileLoader("czpk", CZ)
        spec = importlib.util.spec_from_loader("czpk", loader)
        m = importlib.util.module_from_spec(spec)
        sys.modules["czpk"] = m
        sys.argv = ["cz"]
        loader.exec_module(m)
        self.assertEqual(m.PACKET_MAX_KB, 32)

    def test_big_item_keeps_its_audit_under_the_default(self):
        big = ARCHIV.replace("Dlouhý kontext, který v živém souboru nemá co dělat.",
                             "\n".join(f"kontextový řádek {i}" for i in range(600)))
        with Sandbox(archiv=big) as s:
            out = s.packet()
            self.assertIn("Audit předchůdce", out)
            self.assertIn("a1b2c3d4e5f", out, "proof předchůdce se nesmí uříznout")
            self.assertNotIn("ZKRÁCENO", out, "při výchozím stropu se řezat nemá")


if __name__ == "__main__":
    unittest.main(verbosity=2)
