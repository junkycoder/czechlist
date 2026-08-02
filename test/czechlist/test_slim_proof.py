#!/usr/bin/env python3
"""Obě strany velikostní ráčny: ODTOK (`cz slim` / `_proof_in_git`, `T-373`)
a PŘÍTOK (`cz done` / `_field_or_archive`, `T-374`).

Drží se to spolu schválně. `T-373` uklidilo následek — objem, který už v živém
souboru ležel — a `T-374` zavřelo příčinu, kterou tam ten objem tekl. Kdo bude
sahat na jedno, má vidět věty o druhém: samotný odtok ráčnu neudrží, když přítok
teče dál, a samotný přítok nepomůže tomu, co se do souboru dostalo dřív.

Není to Rails test (minitest globuje `test/**/*_test.rb`, `.py` si nevšimne).
Pouští se ručně:

    python3 test/czechlist/test_slim_proof.py

Co se tu tvrdí a proč to vzniklo: `cz slim` do `T-373` skipoval blok, jehož
`proof:` neobsahoval backtickovaný sha, s odůvodněním „sbalením by se důkaz
ztratil". To odůvodnění patří `<details>` (tam se text nahradí shrnutím a nikdo
neověří, že originál zůstal), ne slimmingu — ten blok **přesune verbatim** do
git-trackovaného archivu a před zápisem živého souboru si ověří, že tam je bajt
po bajtu. Zbylé reálné riziko je R-8 / `CZECHLIST_FEEDBACK` §3: proof, jehož
ARTEFAKT leží mimo git, tiše zestárne. Testuje se tedy R-8 celé — „SHA / název
testu / verzovaná cesta" — a ne jen jeho první třetina.

Pracuje výhradně nad dočasnými soubory ve vlastním tempdiru (i s vlastním
`git init`) — na `CHECKLIST.md` ani `czechlist/` nesahá.
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import types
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

HEAD = ("<!-- lcl:v1 -->\n# T\n\n## Meta\n- lang: cs\n- round: 1\n- next-id: T-900\n\n"
        "## Sekce A\n\n")

# Výplň, aby blok přelezl `SLIM_MIN_BYTES` i `SLIM_MIN_GAIN` — jinak by ho slim
# přeskočil pro nulový zisk a měřili bychom něco jiného, než si myslíme.
FILL = "Rozbor, který drží objem. " * 30


def _block(state, id_, fields):
    body = "".join(f"  - {k}: {v}\n" for k, v in fields)
    return f"- [{state}] `{id_}` Nazev polozky\n{body}"


class SlimProofTest(unittest.TestCase):
    """Nad jedním sandboxem: co slim vezme, co odmítne a s jakým odůvodněním."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        os.makedirs(os.path.join(self.root, "app", "models"))
        open(os.path.join(self.root, "app", "models", "sledovany.rb"), "w").close()
        open(os.path.join(self.root, "app", "models", "netrackovany.rb"), "w").close()
        subprocess.run(["git", "add", "app/models/sledovany.rb"], cwd=self.root, check=True)
        # `netrackovany.rb` NA DISKU JE, ale v gitu ne — přesně stav `T-082`,
        # kde soubor existoval a při úklidu disku zmizel i s důkazem.
        CZ._TRACKED_CACHE.clear()
        self.path = os.path.join(self.root, "CHECKLIST.md")

    def tearDown(self):
        CZ._TRACKED_CACHE.clear()
        self.tmp.cleanup()

    def plan(self, blocks):
        text = HEAD + "\n".join(blocks)
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(text)
        arch = {True: CZ._archive_file(text, "done"), False: CZ._archive_file(text, "live")}
        plan, skipped = CZ._slim_plan(self.path, text, arch)
        return [it["id"] for it in plan], dict(skipped)

    def test_zrusena_polozka_je_sbalitelna_i_bez_proofu(self):
        """`[-]` nemá výsledek práce, takže nemá ani artefakt, který by zestárnul.
        Commit k ní neexistuje a nikdy nevznikne — vyžadovat ho znamená vyžadovat
        důkaz o něčem, co se nestalo. Šest z šestnácti skipovaných v mBlue je tenhle případ."""
        moved, skipped = self.plan([_block("-", "T-901", [("why", FILL)])])
        self.assertIn("T-901", moved)
        self.assertNotIn("T-901", skipped)

    def test_sha_mimo_pole_proof_staci(self):
        """Otázka zní „je důkaz v gitu", ne „v kterém poli je odkaz napsaný".
        `T-304` má commit `77ff0cd` v `kontext:`, ne v `proof:`."""
        moved, _ = self.plan([_block("x", "T-902", [("kontext", "commit `77ff0cd`"),
                                                    ("why", FILL)])])
        self.assertIn("T-902", moved)

    def test_verzovana_cesta_staci_kdyz_je_opravdu_v_gitu(self):
        """R-8 doslova: „proof v gitu (obsahuje SHA / název testu / verzovanou cestu)".
        Slim z toho uměl jen sha."""
        moved, _ = self.plan([_block("x", "T-903",
                                     [("proof", "meno v `app/models/sledovany.rb`"),
                                      ("why", FILL)])])
        self.assertIn("T-903", moved)

    def test_cesta_mimo_git_nestaci_ani_kdyz_na_disku_je(self):
        """Tohle je celé R-8: `T-082` měla soubor NA DISKU, jen v gitignorovaném
        adresáři — a při úklidu zmizel. Kontrola existence na disku by ji propustila."""
        moved, skipped = self.plan([_block("x", "T-904",
                                           [("proof", "vystup v `app/models/netrackovany.rb`"),
                                            ("why", FILL)])])
        self.assertNotIn("T-904", moved)
        self.assertIn("T-904", skipped)

    def test_prosty_text_bez_odkazu_do_gitu_zustava(self):
        """R-8 nesmí tímhle zeslábnout: proof, který je jen prózou, se dál nesbalí."""
        moved, skipped = self.plan([_block("x", "T-905",
                                           [("proof", "zmereno rucne, vyslo to"),
                                            ("why", FILL)])])
        self.assertNotIn("T-905", moved)
        self.assertIn("T-905", skipped)

    def test_artifact_sam_o_sobe_staci(self):
        """Kdo pole `artifact:` napsal, R-8 splnil. Navíc je v `SLIM_KEEP`, takže po
        přesunu zůstává v živém souboru a `W-ARTIFACT-MISSING` hlídá dál."""
        moved, _ = self.plan([_block("x", "T-906", [("artifact", "~/dumps/x.sqlite3"),
                                                    ("proof", "zmereno rucne"),
                                                    ("why", FILL)])])
        self.assertIn("T-906", moved)

    def test_uz_zestihleny_blok_mlci_misto_poplachu(self):
        """Nosné pořadí podmínek. Dokud se slim ptal napřed na proof, dostalo
        9 už zeštíhlených položek hlášku „sbalením by se důkaz ztratil" — poplach
        o blocích, ze kterých není co sbalovat. Podle toho poplachu se pak
        diagnostikovalo ucpání ráčny a diagnóza vyšla mimo."""
        stub = _block("x", "T-907", [
            ("notes-agent", FILL),
            ("proof", "sbaleno do archivu → [CHECKLIST_DONE.md](CHECKLIST_DONE.md#t-907)"),
        ])
        moved, skipped = self.plan([stub])
        self.assertNotIn("T-907", moved)
        self.assertNotIn("T-907", skipped, "už zeštíhlený blok se nesmí hlásit jako ztráta důkazu")

    def test_details_si_commit_proof_drzi_dal(self):
        """Obě podmínky se rozešly schválně. `<details>` je ZTRÁTOVÉ sbalení —
        text se nahradí shrnutím a nikdo neověří, že originál zůstal; tam
        commit-proof platí beze změny."""
        text = (HEAD + "<details>\n\n"
                + _block("x", "T-908", [("proof", "zmereno rucne, bez commitu")])
                + "\n</details>\n")
        self.assertIn("W-COLLAPSE-NO-COMMIT",
                      " ".join(R.lint_warnings(text, self.path)))


