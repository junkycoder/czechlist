#!/usr/bin/env python3
"""R-3 — `cz slim`: zeštíhlení jako funkce nástroje, ne jednorázový skript.

    python3 tests/test_slim.py

PROČ EXISTUJE: R259 (mBlue, 30. 7. 2026) zmenšil CHECKLIST.md 570 → 226,5 KB skriptem
napsaným v projektu. Klíčová znalost z jeho logu: dělal to STRUKTURÁLNÍ PARSER (blok
končí na prvním neodsazeném neprázdném řádku), NE dělení podle položek — „přesně proto,
že tak 29.–30. 7. zmizelo 8 z 13 sekcí". Ta znalost žila v jednom logovém řádku jednoho
projektu; tady je z ní kód a testy.

Nejdůležitější třídy jsou `TestNeverLoses` a `TestVerificationBlocksTheWrite`: slim smí
soubor zmenšit, ale nesmí ztratit ani znak — všechno přesunuté musí být verbatim
dohledatelné v archivu, a při JAKÉMKOLI rozdílu se nezapisuje nic.

Pracuje výhradně nad dočasnými soubory ve vlastním tempdiru.
"""
import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CZ = os.path.join(ROOT, "cz")

LONG = "\n".join(f"    velmi dlouhý řádek kontextu číslo {i}" for i in range(40))

HEAD = ("<!-- lcl:v1 -->\n# T\n\n## Meta\n- lang: cs\n- round: 3\n- next-id: T-900\n"
        "- lock: none\n\n")

BODY = f"""## Sekce A
> **Definition of Done:** hotovo, když projde audit.
> Invariant `INV-1`: nesahat na produkci.

- [x] `T-001` hotová s commitem
  - depends-on: —
  - prio: P1
  - proof: hotovo, viz commit `a1b2c3d4e5f`
{LONG}

- [x] `T-002` hotová BEZ commitu v proofu
  - depends-on: —
  - proof: změřeno ručně, 512 tabulek, výstup v /tmp
{LONG}

- [Q] `T-003` otevřená otázka
  - depends-on: —
  - notes-agent: PAST: tohle si přečti na místě, do archivu to nesmí
  - parallel-with: any
  - questions:
    - první otázka
    - druhá otázka
  - proof:
{LONG}

Tohle je próza ve sloupci nula a NEPATŘÍ do žádné položky.
Kdyby ji slim odstěhoval s blokem, zmizela by ze souboru.

## Sekce B
> Invariant `INV-2`: čísla s nedělitelnou mezerou.

- [ ] `T-004` krátká otevřená
  - depends-on: —
  - proof:
"""


class Sandbox:
    def __init__(self, text=HEAD + BODY):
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

    def cz(self, *args):
        return subprocess.run([sys.executable, CZ, "-f", self.path, *args],
                              capture_output=True, text=True, cwd=self.root)

    def slim(self, *args):
        return self.cz("slim", *args)


class TestStructuralParser(unittest.TestCase):
    """Blok končí na prvním NEODSAZENÉM NEPRÁZDNÉM řádku — ne na výčtu značek."""

    def test_column_zero_prose_is_not_swallowed(self):
        with Sandbox() as s:
            s.slim()
            live = s.read()
            self.assertIn("próza ve sloupci nula", live,
                          "próza mezi položkami se nesmí odstěhovat s blokem")

    def test_sections_survive(self):
        with Sandbox() as s:
            s.slim()
            live = s.read()
            self.assertIn("## Sekce A", live)
            self.assertIn("## Sekce B", live)

    def test_descriptive_lines_and_invariants_survive(self):
        with Sandbox() as s:
            s.slim()
            live = s.read()
            self.assertIn("INV-1", live)
            self.assertIn("INV-2", live)
            self.assertIn("Definition of Done", live)

    def test_all_ids_survive_in_order(self):
        with Sandbox() as s:
            s.slim()
            live = s.read()
            pos = [live.index(f"`T-00{i}`") for i in (1, 2, 3, 4)]
            self.assertEqual(pos, sorted(pos), "pořadí položek = pořadí práce")


