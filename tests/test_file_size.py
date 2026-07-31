#!/usr/bin/env python3
"""R-2 — E-FILE-SIZE jako chyba, velikostní ráčna a odsun dlouhých polí do archivu.

    python3 tests/test_file_size.py

PROČ EXISTUJE: `W-FILE-SIZE` svítilo v mBlue 56 kol po sobě a `cz check` u něj končil
exit 0. R259 zeštíhlil soubor 570 → 226 KB celým čistícím kolem a zapsal do logu
„W-FILE-SIZE po 56 kolech ZMIZEL"; o den později hlásil check 261 KB a jelo se dál.
Celé kolo koupilo jeden den. Varování, které nikoho nezastaví, je dokumentace.

Nejdůležitější test v tomhle souboru je `TestShrinkingWriteAlwaysPasses`: kdyby se
u zápisu hlídala absolutní velikost místo přírůstku, nástroj by si nad limitem
zabetonoval vlastní únikovou cestu a projekt by nešlo ani zeštíhlit.

Pracuje výhradně nad dočasnými soubory ve vlastním tempdiru.
"""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CZ = os.path.join(ROOT, "cz")


def head(meta=""):
    return ("<!-- lcl:v1 -->\n# T\n\n## Meta\n- lang: cs\n- version: 0.1.0\n"
            "- round: 3\n- next-id: T-900\n- lock: none\n" + meta +
            "\n## Fronta\n\n")


def item(id_="T-001", state=" ", extra=""):
    return f"- [{state}] `{id_}` položka {id_}\n  - depends-on: —\n  - proof:\n{extra}"


class Sandbox:
    def __init__(self, text):
        self.text = text

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.path = os.path.join(self.root, "CHECKLIST.md")
        self.write(self.text)
        return self

    def __exit__(self, *a):
        self.tmp.cleanup()

    def write(self, text):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(text)

    def read(self, name="CHECKLIST.md"):
        p = os.path.join(self.root, name)
        if not os.path.exists(p):
            return ""
        with open(p, encoding="utf-8") as f:
            return f.read()

    def size(self):
        return os.path.getsize(self.path)

    def cz(self, *args):
        return subprocess.run([sys.executable, CZ, "-f", self.path, *args],
                              capture_output=True, text=True, cwd=self.root)


def padded(kb, meta=""):
    """Soubor o zhruba `kb` kilobajtech."""
    t = head(meta) + item()
    pad = "\n<!-- " + "x" * (kb * 1024) + " -->\n"
    return t + pad


class TestCheckFailsOverTheCap(unittest.TestCase):
    """Přejímka: `cz check` nad souborem > max-kb skončí NENULOVĚ."""

    def test_check_fails_over_cap(self):
        with Sandbox(padded(30, "- max-kb: 10\n")) as s:
            r = s.cz("check")
            self.assertNotEqual(r.returncode, 0, "check nad stropem musí padnout")
            self.assertIn("E-FILE-SIZE", r.stdout + r.stderr)

    def test_check_passes_under_cap(self):
        with Sandbox(padded(5, "- max-kb: 60\n")) as s:
            self.assertEqual(s.cz("check").returncode, 0)

    def test_no_cap_configured_means_no_error(self):
        """v0.9.0 nesmí den po nasazení rozsvítit červenou nad běžícím projektem."""
        with Sandbox(padded(300)) as s:
            r = s.cz("check")
            self.assertEqual(r.returncode, 0)
            self.assertIn("W-FILE-SIZE-UNSET", r.stdout)

    def test_unset_warning_names_the_command_that_fixes_it(self):
        with Sandbox(padded(300)) as s:
            self.assertIn("--arm-size", s.cz("check").stdout)

    def test_unset_warning_is_silent_for_small_files(self):
        with Sandbox(head() + item()) as s:
            self.assertNotIn("W-FILE-SIZE-UNSET", s.cz("check").stdout)


