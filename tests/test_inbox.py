#!/usr/bin/env python3
"""R-6 — `cz inbox`: vlastník píše i za běhu kola.

    python3 tests/test_inbox.py

PROČ EXISTUJE: vlastník zadává PO PÁR SLOVECH — v referenčním nasazení doložitelně
166 přeškrtnutými zněními a 18× `PŘEBITO`. Zakazovat drip nemá smysl, je to způsob
práce, ne chyba; má se zlevnit. Druhá půlka téhož problému je zámek: globální `next-id`
byl sdílený zdroj mezi vlastníkem a kolem, které běží desítky minut — doslova „držel
jsem frontu šesti zápisů, než doběhlo kolo".

Nejdůležitější třída je `TestNeverTouchesTheChecklist`: `cz inbox` nesmí na
`CHECKLIST.md` sáhnout ani ho číst kvůli zámku. Tím vlastník na sdílený zdroj nikdy
nesáhne a není se o co přetahovat.

Pracuje výhradně nad dočasnými soubory ve vlastním tempdiru.
"""
import hashlib
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CZ = os.path.join(ROOT, "cz")

LOCKED = ("<!-- lcl:v1 -->\n# T\n\n## Meta\n- lang: cs\n- round: 5\n- next-id: T-042\n"
          "- lock: R5@stavitel since: 2099-01-01T00:00Z\n\n## Fronta\n\n"
          "- [ ] `T-041` běžící\n  - depends-on: —\n  - proof:\n")
FREE = LOCKED.replace("- lock: R5@stavitel since: 2099-01-01T00:00Z", "- lock: none")


class Sandbox:
    def __init__(self, text=LOCKED):
        self.text = text

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.path = os.path.join(self.root, "CHECKLIST.md")
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(self.text)
        return self

    def __exit__(self, *a):
        self.tmp.cleanup()

    def read(self, name="CHECKLIST.md"):
        p = os.path.join(self.root, name)
        if not os.path.exists(p):
            return ""
        with open(p, encoding="utf-8") as f:
            return f.read()

    def digest(self):
        return hashlib.sha256(self.read().encode()).hexdigest()

    def cz(self, *args, author="dan"):
        env = dict(os.environ, CZ_AUTHOR=author)
        return subprocess.run([sys.executable, CZ, "-f", self.path, *args],
                              capture_output=True, text=True, cwd=self.root, env=env)


class TestNeverTouchesTheChecklist(unittest.TestCase):
    """Přejímka: `cz inbox "…"` uspěje, když je `lock:` obsazený běžícím kolem;
    20 zápisů za běhu kola nechá `CHECKLIST.md` beze změny."""

    def test_write_succeeds_while_a_round_holds_the_lock(self):
        with Sandbox() as s:
            r = s.cz("inbox", "klient chce jinou fakturaci")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("klient chce jinou fakturaci", s.read("INBOX.md"))

    def test_add_still_refuses_while_locked(self):
        """Kontrola, že zámek v sandboxu opravdu drží — jinak by test výš nic neznamenal."""
        with Sandbox() as s:
            self.assertNotEqual(s.cz("add", "něco", "-s", "Fronta").returncode, 0)

    def test_twenty_writes_leave_the_checklist_untouched(self):
        with Sandbox() as s:
            before = s.digest()
            for i in range(20):
                r = s.cz("inbox", f"zápis {i}")
                self.assertEqual(r.returncode, 0, f"zápis {i}: {r.stdout}{r.stderr}")
            self.assertEqual(s.digest(), before, "CHECKLIST.md se nesmí změnit ani o bajt")
            self.assertEqual(s.read("INBOX.md").count("\n- [ ] "), 20)

    def test_next_id_is_untouched(self):
        with Sandbox() as s:
            s.cz("inbox", "něco")
            self.assertIn("- next-id: T-042", s.read())

    def test_works_even_without_a_checklist(self):
        """Inbox musí jít napsat i tehdy, když checklist zrovna není k dispozici."""
        with Sandbox() as s:
            os.remove(s.path)
            r = s.cz("inbox", "zápis bez checklistu")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("zápis bez checklistu", s.read("INBOX.md"))


