#!/usr/bin/env python3
"""R-4 — tvrdý strop na řádek logu + `cz log --since-round`.

    python3 tests/test_log_cap.py

PROČ EXISTUJE: `CHECKLIST.md.log` v mBlue měl 31. 7. 2026 390 řádků / 340 KB při pravidle
„jeden řádek na kolo" — medián 380 znaků, nejdelší 9 628. Ani jeden z nich nenapsal runner
(`append_log` má krátký strukturovaný tvar); všechny píše `cz log` nebo ruka. Poslední tři
řádky, které jako jediné čte audit dalšího kola, vážily 6,9 KB — víc než půlka celého
kolového balíčku (R-1). Varování `W-LOG-LINE` na to existovalo od v0.8.0 a nikoho nezastavilo.

Pracuje výhradně nad dočasnými soubory ve vlastním tempdiru.
"""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CZ = os.path.join(ROOT, "cz")

HEAD = ("<!-- lcl:v1 -->\n# T\n\n## Meta\n- lang: cs\n- round: 3\n- next-id: T-900\n"
        "{meta}\n## Fronta\n\n- [ ] `T-001` položka\n  - depends-on: —\n  - proof:\n")


class Sandbox:
    def __init__(self, meta="", log=None):
        self.meta, self.log = meta, log

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.path = os.path.join(self.root, "CHECKLIST.md")
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(HEAD.format(meta=self.meta))
        if self.log is not None:
            with open(self.path + ".log", "w", encoding="utf-8") as f:
                f.write(self.log)
        return self

    def __exit__(self, *a):
        self.tmp.cleanup()

    def cz(self, *args):
        return subprocess.run([sys.executable, CZ, "-f", self.path, *args],
                              capture_output=True, text=True, cwd=self.root)

    def logtext(self):
        p = self.path + ".log"
        if not os.path.exists(p):
            return ""
        with open(p, encoding="utf-8") as f:
            return f.read()

    def filetext(self):
        with open(self.path, encoding="utf-8") as f:
            return f.read()


class TestHardCap(unittest.TestCase):
    """Přejímka R-4: `cz log "<500 znaků>"` skončí chybou a NIC nezapíše."""

    def test_long_line_is_refused_and_nothing_is_written(self):
        with Sandbox(log="") as s:
            r = s.cz("log", "x" * 500)
            self.assertNotEqual(r.returncode, 0, "dlouhý řádek musí skončit nenulově")
            self.assertEqual(s.logtext(), "", "po odmítnutí nesmí v logu být nic")

    def test_short_line_passes(self):
        with Sandbox(log="") as s:
            r = s.cz("log", "R4 · stavitel · done T-001")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("done T-001", s.logtext())

    def test_line_exactly_at_cap_passes(self):
        with Sandbox(log="") as s:
            # „- " si cz doplní sám, takže text má být o 2 znaky kratší než strop
            r = s.cz("log", "y" * 198)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(len(s.logtext().strip()), 200)

    def test_one_char_over_cap_is_refused(self):
        with Sandbox(log="") as s:
            self.assertNotEqual(s.cz("log", "y" * 199).returncode, 0)
            self.assertEqual(s.logtext(), "")

    def test_error_names_the_limit_and_the_way_out(self):
        with Sandbox(log="") as s:
            msg = s.cz("log", "x" * 500).stderr
            self.assertIn("200", msg)
            self.assertIn("commit", msg.lower(), "hláška má poslat detail do commitu")
            self.assertIn("--max-chars", msg, "hláška má nabídnout vědomé přebití")

    def test_refused_text_is_echoed_so_it_is_not_lost(self):
        with Sandbox(log="") as s:
            msg = s.cz("log", "PODSTATNÉ " + "x" * 500).stderr
            self.assertIn("PODSTATNÉ", msg, "odmítnutý text se nesmí ztratit beze stopy")