class TestShrinkingWriteAlwaysPasses(unittest.TestCase):
    """NEJDŮLEŽITĚJŠÍ TŘÍDA. Nad limitem se hlídá PŘÍRŮSTEK, ne absolutní velikost —
    jinak si nástroj zabetonuje vlastní únikovou cestu a soubor nejde ani zeštíhlit."""

    def test_growing_write_over_cap_is_refused(self):
        with Sandbox(padded(30, "- max-kb: 10\n")) as s:
            before = s.size()
            r = s.cz("ask", "T-001", "-q", "otázka, která soubor zvětší")
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("E-FILE-SIZE", r.stdout + r.stderr)
            self.assertEqual(s.size(), before, "po odmítnutí se soubor nesmí změnit")

    def test_shrinking_write_over_cap_passes(self):
        with Sandbox(padded(30, "- max-kb: 10\n")) as s:
            # `cz resolve` přesune položku z ## Nahlášené — místo toho zmenšíme přímo:
            # simulace toho, co dělá `cz slim` — zápis, který soubor zmenší.
            smaller = padded(20, "- max-kb: 10\n")
            import importlib.machinery
            import importlib.util
            loader = importlib.machinery.SourceFileLoader("czm", CZ)
            spec = importlib.util.spec_from_loader("czm", loader)
            m = importlib.util.module_from_spec(spec)
            sys.modules["czm"] = m
            sys.argv = ["cz"]
            loader.exec_module(m)
            errs = m.R.file_size_errors(smaller, 10, before=s.read())
            self.assertEqual(errs, [], "zmenšující zápis musí projít i vysoko nad stropem")

    def test_equal_size_write_over_cap_passes(self):
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader("czm2", CZ)
        spec = importlib.util.spec_from_loader("czm2", loader)
        m = importlib.util.module_from_spec(spec)
        sys.modules["czm2"] = m
        sys.argv = ["cz"]
        loader.exec_module(m)
        t = padded(30, "- max-kb: 10\n")
        self.assertEqual(m.R.file_size_errors(t, 10, before=t), [])

    def test_growing_write_under_cap_passes(self):
        with Sandbox(padded(5, "- max-kb: 60\n")) as s:
            r = s.cz("ask", "T-001", "-q", "otázka")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_error_says_the_shrinking_way_out(self):
        with Sandbox(padded(30, "- max-kb: 10\n")) as s:
            msg = s.cz("ask", "T-001", "-q", "otázka").stdout
            self.assertIn("slim", msg, "hláška má ukázat cestu ven")


class TestRatchet(unittest.TestCase):
    """`max-kb` se sama nikdy nezvyšuje."""

    def test_arm_sets_cap_to_today(self):
        with Sandbox(padded(200)) as s:
            r = s.cz("sync", "--arm-size")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("max-kb:", s.read())
            self.assertEqual(s.cz("check").returncode, 0,
                             "po natažení musí být check zelený — ráčna nesmí nic shodit")

    def test_arm_never_goes_below_sixty_for_small_files(self):
        with Sandbox(head() + item()) as s:
            s.cz("sync", "--arm-size")
            self.assertIn("- max-kb: 60", s.read())

    def test_arm_refuses_to_raise_the_cap(self):
        with Sandbox(padded(5, "- max-kb: 20\n")) as s:
            r = s.cz("sync", "--arm-size", "--max-kb", "500")
            self.assertNotEqual(r.returncode, 0, "ráčna jde jen dolů")
            self.assertIn("- max-kb: 20", s.read())

    def test_arm_can_lower_the_cap(self):
        with Sandbox(padded(5, "- max-kb: 100\n")) as s:
            self.assertEqual(s.cz("sync", "--arm-size", "--max-kb", "40").returncode, 0)
            self.assertIn("- max-kb: 40", s.read())

    def test_force_can_raise_it_deliberately(self):
        with Sandbox(padded(5, "- max-kb: 20\n")) as s:
            self.assertEqual(
                s.cz("sync", "--arm-size", "--max-kb", "500", "--force").returncode, 0)
            self.assertIn("- max-kb: 500", s.read())

    def test_arm_on_missing_file_is_an_error(self):
        with Sandbox(head()) as s:
            os.remove(s.path)
            self.assertNotEqual(s.cz("sync", "--arm-size").returncode, 0)