class TestRecordsAuthorAndTime(unittest.TestCase):
    def test_author_from_env(self):
        with Sandbox() as s:
            s.cz("inbox", "něco", author="premek")
            self.assertIn("premek", s.read("INBOX.md"))

    def test_author_from_flag_wins(self):
        with Sandbox() as s:
            s.cz("--as", "klient", "inbox", "něco", author="dan")
            self.assertIn("klient", s.read("INBOX.md"))

    def test_unknown_author_is_not_fatal(self):
        """Zápis se nesmí zastavit na tom, že si vlastník nenastavil jméno."""
        with Sandbox() as s:
            env = {k: v for k, v in os.environ.items() if k != "CZ_AUTHOR"}
            r = subprocess.run([sys.executable, CZ, "-f", s.path, "inbox", "něco"],
                               capture_output=True, text=True, cwd=s.root, env=env)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_timestamp_is_recorded(self):
        with Sandbox() as s:
            s.cz("inbox", "něco")
            self.assertRegex(s.read("INBOX.md"), r"\d{4}-\d\d-\d\dT\d\d:\d\dZ")


class TestList(unittest.TestCase):
    def test_list_shows_unprocessed(self):
        with Sandbox() as s:
            s.cz("inbox", "první")
            s.cz("inbox", "druhá")
            out = s.cz("inbox", "--list").stdout
            self.assertIn("první", out)
            self.assertIn("druhá", out)
            self.assertIn("2 nevyřízených", out)

    def test_empty_inbox_says_so(self):
        with Sandbox() as s:
            self.assertIn("prázdný", s.cz("inbox", "--list").stdout)

    def test_bare_inbox_lists(self):
        with Sandbox() as s:
            s.cz("inbox", "první")
            self.assertIn("první", s.cz("inbox").stdout)


class TestDrain(unittest.TestCase):
    """Přejímka: po `cz inbox drain` sedí `next-id` a žádné ID není přiděleno dvakrát."""

    def _filled(self, n=5):
        s = Sandbox(FREE).__enter__()
        for i in range(n):
            s.cz("inbox", f"zápis {i}")
        return s

    def test_drain_without_take_converts_nothing(self):
        s = self._filled()
        try:
            before = s.digest()
            r = s.cz("inbox", "drain")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("NIC NEPŘEVEDENO", r.stdout)
            self.assertEqual(s.digest(), before)
        finally:
            s.__exit__()

    def test_drain_converts_selected_only(self):
        s = self._filled()
        try:
            r = s.cz("inbox", "drain", "--take", "1,3", "-s", "Fronta")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            live = s.read()
            self.assertIn("zápis 0", live)
            self.assertIn("zápis 2", live)
            self.assertNotIn("zápis 1", live, "nevybraný záznam zůstává v inboxu")
        finally:
            s.__exit__()

    def test_ids_are_unique_and_next_id_matches(self):
        s = self._filled()
        try:
            s.cz("inbox", "drain", "--take", "all", "-s", "Fronta")
            live = s.read()
            import re
            ids = re.findall(r"`(T-\d+)`", live)
            self.assertEqual(len(ids), len(set(ids)), f"duplicitní ID: {ids}")
            highest = max(int(i.split("-")[1]) for i in ids)
            self.assertIn(f"- next-id: T-{highest + 1:03d}", live)
        finally:
            s.__exit__()

    def test_processed_entries_are_marked_not_deleted(self):
        """Inbox je stopa po zadání, ne fronta ke spotřebování."""
        s = self._filled()
        try:
            s.cz("inbox", "drain", "--take", "1", "-s", "Fronta")
            inbox = s.read("INBOX.md")
            self.assertEqual(inbox.count("\n- ["), 5, "nic se nesmí smazat")
            self.assertEqual(inbox.count("\n- [x] "), 1)
            self.assertIn("→ T-042", inbox)
        finally:
            s.__exit__()

    def test_draining_twice_does_not_duplicate(self):
        s = self._filled()
        try:
            s.cz("inbox", "drain", "--take", "1", "-s", "Fronta")
            s.cz("inbox", "drain", "--take", "all", "-s", "Fronta")
            self.assertEqual(s.read().count("zápis 0"), 1,
                             "vyřízený záznam se nesmí převést podruhé")
        finally:
            s.__exit__()

    def test_drain_refuses_while_a_round_is_running(self):
        with Sandbox(LOCKED) as s:
            s.cz("inbox", "něco")
            r = s.cz("inbox", "drain", "--take", "1", "-s", "Fronta")
            self.assertNotEqual(r.returncode, 0, "drain sahá na CHECKLIST.md, tedy čeká")
            self.assertNotIn("`T-042`", s.read())

    def test_drain_needs_a_section(self):
        s = self._filled()
        try:
            self.assertNotEqual(s.cz("inbox", "drain", "--take", "1").returncode, 0)
        finally:
            s.__exit__()

    def test_result_passes_check(self):
        s = self._filled()
        try:
            s.cz("inbox", "drain", "--take", "all", "-s", "Fronta")
            self.assertEqual(s.cz("check").returncode, 0, s.cz("check").stdout)
        finally:
            s.__exit__()

    def test_nothing_to_drain_is_not_an_error(self):
        with Sandbox(FREE) as s:
            r = s.cz("inbox", "drain")
            self.assertEqual(r.returncode, 0)
            self.assertIn("nic nevyřízeného", r.stdout)