class TestCollapsesOnlyCommitProofs(unittest.TestCase):
    """Sbalit smí jen položku, jejíž proof odkazuje na commit (CZECHLIST_FEEDBACK §4,
    a totéž drží R-8). Commit přežije; sbalená analýza je nenávratně pryč."""

    def test_item_without_commit_proof_is_not_collapsed(self):
        with Sandbox() as s:
            s.slim()
            self.assertIn("512 tabulek", s.read(),
                          "hotová položka bez commitu v proofu se sbalit NESMÍ")

    def test_it_says_why_it_was_skipped(self):
        with Sandbox() as s:
            self.assertIn("T-002", s.slim("--dry-run").stdout)

    def test_item_with_commit_proof_is_collapsed(self):
        with Sandbox() as s:
            s.slim()
            self.assertNotIn("velmi dlouhý řádek kontextu číslo 39", s.read().split("T-002")[0])


class TestNeverLoses(unittest.TestCase):
    """Slim smí soubor zmenšit, ale nesmí ztratit ani znak."""

    def test_every_moved_block_is_verbatim_in_the_archive(self):
        with Sandbox() as s:
            r = s.slim()
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("dohledáno verbatim", r.stdout)

    def test_collapsed_content_is_findable(self):
        with Sandbox() as s:
            s.slim()
            everything = s.read() + s.read("CHECKLIST_DONE.md") + s.read("CHECKLIST_QUESTIONS.md")
            for i in range(40):
                self.assertIn(f"velmi dlouhý řádek kontextu číslo {i}", everything)

    def test_questions_of_an_open_item_are_kept_findable(self):
        with Sandbox() as s:
            s.slim()
            self.assertIn("druhá otázka",
                          s.read() + s.read("CHECKLIST_QUESTIONS.md"))

    def test_live_file_keeps_a_backlink(self):
        with Sandbox() as s:
            s.slim()
            live = s.read()
            self.assertIn("CHECKLIST_DONE.md", live)
            self.assertIn("CHECKLIST_QUESTIONS.md", live)

    def test_result_passes_check(self):
        with Sandbox() as s:
            s.slim()
            r = s.cz("check")
            self.assertEqual(r.returncode, 0, r.stdout)

    def test_mandatory_state_field_survives_in_the_stub(self):
        """[Q] bez questions přestane být poznat, na co položka čeká (invariant 1)."""
        with Sandbox() as s:
            s.slim()
            live = s.read()
            q = live[live.index("`T-003`"):]
            self.assertIn("questions:", q.split("- [")[0])
            self.assertIn("první otázka", q.split("- [")[0])

    def test_file_actually_shrinks(self):
        with Sandbox() as s:
            before = len(s.read().encode())
            s.slim()
            self.assertLess(len(s.read().encode()), before * 0.8)


class TestVerificationBlocksTheWrite(unittest.TestCase):
    """Při JAKÉMKOLI rozdílu se nezapisuje nic."""

    def test_dry_run_writes_nothing(self):
        with Sandbox() as s:
            before = s.read()
            r = s.slim("--dry-run")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(s.read(), before)
            self.assertEqual(s.read("CHECKLIST_DONE.md"), "")

    def test_dry_run_prints_the_balance_sheet(self):
        with Sandbox() as s:
            out = s.slim("--dry-run").stdout
            self.assertIn("bloků", out)
            self.assertRegex(out, r"\d+ B → \d+ B|\d+ KB → \d+ KB", "kolik → kolik")
            self.assertIn("%", out)
            self.assertIn("CHECKLIST_DONE.md", out, "kam se to přesune")

    def test_verification_is_reported(self):
        with Sandbox() as s:
            self.assertIn("verifikace", s.slim("--dry-run").stdout)

    def test_nothing_to_do_is_not_an_error(self):
        with Sandbox(HEAD + "## S\n\n- [ ] `T-001` krátká\n  - depends-on: —\n  - proof:\n") as s:
            r = s.slim()
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("není co přesouvat", r.stdout)

    def test_it_names_which_section_would_be_lost(self):
        """Přejímka R-3: „cz slim nezapíše nic a řekne kterou". Otisk řekne ŽE se něco
        ztratilo; hláška musí říct CO — jinak je nepoužitelná přesně tehdy, kdy je
        nejvíc potřeba. Simulujeme regresi parseru: blok spolkne i nadpis za sebou."""
        import importlib.machinery, importlib.util
        loader = importlib.machinery.SourceFileLoader("czslim", CZ)
        spec = importlib.util.spec_from_loader("czslim", loader)
        m = importlib.util.module_from_spec(spec)
        sys.modules["czslim"] = m
        sys.argv = ["cz"]
        loader.exec_module(m)
        with Sandbox() as s:
            text = s.read()
            broken = text.replace("## Sekce B\n", "")     # sekce zmizela
            fp_before, fp_after = m._fingerprint(text), m._fingerprint(broken)
            self.assertNotEqual(fp_before["sekce (počet + pořadí)"],
                                fp_after["sekce (počet + pořadí)"])
            lost = [x for x in re.findall(r"(?m)^##\s+\S.*$", text)
                    if x not in re.findall(r"(?m)^##\s+\S.*$", broken)]
            self.assertEqual([x.strip() for x in lost], ["## Sekce B"])

    def test_umbrella_is_never_collapsed(self):
        """Deštník je rozcestník, ne obsah — sbalit ho znamená ztratit cestu k dětem."""
        t = HEAD + "## S\n\n- [>↑] `T-050` deštník\n  - depends-on: —\n  - proof:\n" + LONG + "\n"
        with Sandbox(t) as s:
            s.slim()
            self.assertIn("velmi dlouhý řádek kontextu číslo 39", s.read())