class TestLongFieldGoesToArchive(unittest.TestCase):
    """Přejímka: `cz done T-X --proof "<300 řádků>"` zapíše do živého souboru stub
    a plný text najde v archivu pod `### T-X`; zpětný odkaz existuje."""

    LONG = "\n".join(f"řádek důkazu {i}" for i in range(300))

    def test_long_proof_is_archived_and_live_file_gets_a_stub(self):
        with Sandbox(head() + item()) as s:
            r = s.cz("done", "T-001", "--proof", self.LONG)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            live = s.read()
            self.assertIn("archivu", live)
            self.assertNotIn("řádek důkazu 299", live, "plný text nepatří do živého souboru")
            arch = s.read("CHECKLIST_DONE.md")
            self.assertIn("### T-001", arch)
            self.assertIn("řádek důkazu 299", arch)

    def test_backlink_points_at_the_archive_file(self):
        with Sandbox(head() + item()) as s:
            s.cz("done", "T-001", "--proof", self.LONG)
            self.assertIn("CHECKLIST_DONE.md", s.read())

    def test_live_file_barely_grows(self):
        with Sandbox(head() + item()) as s:
            before = s.size()
            s.cz("done", "T-001", "--proof", self.LONG)
            self.assertLess(s.size() - before, 500,
                            "300 řádků důkazu smí živý soubor zvětšit jen o stub")

    def test_short_proof_stays_inline(self):
        with Sandbox(head() + item()) as s:
            s.cz("done", "T-001", "--proof", "viz commit `a1b2c3d`")
            self.assertIn("a1b2c3d", s.read())
            self.assertEqual(s.read("CHECKLIST_DONE.md"), "")

    def test_cap_is_configurable(self):
        with Sandbox(head("- max-field-lines: 2\n") + item()) as s:
            s.cz("done", "T-001", "--proof", "řádek 1\nřádek 2\nřádek 3")
            self.assertIn("### T-001", s.read("CHECKLIST_DONE.md"))

    def test_archive_target_is_configurable(self):
        with Sandbox(head("- archive-done: MUJ_ARCHIV.md\n") + item()) as s:
            s.cz("done", "T-001", "--proof", self.LONG)
            self.assertIn("### T-001", s.read("MUJ_ARCHIV.md"))

    def test_archive_never_overwrites_an_existing_anchor(self):
        """Archiv je jediná kopie toho textu — přepsat ho znamená ztratit ho."""
        with Sandbox(head() + item() + "\n" + item("T-002")) as s:
            s.cz("done", "T-001", "--proof", self.LONG)
            s.cz("done", "T-001", "--proof", "\n".join(f"druhý zápis {i}" for i in range(300)))
            arch = s.read("CHECKLIST_DONE.md")
            self.assertIn("řádek důkazu 299", arch, "první zápis se nesmí ztratit")
            self.assertIn("druhý zápis 299", arch)

    def test_long_dispute_and_blocker_go_to_the_live_archive(self):
        with Sandbox(head() + item() + "\n" + item("T-002")) as s:
            s.cz("dispute", "T-001", "--why", self.LONG)
            s.cz("block", "T-002", "--blocker", self.LONG)
            arch = s.read("CHECKLIST_QUESTIONS.md")
            self.assertIn("### T-001", arch)
            self.assertIn("### T-002", arch)

    def test_many_questions_go_to_the_archive(self):
        with Sandbox(head() + item()) as s:
            qs = []
            for i in range(40):
                qs += ["-q", f"otázka číslo {i}"]
            r = s.cz("ask", "T-001", *qs)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("otázka číslo 39", s.read("CHECKLIST_QUESTIONS.md"))
            self.assertNotIn("otázka číslo 39", s.read())

    def test_result_still_passes_lint(self):
        """Odsun nesmí vyrobit nevalidní soubor — stub je pořád řádná položka."""
        with Sandbox(head() + item()) as s:
            s.cz("done", "T-001", "--proof", self.LONG)
            self.assertEqual(s.cz("check").returncode, 0, s.cz("check").stdout)

    def test_multiline_but_short_value_stays_indented(self):
        """Neodsazený řádek by ukončil blok položky a zbytek by vypadl ven."""
        with Sandbox(head() + item()) as s:
            s.cz("done", "T-001", "--proof", "první\ndruhý\ntřetí")
            self.assertEqual(s.cz("check").returncode, 0)
            self.assertIn("    druhý", s.read())