class FieldOrArchiveTest(unittest.TestCase):
    """PŘÍTOK do živého souboru (`T-374`). `_field_or_archive` je jediné místo,
    kde `cz done`/`block`/`dispute` rozhoduje „proof zůstane v `CHECKLIST.md`,
    nebo jde do archivu". Do `T-374` se ptalo jen na POČET ŘÁDKŮ — a proof se
    v LCL píše jako JEDEN dlouhý řádek, takže `len(lines) == 1` a projde i 5 KB.
    Tímhle mechanismem R285 dostalo čtyři plné proofy do živého souboru a
    přetlačilo ráčnu; docstringové „tímhle R-2 zastavuje pilu u zdroje" pro
    dominantní případ neplatilo."""

    # ~5 KB na JEDNOM řádku — tvar, kterým proof do souboru reálně teče.
    # `.strip()` schválně: `_archive_put` tělo rstripuje, takže hodnota končící
    # mezerou by v archivu doslova nebyla a věta o verbatim by měřila rstrip.
    JEDNORADKOVY_5KB = ("Změřeno: " + "podrobný rozbor, který drží objem. " * 150).strip()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.path = os.path.join(self.root, "CHECKLIST.md")
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(HEAD)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, value, text=HEAD, kind="done"):
        return CZ._field_or_archive(self.path, text, "T-910", "Nazev polozky",
                                    "proof", value, kind)

    def archiv(self, fname="CHECKLIST_DONE.md"):
        with open(os.path.join(self.root, fname), encoding="utf-8") as f:
            return f.read()

    def test_jednoradkovy_dlouhy_proof_do_ziveho_souboru_NEPROJDE(self):
        """Jádro `T-374`. Před opravou se tahle hodnota vrátila verbatim."""
        self.assertEqual(len(self.JEDNORADKOVY_5KB.splitlines()), 1,
                         "test měří něco jiného, než si myslí — hodnota není jednořádková")
        self.assertGreater(len(self.JEDNORADKOVY_5KB.encode("utf-8")), 5000)

        stub = self.put(self.JEDNORADKOVY_5KB)

        self.assertNotEqual(stub, self.JEDNORADKOVY_5KB)
        self.assertIn("plný text v archivu", stub)
        self.assertLess(len(stub.encode("utf-8")), 400)

    def test_dlouhy_proof_je_v_archivu_verbatim(self):
        """Přesun, ne ztráta. Kdyby stub vznikl bez zápisu do archivu, byl by
        `T-374` výměna jednoho problému za horší."""
        self.put(self.JEDNORADKOVY_5KB)
        self.assertIn(self.JEDNORADKOVY_5KB, self.archiv())

    def test_stub_je_jednoradkovy_at_neukonci_blok_polozky(self):
        """Neodsazený řádek ukončí blok položky a zbytek textu vypadne z položky
        ven — proto stub nesmí mít druhý řádek."""
        self.assertNotIn("\n", self.put(self.JEDNORADKOVY_5KB))

    def test_kratky_proof_zustava_na_miste(self):
        """R-2 nesmí přestřelit na druhou stranu: běžný proof je odkaz do gitu
        a ten se čte na místě. Kdyby se archivoval i on, je z tenkého checklistu
        jen rejstřík odkazů."""
        value = "commit `abc1234` · test `test/integration/csv_export_order_test.rb`"
        self.assertEqual(self.put(value), value)
        self.assertFalse(os.path.exists(os.path.join(self.root, "CHECKLIST_DONE.md")),
                         "krátká hodnota si nemá zakládat archiv")

    def test_radkovy_strop_plati_dal(self):
        """Bajtový strop přibyl VEDLE řádkového, ne místo něj: dvanáct krátkých
        řádků je pod 600 B a stejně to není hodnota do mapy."""
        value = "\n".join(f"radek {i}" for i in range(12))
        self.assertLess(len(value.encode("utf-8")), CZ.FIELD_MAX_BYTES)
        self.assertIn("plný text v archivu", self.put(value))

    def test_kratka_viceradkova_hodnota_zustava_odsazena(self):
        """Chování, které tu bylo dřív, a je nosné ze stejného důvodu jako
        jednořádkový stub."""
        kept = self.put("prvni\ndruhy\ntreti")
        self.assertTrue(all(l.startswith("    ") for l in kept.splitlines()[1:]),
                        f"pokračovací řádky nejsou odsazené: {kept!r}")

    def test_strop_jde_prestavit_z_meta(self):
        """`max-field-bytes` je nastavení, ne konstanta zadrátovaná v nástroji —
        a zároveň důkaz, že archivaci způsobil právě tenhle strop."""
        text = HEAD.replace("- next-id: T-900", "- next-id: T-900\n- max-field-bytes: 9000")
        self.assertEqual(self.put(self.JEDNORADKOVY_5KB, text), self.JEDNORADKOVY_5KB)

    def test_dlouha_otazka_jde_do_archivu_taky(self):
        """`questions:` má vlastní tvar odrážek, takže `_field_or_archive` míjí
        a bajtový strop se do `cmd_ask` musel dopsat zvlášť. Bez toho by zbyla
        jedna otevřená cesta, kterou próza teče do živého souboru."""
        otazka = ("Ktera z variant plati? " * 60).strip()
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(HEAD + _block(" ", "T-911", [("depends-on", "—")]))

        with contextlib.redirect_stdout(io.StringIO()):   # `cz: OK (ask …)` do výstupu testu nepatří
            CZ.cmd_ask(self.path, types.SimpleNamespace(id="T-911", q=[otazka]))

        with open(self.path, encoding="utf-8") as f:
            live = f.read()
        self.assertIn("otázek v archivu", live)
        self.assertNotIn(otazka, live)
        self.assertIn(otazka, self.archiv("CHECKLIST_QUESTIONS.md"))


