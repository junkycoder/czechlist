#!/usr/bin/env python3
"""Testy pořadí práce u deštníků `[>↑]` — `next_actionable` / `actionable_frontier` /
`next_actionable_deep` (T-322).

Není to Rails test (minitest globuje `test/**/*_test.rb`, `.py` si nevšimne).
Pouští se ručně, vedle `test_umbrella.py`:

    python3 test/czechlist/test_umbrella_next.py

PROČ EXISTUJE: `runner.next_actionable()` i `actionable_frontier()` filtrovaly na `s == " "`,
takže položky `[>↑]` do pořadí práce vůbec nevstupovaly. Pořadí položek v souboru je přitom
zdroj pravdy o prioritách a `LCL_ROUND_PROMPT.md` krok 3 říká, že u prvního `[>↑]` se má
otevřít `czechlist/<ID>*.md` a vzít první `[ ]` v něm. Reálně to stálo jedno kolo: R252 vzala
`T-317`, přestože nad ním byl deštník `T-315` se čtyřmi nehotovými dětmi.

Pracuje výhradně nad dočasnými soubory ve vlastním tempdiru — na `CHECKLIST.md`
ani `czechlist/` nesahá.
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


R = _load("runner", os.path.join(ROOT, "runner.py"))

HEAD = "<!-- lcl:v1 -->\n# T\n\n## Meta\n- lang: cs\n- round: 1\n- next-id: T-900\n\n"


def item(id_, state=" ", deps="—", extra=""):
    return (f"- [{state}] `{id_}` položka {id_}\n"
            f"  - depends-on: {deps}\n"
            f"  - proof:\n{extra}\n")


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


class TestUmbrellaEntersOrdering(unittest.TestCase):
    """Jádro T-322: deštník je součást pořadí, ne díra v něm."""

    # Deštník JE V SOUBORU VÝŠ než hotová položka — přesně situace z R252.
    TEXT = HEAD + item("T-315", R.UMBRELLA_LINKED) + item("T-317")

    def test_umbrella_is_workable_state(self):
        self.assertIn(R.UMBRELLA_LINKED, R.WORKABLE_STATES)
        self.assertIn(" ", R.WORKABLE_STATES)

    def test_next_actionable_returns_umbrella_not_the_item_below_it(self):
        """Bez fixu tady vyleze `T-317` — položka, kterou pořadí v souboru zakazuje."""
        self.assertEqual(R.next_actionable(self.TEXT), "T-315")

    def test_frontier_contains_umbrella(self):
        self.assertEqual(R.actionable_frontier(self.TEXT), ["T-315", "T-317"])

    def test_inline_split_parent_stays_out_of_ordering(self):
        """`[>]` (inline rozpad) do pořadí NEPATŘÍ — jeho děti jsou v témže souboru jako
        `[ ]`, takže by se rodičem zdvojily."""
        text = HEAD + ("- [>] `T-081` rodič\n  - split-into: T-081.1\n  - proof:\n\n"
                       + item("T-081.1"))
        self.assertEqual(R.next_actionable(text), "T-081.1")
        self.assertEqual(R.actionable_frontier(text), ["T-081.1"])

    def test_depends_on_still_applies_to_umbrella(self):
        """Deštník s nesplněnou závislostí se nebere — `depends-on` platí dál."""
        text = HEAD + item("T-100") + item("T-315", R.UMBRELLA_LINKED, deps="T-100")
        self.assertEqual(R.next_actionable(text), "T-100")
        self.assertEqual(R.actionable_frontier(text), ["T-100"])

    def test_frontier_counts_umbrella_as_one_stream(self):
        """Deštník = jeden pracovní proud (děti serializuje „jedno kolo = jedno dítě"),
        takže se do fronty počítá jednou, ne za každé dítě."""
        with Sandbox() as s:
            s.write("czechlist/T-315.md", HEAD + item("T-315.1") + item("T-315.2"))
            p = s.write("CHECKLIST.md", self.TEXT)
            self.assertEqual(R.actionable_frontier(R.read(p)), ["T-315", "T-317"])


class TestDeepResolution(unittest.TestCase):
    """`next_actionable_deep` = položka, na které se PRACUJE (krok 3 doslova)."""

    def test_returns_first_actionable_child_and_its_file(self):
        with Sandbox() as s:
            sub = s.write("czechlist/T-315-slug.md",
                          HEAD + item("T-315.1", "x") + item("T-315.2", deps="T-315.1"))
            p = s.write("CHECKLIST.md", HEAD + item("T-315", R.UMBRELLA_LINKED) + item("T-317"))
            nid, nfile, notes = R.next_actionable_deep(R.read(p), p)
            self.assertEqual(nid, "T-315.2")
            self.assertEqual(os.path.realpath(nfile), os.path.realpath(sub))
            self.assertEqual(notes, [])

    def test_child_deps_are_evaluated_inside_its_own_file(self):
        """`done_ids` kořene o dětech neví — splněné `depends-on` se musí vyhodnotit
        v jejich souboru (mezisouborové depends-on neexistuje a nevymýšlíme ho)."""
        with Sandbox() as s:
            s.write("czechlist/T-315.md", HEAD + item("T-315.1", deps="T-315.0"))
            p = s.write("CHECKLIST.md", HEAD + item("T-315", R.UMBRELLA_LINKED) + item("T-317"))
            nid, _f, notes = R.next_actionable_deep(R.read(p), p)
            # T-315.1 čeká na nehotové T-315.0 → deštník nemá co nabídnout → jde se dál
            self.assertEqual(nid, "T-317")
            self.assertTrue(any("není žádná splnitelná položka" in n for n in notes), notes)

    def test_recurses_when_child_is_itself_an_umbrella(self):
        """§ 3.5 — dítě smí být samo deštníkem; drill-down musí jít až na `[ ]`."""
        with Sandbox() as s:
            s.write("czechlist/T-019.md", HEAD + item("T-019.1", R.UMBRELLA_LINKED))
            leaf = s.write("czechlist/T-019.1-dite.md", HEAD + item("T-019.1.1"))
            p = s.write("CHECKLIST.md", HEAD + item("T-019", R.UMBRELLA_LINKED))
            nid, nfile, _n = R.next_actionable_deep(R.read(p), p)
            self.assertEqual(nid, "T-019.1.1")
            self.assertEqual(os.path.realpath(nfile), os.path.realpath(leaf))

    def test_without_path_umbrella_is_returned_as_itself(self):
        """Čistě textové volání nemá z čeho rozbalovat — nesmí hádat ani spadnout."""
        text = HEAD + item("T-315", R.UMBRELLA_LINKED)
        self.assertEqual(R.next_actionable_deep(text), ("T-315", None, []))

    def test_plain_item_before_umbrella_wins(self):
        """Pořadí v souboru se nemění: `[ ]` nad deštníkem má přednost."""
        with Sandbox() as s:
            s.write("czechlist/T-315.md", HEAD + item("T-315.1"))
            p = s.write("CHECKLIST.md", HEAD + item("T-300") + item("T-315", R.UMBRELLA_LINKED))
            nid, nfile, _n = R.next_actionable_deep(R.read(p), p)
            self.assertEqual(nid, "T-300")
            self.assertEqual(os.path.realpath(nfile), os.path.realpath(p))


class TestDeepNeverCrashes(unittest.TestCase):
    """Zadání T-322: u chybějícího cíle / nejednoznačnosti / cyklu se deštník nanejvýš
    PŘESKOČÍ s hláškou. `next` nesmí spadnout ani zamrznout."""

    def _next(self, sandbox, root_text):
        p = sandbox.write("CHECKLIST.md", root_text)
        return R.next_actionable_deep(R.read(p), p)

    def test_missing_target_is_skipped_with_note(self):
        with Sandbox() as s:
            nid, _f, notes = self._next(s, HEAD + item("T-315", R.UMBRELLA_LINKED) + item("T-317"))
            self.assertEqual(nid, "T-317")
            self.assertTrue(any("W-UMBRELLA-MISSING" in n for n in notes), notes)

    def test_ambiguous_target_is_skipped_with_note(self):
        with Sandbox() as s:
            s.write("czechlist/T-315-prvni.md", HEAD + item("T-315.1"))
            s.write("czechlist/T-315-druhy.md", HEAD + item("T-315.2"))
            nid, _f, notes = self._next(s, HEAD + item("T-315", R.UMBRELLA_LINKED) + item("T-317"))
            self.assertEqual(nid, "T-317")
            self.assertTrue(any("E-UMBRELLA-AMBIGUOUS" in n for n in notes), notes)

    def test_self_cycle_is_skipped_with_note(self):
        with Sandbox() as s:
            s.write("czechlist/T-315.md", HEAD + item("T-315", R.UMBRELLA_LINKED))
            nid, _f, notes = self._next(s, HEAD + item("T-315", R.UMBRELLA_LINKED) + item("T-317"))
            self.assertEqual(nid, "T-317")
            self.assertTrue(any("E-UMBRELLA-CYCLE" in n for n in notes), notes)

    def test_mutual_cycle_terminates(self):
        with Sandbox() as s:
            s.write("czechlist/T-019-a.md", HEAD + item("T-118", R.UMBRELLA_LINKED))
            s.write("czechlist/T-118-b.md", HEAD + item("T-019", R.UMBRELLA_LINKED))
            nid, _f, notes = self._next(s, HEAD + item("T-019", R.UMBRELLA_LINKED) + item("T-317"))
            self.assertEqual(nid, "T-317")
            self.assertTrue(notes)

    def test_empty_subchecklist_is_skipped_with_note(self):
        with Sandbox() as s:
            s.write("czechlist/T-315.md", HEAD + item("T-315.1", "x"))
            nid, _f, notes = self._next(s, HEAD + item("T-315", R.UMBRELLA_LINKED) + item("T-317"))
            self.assertEqual(nid, "T-317")
            self.assertTrue(any("není žádná splnitelná položka" in n for n in notes), notes)

    def test_nothing_actionable_returns_none(self):
        with Sandbox() as s:
            nid, nfile, notes = self._next(s, HEAD + item("T-315", R.UMBRELLA_LINKED))
            self.assertIsNone(nid)
            self.assertIsNone(nfile)
            self.assertTrue(notes)


class TestBatchDescendsIntoSubchecklist(unittest.TestCase):
    """T-381 — `cz next --batch` musí umět totéž co `--packet`: sestoupit do subchecklistu.

    PROČ EXISTUJE: `build_packet` s výslovným seznamem ID hledal bloky VÝHRADNĚ
    v kořenovém `CHECKLIST.md`, takže každé dítě deštníku z dávky vypadlo s hláškou
    „blok se v CHECKLIST.md nenašel — vynechán" a v balíčku prostě nebylo. Reálně to
    stálo kolo: R289 dostalo dávku `T-334.1,T-379`, dítě vypadlo a kolo si subchecklist
    muselo otevřít ručně — čímž padl smysl soběstačného balíčku. Zároveň to byl rozpor
    s `LCL_ROUND_PROMPT.md`, který kolu slibuje „balíček tě do dítěte zavede sám".

    Nejdůležitější věta je `test_mixed_batch_…`: dávka SMÍ sahat do kořene i do
    subchecklistu zároveň (přesně tvar `T-334.2,T-381`), takže balíček nesmí mít
    jeden globální „cílový soubor" — každá položka nese svůj.
    """

    CZ = _load("cz_cli", os.path.join(ROOT, "cz"))

    def _packet(self, s, ids):
        p = os.path.join(s.root, "CHECKLIST.md")
        return self.CZ.build_packet(p, ids=ids)

    def _sandbox(self, *files):
        """Sandbox uklizený přes addCleanup (`with` by `__enter__` zavolal podruhé
        a přepsal tempdir novým — proto tudy, ne kontextovým manažerem).
        Bez argumentů: kořen s deštníkem `T-315` + `T-317`, dítě `T-315.2` v souboru."""
        s = Sandbox().__enter__()
        self.addCleanup(s.__exit__)
        for rel, body in (files or (
                ("czechlist/T-315-ceske-razeni.md",
                 HEAD + item("T-315.1", "x") + item("T-315.2")),
                ("CHECKLIST.md",
                 HEAD + item("T-315", R.UMBRELLA_LINKED) + item("T-317")))):
            s.write(rel, body)
        return s

    def test_child_of_umbrella_is_found_not_skipped(self):
        """Jádro T-381: bez fixu tady `items` prázdné a v notes „blok se nenašel"."""
        p, notes = self._packet(self._sandbox(), ["T-315.2"])
        self.assertIsNotNone(p, f"balíček se vůbec nepostavil: {notes}")
        self.assertEqual([it["id"] for it in p["items"]], ["T-315.2"])
        self.assertFalse([n for n in notes if "nenašel" in n], notes)
        self.assertTrue(p["items"][0]["is_subchecklist"])
        self.assertEqual(p["items"][0]["file"], "czechlist/T-315-ceske-razeni.md")

    def test_mixed_batch_keeps_each_item_in_its_own_file(self):
        """Dávka přes dva soubory (tvar `T-334.2,T-381`) — obě položky, každá se svou
        cestou. Jeden globální cílový soubor by tady musel jednu z nich zahodit."""
        p, notes = self._packet(self._sandbox(), ["T-315.2", "T-317"])
        self.assertEqual([it["id"] for it in p["items"]], ["T-315.2", "T-317"])
        self.assertEqual([it["file"] for it in p["items"]],
                         ["czechlist/T-315-ceske-razeni.md", "CHECKLIST.md"])
        self.assertEqual(p["files"], ["czechlist/T-315-ceske-razeni.md", "CHECKLIST.md"])
        self.assertFalse([n for n in notes if "nenašel" in n], notes)

    def test_render_says_where_each_item_lives(self):
        """Kolo musí z balíčku poznat, do kterého souboru co zapsat — jinak zapíše
        proof dítěte do kořene."""
        out = self.CZ.render_packet(self._packet(self._sandbox(), ["T-315.2", "T-317"])[0])
        self.assertIn("Leží v `czechlist/T-315-ceske-razeni.md`", out)
        self.assertIn("Leží v `CHECKLIST.md`", out)
        self.assertIn("cz -f czechlist/T-315-ceske-razeni.md", out)
        self.assertIn("## Položky k práci", out)   # ne „Položkay"

    def test_child_inherits_parent_section_and_root_round(self):
        """Dítě dědí DoD/invarianty sekce, kde leží RODIČ, a `round` z kořene —
        chování `--packet` se dávkou nesmí ztratit."""
        s = self._sandbox(
            ("czechlist/T-315.md", HEAD + item("T-315.1")),
            ("CHECKLIST.md",
             HEAD + "## Sekce F\n\n> **Definition of Done:** sada je zelená.\n\n"
             + item("T-315", R.UMBRELLA_LINKED)))
        p, _n = self._packet(s, ["T-315.1"])
        self.assertEqual(p["round"], 1)
        joined = "\n".join(n for sec in p["sections"] for n in sec["notes"])
        self.assertIn("sada je zelená", joined)

    def test_unknown_id_is_skipped_with_note_not_crash(self):
        """Překlep v ID nesmí sebrat celou dávku ani spadnout."""
        p, notes = self._packet(self._sandbox(), ["T-317", "T-999"])
        self.assertEqual([it["id"] for it in p["items"]], ["T-317"])
        self.assertTrue(any("T-999" in n and "nenašel" in n for n in notes), notes)

    def test_batch_with_the_parents_name_returns_the_child(self):
        """T-393 — jádro druhé vady: `--batch T-315` vracel RODIČE, ačkoli `--packet`
        na `T-315.2` sestoupil. `T-381` opravilo jen půlku (dítě jmenovitě)."""
        p, notes = self._packet(self._sandbox(), ["T-315"])
        self.assertEqual([it["id"] for it in p["items"]], ["T-315.2"],
                         "dávka dostala deštník místo práce")
        self.assertEqual(p["items"][0]["file"], "czechlist/T-315-ceske-razeni.md")
        self.assertTrue(p["items"][0]["is_subchecklist"])
        self.assertTrue(any("rozbalen na dítě" in n for n in notes), notes)

    def test_batch_matches_packet_on_the_same_umbrella(self):
        """Obě cesty musí ukázat na TOTÉŽ — rozdíl mezi nimi byl celý problém."""
        s = self._sandbox()
        p = os.path.join(s.root, "CHECKLIST.md")
        deep, _f, _n = R.next_actionable_deep(R.read(p), p)
        batch, _n2 = self.CZ.build_packet(p, ids=["T-315"])
        self.assertEqual([it["id"] for it in batch["items"]], [deep])

    def test_blocked_umbrella_is_dropped_from_the_batch_with_a_reason(self):
        """Deštník bez splnitelného dítěte se NEVRACÍ MLČKY — vypadne a řekne proč."""
        s = self._sandbox(
            ("czechlist/T-315-ceske-razeni.md", HEAD + item("T-315.1", "Q")),
            ("CHECKLIST.md", HEAD + item("T-315", R.UMBRELLA_LINKED) + item("T-317")))
        p, notes = self._packet(s, ["T-315", "T-317"])
        self.assertEqual([it["id"] for it in p["items"]], ["T-317"])
        self.assertTrue(any("VYNECHÁN" in n and "T-315" in n for n in notes), notes)

    def test_batch_of_only_blocked_umbrella_builds_nothing_and_does_not_crash(self):
        s = self._sandbox(
            ("czechlist/T-315-ceske-razeni.md", HEAD + item("T-315.1", "Q")),
            ("CHECKLIST.md", HEAD + item("T-315", R.UMBRELLA_LINKED)))
        p, notes = self._packet(s, ["T-315"])
        self.assertIsNone(p)
        self.assertTrue(any("VYNECHÁN" in n for n in notes), notes)

    def test_parent_and_child_named_together_collapse_into_one(self):
        """`--batch T-315,T-315.2` je po rozbalení totéž ID dvakrát."""
        p, _n = self._packet(self._sandbox(), ["T-315", "T-315.2"])
        self.assertEqual([it["id"] for it in p["items"]], ["T-315.2"])

    def test_root_only_batch_touches_no_subchecklist(self):
        """Líné čtení: dokud jsou všechna ID v kořeni, na `czechlist/` se nesahá.
        Hlídá to, že se `--batch` nezpomalí o desítky souborů kvůli fixu T-381."""
        s = self._sandbox()
        calls = []
        real = self.CZ._sub_checklists
        self.CZ._sub_checklists = lambda *a, **k: (calls.append(1), real(*a, **k))[1]
        try:
            p, _n = self._packet(s, ["T-317"])
        finally:
            self.CZ._sub_checklists = real
        self.assertEqual([it["id"] for it in p["items"]], ["T-317"])
        self.assertEqual(calls, [], "root-only dávka číst subchecklisty nemá")


class TestBlockedUmbrellaIsNotInTheFrontier(unittest.TestCase):
    """T-393 — deštník bez jediného splnitelného dítěte se do `cz stats` fronty nepočítá.

    `actionable_frontier` zůstává ČISTĚ TEXTOVÁ (§ 5.5, T-322) a deštník počítá jako jeden
    proud — to je správně a nemění se. Vada je o patro výš: `cz stats` z toho dělá číslo
    „splnitelných hned", které je nafouknuté o deštníky, kde není co dělat, a skladatel
    dávky nemá jak poznat, že si bere kolo naprázdno. R296 to stálo přesně jedno kolo.
    """

    CZ = _load("cz_cli2", os.path.join(ROOT, "cz"))

    def _stats(self, *files):
        s = Sandbox().__enter__()
        self.addCleanup(s.__exit__)
        for rel, body in files:
            s.write(rel, body)
        return self.CZ.gather_stats(os.path.join(s.root, "CHECKLIST.md"))

    def test_frontier_itself_is_unchanged(self):
        """Pojistka: runnerová funkce se NESMÍ změnit — visí na ní T-322."""
        text = HEAD + item("T-315", R.UMBRELLA_LINKED) + item("T-317")
        self.assertEqual(R.actionable_frontier(text), ["T-315", "T-317"])

    def test_umbrella_without_workable_child_is_out_of_the_frontier(self):
        d = self._stats(("czechlist/T-315-ceske-razeni.md", HEAD + item("T-315.1", "Q")),
                        ("CHECKLIST.md", HEAD + item("T-315", R.UMBRELLA_LINKED)
                         + item("T-317")))
        self.assertEqual(d["frontier"], ["T-317"])
        self.assertEqual([b["id"] for b in d["frontier_blocked"]], ["T-315"])

    def test_umbrella_with_a_workable_child_stays_in_the_frontier(self):
        d = self._stats(("czechlist/T-315-ceske-razeni.md", HEAD + item("T-315.1")),
                        ("CHECKLIST.md", HEAD + item("T-315", R.UMBRELLA_LINKED)))
        self.assertEqual(d["frontier"], ["T-315"])
        self.assertEqual(d["frontier_blocked"], [])

    def test_ripe_umbrella_is_named_as_ripe_not_as_blocked(self):
        """Všechny děti [x]/[?] = zralý na uzavření. Splynout s „blokovaný" nesmí —
        je to opačný pokyn pro člověka. (Nález na `T-019` v mBlue.)"""
        d = self._stats(("czechlist/T-315-ceske-razeni.md",
                         HEAD + item("T-315.1", "x") + item("T-315.2", "?")),
                        ("CHECKLIST.md", HEAD + item("T-315", R.UMBRELLA_LINKED)))
        self.assertEqual([b["id"] for b in d["frontier_blocked"]], ["T-315"])
        self.assertIn("ZRALÝ NA UZAVŘENÍ", d["frontier_blocked"][0]["why"])

    def test_stats_and_next_agree_about_there_being_no_work(self):
        """Nejdůležitější věta: `frontier` a `next` už nesmí tvrdit dvě různé věci."""
        d = self._stats(("czechlist/T-315-ceske-razeni.md", HEAD + item("T-315.1", "Q")),
                        ("CHECKLIST.md", HEAD + item("T-315", R.UMBRELLA_LINKED)))
        self.assertEqual(d["frontier"], [])
        self.assertIsNone(d["next"])

    def test_real_project_frontier_has_no_dead_umbrella(self):
        d = self.CZ.gather_stats(os.path.join(ROOT, "CHECKLIST.md"))
        for i in d["frontier"]:
            if i in {u for u, _h in R.umbrella_items(R.read(os.path.join(ROOT, "CHECKLIST.md")))}:
                self.assertIsNotNone(
                    R.umbrella_child_on_deck(i, os.path.join(ROOT, "CHECKLIST.md"))[0],
                    f"{i} je ve frontě, ale nemá splnitelné dítě")


class TestStatsStaysConsistent(unittest.TestCase):
    """`cz stats` a `cz next` musí stát na TÉŽE funkci, jinak hlásí dvě různé věci
    (výslovný požadavek zadání T-322). Kontrola je textová, ať test nemusí bootovat
    celé `gather_stats` (git, sidecar log) v tempdiru."""

    def test_cz_uses_deep_resolution_in_next_and_stats(self):
        src = open(os.path.join(ROOT, "cz"), encoding="utf-8").read()
        self.assertIn("R.next_actionable_deep", src,
                      "cz už nepoužívá next_actionable_deep — deštník se zase přeskočí")
        self.assertEqual(src.count("R.next_actionable_deep"), 2,
                         "next_actionable_deep má být na DVOU místech: cmd_next a gather_stats "
                         "(jinak stats a next hlásí jiné číslo)")
        self.assertNotIn("R.next_actionable(text)", src,
                         "cz volá plochý next_actionable — u deštníku vrátí jeho id místo dítěte")


class TestDependsOnIsAFieldNotProse(unittest.TestCase):
    """`depends-on` je POLE na vlastním řádku, ne slovo v próze (T-390).

    Stará podoba `re.search(r"depends-on:…")` brala PRVNÍ výskyt kdekoli v bloku, takže
    položka, která o závislostech jen MLUVÍ, si vyrobila cizí `depends-on` — a tím se
    tiše vyřadila z fronty. Doloženo na `T-390` samotné: `depends-on: —`, ale ze své
    `why:` dostala ['T-282.7', 'T-282.7', 'T-282'].
    """

    PROSE = (HEAD
             + "- [ ] `T-800` položka o závislostech\n"
               "  - why: `T-291` má `depends-on: T-777`, jenže `T-777` žije jinde\n"
               "  - depends-on: —\n"
               "  - proof:\n\n"
             + item("T-801", deps="T-800"))

    def test_prose_mention_is_not_a_dependency(self):
        deps = {i: d for (_s, i, d) in R.parse_items(self.PROSE)}
        self.assertEqual(deps["T-800"], [],
                         "depends-on se čte z prózy — položka si vyrobila cizí závislost")

    def test_item_talking_about_deps_stays_in_the_frontier(self):
        """Tohle je ta tichá část: bez fixu `T-800` z fronty zmizí a `cz next` ji nikdy
        nenabídne. Navenek to vypadá jako „na to ještě nedošlo"."""
        self.assertIn("T-800", R.actionable_frontier(self.PROSE))
        self.assertEqual(R.next_actionable(self.PROSE), "T-800")

    def test_real_field_still_parses(self):
        deps = {i: d for (_s, i, d) in R.parse_items(self.PROSE)}
        self.assertEqual(deps["T-801"], ["T-800"])


class TestUnresolvableDependencyIsReported(unittest.TestCase):
    """W-DEP-UNRESOLVED (T-390) — nesplnitelná závislost už není tichá.

    `depends-on` na ID, které není ani v živém souboru, ani v regálu, položku navždy
    drží mimo frontu. Mezisouborové `depends-on` se nezavádí (viz
    `test_child_deps_are_evaluated_inside_its_own_file`), takže jediná obrana je hlásit to.
    """

    ARCH = "<!-- lcl:archive:v1 -->\n# regál\n\n"

    def test_warns_and_names_the_consequence(self):
        with Sandbox() as s:
            p = s.write("CHECKLIST.md", HEAD + item("T-291", deps="T-282.7"))
            warns = R.lint_warnings(R.read(p), p)
            hit = [w for w in warns if w.startswith("W-DEP-UNRESOLVED")]
            self.assertEqual(len(hit), 1, warns)
            self.assertIn("T-291", hit[0])
            self.assertIn("T-282.7", hit[0])
            self.assertIn("NIKDY neobjeví ve frontě", hit[0])

    def test_points_at_the_subchecklist_when_one_exists(self):
        """Nápověda smí stát jen na jménu souboru — dovnitř se NESESTUPUJE (SPEC § 5.5)."""
        with Sandbox() as s:
            s.write("czechlist/T-282-vyber-entit.md", HEAD + item("T-282.7", "x"))
            p = s.write("CHECKLIST.md", HEAD + item("T-291", deps="T-282.7"))
            hit = [w for w in R.lint_warnings(R.read(p), p) if w.startswith("W-DEP-UNRESOLVED")]
            self.assertEqual(len(hit), 1)
            self.assertIn("czechlist/T-282-*.md", hit[0])
            # a pořád platí, že se tím závislost NEROZŘEŠÍ
            self.assertNotIn("T-291", R.actionable_frontier(R.read(p), p))

    def test_dependency_in_the_archive_is_silent(self):
        """Archivované ID je splněná závislost (R-10) — varovat by byl falešný poplach."""
        with Sandbox() as s:
            s.write("CHECKLIST_ARCHIVE.md", self.ARCH + item("T-001", "x"))
            p = s.write("CHECKLIST.md", HEAD + item("T-002", deps="T-001"))
            self.assertEqual(
                [w for w in R.lint_warnings(R.read(p), p) if w.startswith("W-DEP-UNRESOLVED")], [])
            self.assertIn("T-002", R.actionable_frontier(R.read(p), p))

    def test_child_depending_on_a_root_item_is_silent(self):
        """`T-344.4` → `T-334` je legální: dítě smí čekat na kořenovou položku.
        Varovat by tady znamenalo, že varování nikdo nečte."""
        with Sandbox() as s:
            s.write("CHECKLIST.md", HEAD + item("T-334") + item("T-344", R.UMBRELLA_LINKED))
            sub = s.write("czechlist/T-344-zkratky.md",
                          "<!-- lcl:v1 -->\n# T-344\n\n## Meta\n- parent: T-344\n"
                          "- next-id: T-344.9\n- lock: none\n\n" + item("T-344.4", deps="T-334"))
            self.assertEqual(
                [w for w in R.lint_warnings(R.read(sub), sub) if w.startswith("W-DEP-UNRESOLVED")],
                [])

    def test_stays_a_warning_never_an_error(self):
        """Nesmí shodit `cz check` ani zápis — jinak by se první nález obcházel."""
        with Sandbox() as s:
            p = s.write("CHECKLIST.md", HEAD + item("T-291", deps="T-282.7"))
            self.assertEqual(R.lint(R.read(p), p), [])


class TestRealProject(unittest.TestCase):
    """Nad skutečným repem — jen čte."""

    def test_no_unresolvable_dependency_left(self):
        """Přejímka T-390: v mBlue nesmí zůstat ani jedna nesplnitelná závislost."""
        p = os.path.join(ROOT, "CHECKLIST.md")
        hit = [w for w in R.lint_warnings(R.read(p), p) if w.startswith("W-DEP-UNRESOLVED")]
        self.assertEqual(hit, [], "nesplnitelná závislost — položka je mimo frontu")

    def test_t291_is_in_the_frontier(self):
        """Konkrétní důkaz z T-390: `T-291` čekala na `T-282.7` ze subchecklistu."""
        p = os.path.join(ROOT, "CHECKLIST.md")
        text = R.read(p)
        if "`T-291`" not in text:
            self.skipTest("T-291 už v živém souboru není (archivována)")
        self.assertIn("T-291", R.actionable_frontier(text, p))

    def test_next_respects_umbrella_order(self):
        p = os.path.join(ROOT, "CHECKLIST.md")
        text = R.read(p)
        shallow = R.next_actionable(text)
        nid, nfile, _notes = R.next_actionable_deep(text, p)
        state = {i: s for (s, i, _d) in R.parse_items(text)}
        if state.get(shallow) == R.UMBRELLA_LINKED:
            # Deštník je na řadě → next MUSÍ ukázat na dítě v jeho souboru, ne na položku za ním.
            self.assertNotEqual(nid, shallow, "deštník se nerozbalil na dítě")
            self.assertTrue(nid.startswith(shallow + "."), f"{nid} není dítě {shallow}")
            self.assertNotEqual(os.path.realpath(nfile), os.path.realpath(p))
        else:
            self.assertEqual(nid, shallow)


if __name__ == "__main__":
    unittest.main(verbosity=2)