class TestAddHonoursTheGuard(unittest.TestCase):
    """REGRESE (nález mBlue, 31. 7.): `cz add` si kvůli rezervaci ID drží vlastní
    „zapiš a ověř" smyčku a neprocházel `commit()`, takže jako JEDINÝ mutující příkaz
    uměl nafouknout soubor nad stropem. Je to zrovna ten, který soubor zvětšuje ze své
    podstaty a běží v každém kole (krok 6 round promptu) — ráčna tedy držela proti
    všemu kromě mechanismu, kterým pila reálně roste. Osm `cz add` po sobě prošlo,
    šest z nich nad stropem."""

    def test_add_over_cap_is_refused(self):
        with Sandbox(padded(30, "- max-kb: 10\n")) as s:
            before = s.size()
            r = s.cz("add", "nová položka", "-s", "Fronta")
            self.assertNotEqual(r.returncode, 0, "add nad stropem musí být odmítnut")
            self.assertIn("E-FILE-SIZE", r.stdout + r.stderr)
            self.assertEqual(s.size(), before, "po odmítnutí se soubor nesmí změnit")

    def test_add_under_cap_still_works(self):
        with Sandbox(padded(5, "- max-kb: 60\n")) as s:
            r = s.cz("add", "nová položka", "-s", "Fronta")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("T-900", s.read())

    def test_repeated_adds_cannot_creep_over_the_cap(self):
        """Osm zápisů po sobě, každý +260 B — přesně scénář z nálezu."""
        with Sandbox(padded(9, "- max-kb: 10\n")) as s:
            oks = 0
            for i in range(8):
                if s.cz("add", f"položka {i}", "-s", "Fronta").returncode == 0:
                    oks += 1
            self.assertLessEqual(len(s.read().encode()), 10 * 1024 + 1024,
                                 f"po {oks} přijatých add soubor přerostl strop")

    def test_no_cap_means_add_works_as_before(self):
        with Sandbox(padded(300)) as s:
            self.assertEqual(s.cz("add", "x", "-s", "Fronta").returncode, 0)


class TestRatchetLeavesHeadroom(unittest.TestCase):
    """REGRESE (nález mBlue, 31. 7.): ráčna se dala utáhnout na nulu volna JEDNÍM
    legitimním sledem příkazů — `cz slim` → `cz sync --arm-size` → `cz slim`.
    Referenční nasazení tak dojelo na 38 B volna a `cz add` byl zablokovaný ÚPLNĚ,
    tedy krok 6 kola („přidej nové položky, které z práce vyplynuly") nešel provést.

    Nejhorší je, že selhání je TICHÉ: kolo přestane zakládat nálezy a nikdo si toho
    nemusí několik kol všimnout. Ráčna má růst škrtit, ne zavírat dveře."""

    def _cap(self, s):
        import re
        m = re.search(r"(?m)^- max-kb: (\d+)", s.read())
        return int(m.group(1)) if m else None

    def test_arm_leaves_room_for_ordinary_writes(self):
        with Sandbox(padded(200)) as s:
            s.cz("sync", "--arm-size")
            free = self._cap(s) * 1024 - s.size()
            self.assertGreaterEqual(free, 8 * 1024, "rezerva musí stačit na běžný provoz")

    def test_add_works_right_after_arming(self):
        with Sandbox(padded(200)) as s:
            s.cz("sync", "--arm-size")
            r = s.cz("add", "nález z kola", "-s", "Fronta")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_headroom_scales_with_file_size(self):
        """5 % u velkého souboru je víc než pevných 8 KB."""
        with Sandbox(padded(400)) as s:
            s.cz("sync", "--arm-size")
            self.assertGreaterEqual(self._cap(s) * 1024 - s.size(), 400 * 1024 * 5 // 100)

    def test_the_exact_sequence_that_broke_them(self):
        """slim → arm-size → slim nesmí skončit bez volna."""
        with Sandbox(padded(200)) as s:
            s.cz("slim")
            s.cz("sync", "--arm-size")
            s.cz("slim")
            free = self._cap(s) * 1024 - s.size()
            self.assertGreaterEqual(free, 8 * 1024, f"po sledu zbylo jen {free} B")
            self.assertEqual(s.cz("add", "nález", "-s", "Fronta").returncode, 0)

    def test_ratchet_still_only_goes_down(self):
        with Sandbox(padded(5, "- max-kb: 20\n")) as s:
            self.assertNotEqual(s.cz("sync", "--arm-size", "--max-kb", "500").returncode, 0)

    def test_headroom_is_reported(self):
        with Sandbox(padded(200)) as s:
            self.assertIn("rezerva", s.cz("sync", "--arm-size").stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