class AddWhyTest(unittest.TestCase):
    """PŘÍTOK třetími dveřmi (`T-377`). `cz add` skládal blok f-stringem
    (`f"  - why: {why or '—'}"`) a `_field_or_archive` nevolal vůbec — takže
    bajtový strop z `T-374` obcházel právě ten příkaz, kterým do souboru teče
    nejvíc: `cz done` běží JEDNOU na dokončenou položku, `cz add` na KAŽDOU
    novou, a `why:` je z definice ta nejdelší próza v položce.

    Změřeno na doslovném `why` z `T-376`: jeden `cz add` = **1 413 B** do živého
    souboru, po opravě **304 B**."""

    # Tvar, kterým `why` do souboru reálně teče: jeden dlouhý odstavec.
    DLOUHE_WHY = ("Nález kola, ZMĚŘENO: " + "rozbor příčiny, který drží objem. " * 40).strip()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.path = os.path.join(self.root, "CHECKLIST.md")
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(HEAD)

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, why, name="Nova polozka bez cisla v nazvu"):
        with contextlib.redirect_stdout(io.StringIO()):   # `cz: OK (add …)` do výstupu testu nepatří
            CZ.cmd_add(self.path, types.SimpleNamespace(
                name=name, section="Sekce A", why=why, dep=None, force=False))

    def live(self):
        with open(self.path, encoding="utf-8") as f:
            return f.read()

    def archiv(self, fname="CHECKLIST_QUESTIONS.md"):
        p = os.path.join(self.root, fname)
        if not os.path.exists(p):
            return None
        with open(p, encoding="utf-8") as f:
            return f.read()

    def test_dlouhe_why_neprojde_do_ziveho_souboru(self):
        """Jádro `T-377`. Před opravou tady bylo `why` verbatim."""
        self.assertGreater(len(self.DLOUHE_WHY.encode("utf-8")), CZ.FIELD_MAX_BYTES)

        self.add(self.DLOUHE_WHY)

        live = self.live()
        self.assertNotIn(self.DLOUHE_WHY, live)
        self.assertIn("plný text v archivu", live)
        self.assertIn(self.DLOUHE_WHY, self.archiv())

    def test_stub_why_je_jednoradkovy(self):
        """Stejný důvod jako u `proof:` (`T-374`): neodsazený druhý řádek by ukončil
        blok položky a `depends-on:`/`proof:` by z ní vypadly ven."""
        self.add(self.DLOUHE_WHY)
        why_line = [l for l in self.live().splitlines() if l.startswith("  - why:")]
        self.assertEqual(len(why_line), 1)
        blok = self.live()[self.live().index("- [ ] `T-900`"):]
        self.assertIn("  - depends-on:", blok)
        self.assertIn("  - proof:", blok)

    def test_kratke_why_zustava_na_miste(self):
        """R-2 nesmí přestřelit: krátké `why` je jedna věta a ta se čte v mapě.
        Kdyby se archivovalo i ono, je z každé nové položky odkaz do archivu."""
        self.add("Přemek #221 — export padá na prázdné firmě.")
        self.assertIn("Přemek #221", self.live())
        self.assertIsNone(self.archiv(), "krátké why si nemá zakládat archiv")

    def test_soubeh_nenechava_osirelou_kotvu(self):
        """⚠️ Past, kvůli které se archiv zapisuje AŽ PO živém souboru. `reserve_item`
        je „zapiš a ověř" smyčka: kdo prohraje souběh, zahodí rozdělané ID a bere si
        další. Zápis do archivu uvnitř skládání bloku by tedy nechal kotvu `### T-900`
        pro ID, které se nikdy nepoužilo — a `cz slim` i balíček by pak dohledávaly
        text položky, která neexistuje."""
        orig = CZ.insert_item
        state = {"n": 0}

        def kolizni(text, section, block):
            state["n"] += 1
            if state["n"] == 1:
                # Souběžný `cz add` z jiného procesu: vzal si T-900 a posunul next-id.
                # Naše iterace prohrála, T-900 zahazuje a ve druhém kole bere T-901.
                with open(self.path, "w", encoding="utf-8") as f:
                    f.write(text.replace("- next-id: T-900", "- next-id: T-901")
                            + "\n- [ ] `T-900` Cizi soubezny zapis\n  - proof:\n")
            return orig(text, section, block)

        CZ.insert_item = kolizni
        try:
            self.add(self.DLOUHE_WHY)
        finally:
            CZ.insert_item = orig

        self.assertEqual(state["n"], 2, "souběh se nenasimuloval — test měří něco jiného")
        self.assertIsNotNone(self.archiv(), "dlouhé why se vůbec nearchivovalo")
        kotvy = [l for l in self.archiv().splitlines() if l.startswith("### ")]
        self.assertEqual(len(kotvy), 1, f"osiřelá kotva po zahozeném ID: {kotvy}")
        self.assertIn("T-901", kotvy[0], "kotva patří zahozenému ID, ne tomu zapsanému")
        # `T-900` v živém souboru JE — je to položka toho souběžného zapisovače.
        # Nesmí být v ARCHIVU: tam by ji dala jen naše zahozená iterace.
        self.assertNotIn("T-900", self.archiv())
        self.assertIn("(CHECKLIST_QUESTIONS.md#t-901)", self.live())

    def test_inbox_drain_jde_toutez_cestou(self):
        """`cz inbox drain` sdílí `reserve_item` (to je jeho smysl), takže se oprava
        propisuje i tam. Jeho `why` je ale strojové a krátké („z inboxu, …") — nesmí
        se tedy začít archivovat, jinak by každý drainnutý zápis vyrobil kotvu."""
        ipath = os.path.join(self.root, "INBOX.md")
        with open(ipath, "w", encoding="utf-8") as f:
            f.write("# Inbox\n\n- [ ] 2026-08-01T10:00Z · dan · Sjednotit hlavicky tabulek\n")

        with contextlib.redirect_stdout(io.StringIO()):
            CZ.cmd_inbox(self.path, types.SimpleNamespace(
                inbox_cmd="drain", text=None, take="all", section="Sekce A", force=False))

        self.assertIn("z inboxu, dan", self.live())
        self.assertIsNone(self.archiv(), "strojové why z drainu nemá co dělat v archivu")