class TestArgumentShape(unittest.TestCase):
    """Pravidlo: první poziční argument je TEXT. Jediná výjimka je doslovné `drain`."""

    def test_word_resembling_a_subcommand_is_written_as_text(self):
        with Sandbox() as s:
            r = s.cz("inbox", "drainage u klienta")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("drainage u klienta", s.read("INBOX.md"))

    def test_drain_with_text_is_ambiguous_and_refused(self):
        """Tiše zahodit text, který vlastník napsal, je horší než ho odmítnout."""
        with Sandbox() as s:
            r = s.cz("inbox", "drain", "opravdu text, ne podpříkaz")
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("opravdu text", r.stderr, "hláška má text vrátit, ne ho zahodit")
            self.assertEqual(s.read("INBOX.md"), "")

    def test_two_texts_are_refused(self):
        with Sandbox() as s:
            r = s.cz("inbox", "první", "druhá")
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(s.read("INBOX.md"), "")


class TestGlobalFlagsWorkAfterTheSubcommand(unittest.TestCase):
    """`cz inbox "text" --as "Dan"` je první věc, kterou vlastník napíše — a argparse
    na ni odpovídal „unrecognized arguments" bez rady, kam ten přepínač patří.
    Nutit lidi pamatovat si pořadí přepínačů je přesně ta režie, kterou má inbox
    odstraňovat, takže se to opravilo místo zdokumentování."""

    def test_as_after_the_subcommand(self):
        with Sandbox() as s:
            r = s.cz("inbox", "klient volal", "--as", "Dan", author="jiny")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("· Dan ·", s.read("INBOX.md"))

    def test_as_before_the_subcommand_still_works(self):
        with Sandbox() as s:
            r = s.cz("--as", "Premek", "inbox", "něco", author="jiny")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("· Premek ·", s.read("INBOX.md"))

    def test_global_value_is_not_clobbered_when_subcommand_omits_it(self):
        """Klasická past argparse: podpříkaz s nezadaným --as by bez SUPPRESS
        přepsal globálně zadanou hodnotu na None."""
        with Sandbox() as s:
            s.cz("--as", "Globalni", "inbox", "něco", author="jiny")
            self.assertIn("· Globalni ·", s.read("INBOX.md"))

    def test_file_flag_after_the_subcommand(self):
        with Sandbox() as s:
            r = subprocess.run([sys.executable, CZ, "inbox", "něco", "-f", s.path],
                               capture_output=True, text=True, cwd=s.root,
                               env=dict(os.environ, CZ_AUTHOR="dan"))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_aliased_subcommands_did_not_break(self):
        """`sync` a `init` jsou TÝŽ parser — naivní průchod by spadl na
        „conflicting option string" a shodil by celé cz."""
        with Sandbox() as s:
            self.assertEqual(s.cz("check").returncode, 0)
            self.assertEqual(s.cz("stats").returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