class TestCapIsConfigurable(unittest.TestCase):
    def test_flag_overrides_default(self):
        with Sandbox(log="") as s:
            self.assertEqual(s.cz("log", "x" * 300, "--max-chars", "400").returncode, 0)
            self.assertEqual(len(s.logtext().strip()), 302)

    def test_meta_overrides_default(self):
        with Sandbox(meta="- max-log-chars: 400\n", log="") as s:
            self.assertEqual(s.cz("log", "x" * 300).returncode, 0)

    def test_flag_beats_meta(self):
        """Výslovné je silnější než nastavené — i směrem dolů."""
        with Sandbox(meta="- max-log-chars: 400\n", log="") as s:
            self.assertNotEqual(s.cz("log", "x" * 300, "--max-chars", "50").returncode, 0)
            self.assertEqual(s.logtext(), "")

    def test_broken_meta_value_falls_back_to_default(self):
        """Rozbitá konfigurace nesmí shodit příkaz, který s ní jen počítá."""
        with Sandbox(meta="- max-log-chars: nesmysl\n", log="") as s:
            self.assertEqual(s.cz("log", "krátké").returncode, 0)
            self.assertNotEqual(s.cz("log", "x" * 500).returncode, 0)


class TestInFileLogIsCappedToo(unittest.TestCase):
    """Strop nesmí jít obejít tím, že projekt má ## Log v souboru místo sidecaru."""

    def test_in_file_log_refuses_long_line(self):
        with Sandbox() as s:
            with open(s.path, "a", encoding="utf-8") as f:
                f.write("\n## Log\n\n- R1 · start\n")
            before = s.filetext()
            self.assertNotEqual(s.cz("log", "x" * 500).returncode, 0)
            self.assertEqual(s.filetext(), before,
                             "soubor se po odmítnutí nesmí změnit")


class TestSinceRound(unittest.TestCase):
    LOG = ("- R1 · a · start\n- R2 · a · done T-001\n"
           "- sync · přeskládáno\n- R10 · b · done T-002\n- R11 · b · REOPEN T-002\n")

    def test_since_round_filters(self):
        with Sandbox(log=self.LOG) as s:
            out = s.cz("log", "--since-round", "10").stdout
            self.assertIn("R10", out)
            self.assertIn("R11", out)
            self.assertNotIn("R1 ·", out)
            self.assertNotIn("R2 ·", out)

    def test_lines_without_round_number_are_excluded(self):
        with Sandbox(log=self.LOG) as s:
            self.assertNotIn("sync", s.cz("log", "--since-round", "2").stdout)

    def test_round_11_is_not_matched_as_round_1(self):
        """R11 ≥ R10 se počítá číselně, ne řetězcově."""
        with Sandbox(log=self.LOG) as s:
            self.assertIn("R11", s.cz("log", "--since-round", "11").stdout)
            self.assertNotIn("R10", s.cz("log", "--since-round", "11").stdout)

    def test_empty_selection_says_so(self):
        with Sandbox(log=self.LOG) as s:
            r = s.cz("log", "--since-round", "99")
            self.assertEqual(r.returncode, 0)
            self.assertIn("R99", r.stdout)

    def test_tail_still_works(self):
        with Sandbox(log=self.LOG) as s:
            out = s.cz("log", "--tail", "2").stdout
            self.assertIn("R11", out)
            self.assertNotIn("R1 ·", out)


class TestAcceptance(unittest.TestCase):
    """Přejímka R-4: přírůstek sidecaru za 50 kol < 15 KB."""

    def test_fifty_rounds_stay_under_15kb(self):
        with Sandbox(log="") as s:
            for i in range(50):
                r = s.cz("log", f"R{i} · stavitel · done T-{i:03d} · proof v commitu")
                self.assertEqual(r.returncode, 0, r.stderr)
            grew = len(s.logtext().encode())
            self.assertLess(grew, 15 * 1024,
                            f"50 kol dalo {grew} B, strop přejímky je 15 KB")

    def test_worst_case_fifty_rounds_at_the_cap(self):
        """I kdyby každé kolo psalo přesně na strop, 50 kol se do 15 KB vejde."""
        self.assertLess(50 * 200, 15 * 1024)


if __name__ == "__main__":
    unittest.main(verbosity=2)