class BrokenArchiveAnchorTest(unittest.TestCase):
    """W-ANCHOR-BROKEN (`T-391`) — kotva do archivu, která neexistuje.

    Slimming i `cz done` nechají v živém souboru **jen odkaz**, takže rozbitá kotva
    znamená, že se k textu nikdo nedostane. Selhává to tiše: soubor existuje, prohlížeč
    jen skočí na začátek. Doloženo `T-331` → `#t-331-proof`, kde nadpis s tím suffixem
    nikdy nevznikl a nikdo si toho 30 kol nevšiml.
    """

    ARCH = "# archiv\n\n### T-901\n\ntext\n\n### T-902 — s názvem\n\ntext\n"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        with open(os.path.join(self.root, "CHECKLIST_QUESTIONS.md"), "w", encoding="utf-8") as f:
            f.write(self.ARCH)

    def _warns(self, body):
        p = os.path.join(self.root, "CHECKLIST.md")
        with open(p, "w", encoding="utf-8") as f:
            f.write(body)
        return [w for w in R.lint_warnings(R.read(p), p) if w.startswith("W-ANCHOR-BROKEN")]

    def test_reports_anchor_that_does_not_exist(self):
        w = self._warns(HEAD + _block(" ", "T-901", [
            ("why", "→ [archiv](CHECKLIST_QUESTIONS.md#t-901-proof)"), ("depends-on", "—")]))
        self.assertEqual(len(w), 1, w)
        self.assertIn("#t-901-proof", w[0])

    def test_plain_id_anchor_is_fine_even_when_heading_has_a_title(self):
        """Konvence projektu je `#<id>` ↔ `### <ID> — název`. Kdyby se počítal plný
        GitHub slug, hlásilo by se 438 odkazů ze 439 a nikdo by to nečetl."""
        self.assertEqual(self._warns(HEAD + _block(" ", "T-901", [
            ("why", "→ [a](CHECKLIST_QUESTIONS.md#t-901) [b](CHECKLIST_QUESTIONS.md#t-902)"),
            ("depends-on", "—")])), [])

    def test_reports_missing_target_file(self):
        w = self._warns(HEAD + _block(" ", "T-901", [
            ("why", "→ [archiv](CHECKLIST_NENI.md#t-901)"), ("depends-on", "—")]))
        self.assertEqual(len(w), 1, w)
        self.assertIn("neexistuje", w[0])

    def test_stays_a_warning_never_an_error(self):
        p = os.path.join(self.root, "CHECKLIST.md")
        with open(p, "w", encoding="utf-8") as f:
            f.write(HEAD + _block(" ", "T-901", [
                ("why", "→ [x](CHECKLIST_QUESTIONS.md#t-901-proof)"), ("depends-on", "—")]))
        self.assertEqual(R.lint(R.read(p), p), [])


class RealProjectAnchorsTest(unittest.TestCase):
    """Přejímka `T-391` nad skutečným repem — jen čte."""

    def test_no_broken_anchor_left(self):
        for name in ("CHECKLIST.md", "CHECKLIST_ARCHIVE.md"):
            p = os.path.join(ROOT, name)
            if not os.path.exists(p):
                continue
            with self.subTest(file=name):
                self.assertEqual(
                    [w for w in R.lint_warnings(R.read(p), p) if w.startswith("W-ANCHOR-BROKEN")],
                    [], f"{name}: odkaz do archivu míří na neexistující kotvu")


if __name__ == "__main__":
    unittest.main(verbosity=2)