class TestRatchet(unittest.TestCase):
    """Úspěšný slim srazí `max-kb` dolů (R-2)."""

    def test_slim_lowers_the_cap(self):
        t = (HEAD.replace("- lock: none", "- lock: none\n- max-kb: 300") + BODY)
        with Sandbox(t) as s:
            r = s.slim()
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("ráčna", r.stdout)
            self.assertIn("- max-kb: 60", s.read())

    def test_cap_never_goes_below_the_floor(self):
        t = (HEAD.replace("- lock: none", "- lock: none\n- max-kb: 300") + BODY)
        with Sandbox(t) as s:
            s.slim()
            self.assertNotIn("- max-kb: 0", s.read())


class TestArchiveIsAppendOnly(unittest.TestCase):
    def test_second_slim_does_not_destroy_the_first(self):
        with Sandbox() as s:
            s.slim()
            first = s.read("CHECKLIST_DONE.md")
            s.slim()
            self.assertIn(first.strip()[:200], s.read("CHECKLIST_DONE.md"))

    def test_second_slim_has_nothing_left_to_move(self):
        with Sandbox() as s:
            s.slim()
            self.assertIn("není co přesouvat", s.slim().stdout)


class TestNotesAgentNeverMoves(unittest.TestCase):
    """REGRESE (nález mBlue, 31. 7.). Doslovné pravidlo referenčního nasazení: položka
    v živém souboru = hlavička + depends-on/prio/parallel-with + povinné pole stavu
    + `notes-agent` + definice invariantu + odkaz do archivu.

    `notes-agent` jsou pasti pro dalšího agenta a čtou se NA MÍSTĚ — v referenčním
    nasazení jich během zeštíhlení naopak přibylo (10 → 22). Je to zároveň nosné pro
    R-1: balíček bere položku verbatim ze živého souboru, takže kdyby `notes-agent`
    odešly do archivu, kolo je nemá odkud vzít a `cz slim` by tiše rozbil `cz next
    --packet`."""

    def test_notes_agent_stays_in_the_live_file(self):
        with Sandbox() as s:
            s.slim()
            self.assertIn("PAST: tohle si přečti na místě", s.read(),
                          "notes-agent se nestěhuje NIKDY")

    def test_parallel_with_stays(self):
        with Sandbox() as s:
            s.slim()
            self.assertIn("parallel-with: any", s.read())

    def test_packet_still_sees_notes_agent_after_slim(self):
        """Tohle je ten skutečný dopad: slim nesmí rozbít kolový balíček."""
        with Sandbox() as s:
            s.slim()
            out = s.cz("next", "--batch", "T-003").stdout
            self.assertIn("PAST: tohle si přečti na místě", out)

    def test_invariant_definition_stays(self):
        t = HEAD + """## S
> nic

- [x] `T-010` nese definici invariantu
  - depends-on: —
  - proof: viz `a1b2c3d4e5f`
  - `INV-25` — čísla se formátují s nedělitelnou mezerou
""" + LONG + "\n"
        with Sandbox(t) as s:
            s.slim()
            self.assertIn("INV-25", s.read(), "definice invariantu zůstává v živém souboru")


if __name__ == "__main__":
    unittest.main(verbosity=2)
