# Living Checklist Loop (LCL)

> **czechlist** — český checklist, co si píše (a kontroluje) sám. 🇨🇿 ✅

<sub>Nejste z Česka? Stručné zadání ve vašem jazyce:
[English](docs/lang/en.md) · [Deutsch](docs/lang/de.md) · [Español](docs/lang/es.md) ·
[Français](docs/lang/fr.md) · [Italiano](docs/lang/it.md) · [Polski](docs/lang/pl.md) ·
[Русский](docs/lang/ru.md) · [中文](docs/lang/zh.md)</sub>

---

**Jeden soubor, který roste s projektem, pamatuje si za vás a sám se kontroluje.**

`CHECKLIST.md` je zároveň *to-do list*, *paměť* i *pravidla* projektu. Pracují na něm
lidé i AI agenti — ve smyčce, jeden po druhém: každý zkontroluje předchozí práci,
vezme další úkol, splní ho a **doloží důkazem**. Hotové bez důkazu neprojde. Celé to
žije v gitu, takže máte historii i „kdo, co a proč".

## Co to je — polopatě

Znáte to: rozdělaná práce, půlka věcí „skoro hotová", a za měsíc nikdo neví, co
vlastně platí. LCL tomu dává řád jediným textovým souborem:

- ✅ **Úkol je hotový, jen když to dokáže.** `[x]` musí mít `proof:` (příkaz, test,
  odkaz) — žádné „mělo by fungovat".
- 🧠 **Nic se neztratí.** Soubor je paměť projektu; co se jednou ověří, povýší se na
  „platí trvale" a už se to neřeší dokola.
- 🤝 **Pro lidi i agenty, pro software i hardware.** Zná jen *úkol → důkaz →
  ověření*, ne „kód" nebo „součástku".
- 🛑 **Neplýtvá.** Když práce přestane dávat smysl (zablokováno, točí se to
  dokola, nezodpovězená otázka), smyčka se sama zastaví — ještě než utratí kolo.

## Jak to vypadá

```markdown
## Autentizace
- [x] `T-014` Rate-limit na /login
  - proof: `pytest -k login_rl` → 3 passed
- [ ] `T-015` Reset hesla přes e-mail
  - depends-on: T-014
  - proof:
- [Q] `T-016` Kolik pokusů povolit, než účet zamkneme?
  - questions:
    - na IP, nebo na účet?
```

Runner tenhle soubor přečte, dá ho agentovi (nebo vám), zvaliduje výsledek a
atomicky zapíše. `[x]` bez důkazu? Odmítnuto. Otázka `[Q]` bez odpovědi moc kol?
Eskaluje na člověka.

## Proč

Agenti nemají trvalou paměť a nevěří si. Lidské projekty zase zapomínají, proč se
kdysi něco rozhodlo. LCL dává obojímu **jediný zdroj pravdy**, kde je paměť i
kontrakt „co musí platit o výsledku" — a vynucuje, aby „hotovo" opravdu znamenalo
hotovo.

<details>
<summary><b>Všechny vlastnosti</b> (rozklikněte)</summary>

- **Povinný důkaz** — `[x]` bez `proof` je neplatný stav; runner ho odmítne.
- **Ratchet** — každé kolo začíná auditem předchůdce; nalezená chyba se odškrtne,
  agent si ji vezme za svou a ukáže, jak to má být. Chyba nevydrží dvě kola.
- **Přenos kontextu** — `notes:` předává poznání dalšímu agentovi.
- **Dozrávající invarianty** — ověřené samozřejmosti se povyšují do popisu sekce
  a už se neověřují.
- **Blbuvzdornost** — místo předstíraného splnění vadného zadání agent zvedne
  `[Q]` (otázka) nebo `[D]` (spor). Zákaz blbé poslušnosti.
- **Šest údržbových rolí** — **rozbíječ** rozbije moc velký úkol (`[>]` + děti),
  **čistič** slučuje/maže/sbaluje hotové podstromy, **řadič** přerovnává pořadí =
  prioritu, **synchronizátor** drží checklist v souladu s codebase, **údržbář** srovná
  časový posun a přejme hlášení (lead pod člověkem), **paralelizér** označí, co smí
  běžet souběžně (`parallel-with:`), a hlídá rozjeté proudy. Runner je přiřazuje
  kolům deterministicky dle fáze. Uzavření umbrelly vyžaduje integrační důkaz
  (celek se ověřuje jako celek).
- **Vstup shora / výstup dole** — `## Nahlášené` (feedback/bug/idea, jen člověk,
  i zvenku, na očích) + `## Vyřešeno` (Údržbář: řešení + verze) nahoře; lidský
  `## Deník` (`Autor: text`, historie nedotknutelná) úplně dole.
- **Log bokem** — strojový log NENÍ v souboru (bobtnal by), píše ho runner do
  sidecar `CHECKLIST.md.log`.
- **Identita a jazyk** — `lang:` je hlavní metadatum; může být i vlastní varianta
  (dialekt, osobní styl). Dokument nese identitu svých lidských tvůrců.
- **Model-tier routování** — role nese doporučený model: běžné kolo (Stavitel) levně
  (base), údržbové role ostře (strong), lead/epic vzácně (top). `--economy` sráží noční
  Stavitele o tier níž. Runner jen doporučí (je model-agnostický), routuje lead.
- **Git-friendly, volitelně** — Issues→úkoly, PR validované přes CI (`--check`),
  Actions/Artifacts; `gh`/API/MCP; secrets v `.env.local`; lineární historie.
- **CLI `cz`** — lidský vstup s realtime validací (`cz add/done/report/diary…`).
- **Fail fast, fail cheap** — smyčka se ukončí hned, jak přestane dávat smysl
  (deadlock, stagnace, thrash, stará otázka/spor, rozpočet), ještě před voláním
  agenta.

**Stavy položky:**
`[ ]` todo · `[~]` rozpracováno · `[x]` hotovo (proof) · `[?]` hotovo, ověří
člověk (verify) · `[!]` blokováno (blocker) · `[Q]` otázka(y) (questions) ·
`[D]` spor o zadání (dispute) · `[>]` rozpadnuto na děti (split-into) ·
`[>↑]` rozpadnuto do souboru (linked umbrella, děti v `czechlist/<id>.md` —
viz `docs/design/SPEC-linked-umbrella.md`) · `[-]` zrušeno/sloučeno.

</details>

## Rychlý start

Potřebujete jen Python 3 (žádné závislosti). Git je volitelný, ale doporučený.

```bash
# 1a) prázdný projekt: založ si checklist ze šablony
cp CHECKLIST.template.md CHECKLIST.md

# 1b) NEBO existující codebase: naimportuj ji — audit → předvyplněný CHECKLIST.md
#     (opakovaně na existujícím = read-only drift report, nic nepřepíše)
python3 cz sync

# 1c) kdykoli: co je projekt zač + jak je czechlist zapojený (read-only)
python3 cz doctor

# 1d) před callem: stav checklistu jedním pohledem + co hoří
#     (spory, otázky, hlášení, blokace, verify, vypršelý zámek, thrash, drift;
#      počítá i subchecklisty [>↑]; --json pro orchestrátor)
python3 cz stats

# 1e) audit a log bez čtení mega-souboru: poslední uzavřená položka / posledních N kol
python3 cz last
python3 cz log --tail 10
python3 cz log --since-round 250

# 1f) „CO JE T-314?" — všechno, co nástroj o jedné položce ví, jedním příkazem.
#     Blok verbatim (i když leží v subchecklistu), depends-on OBĚMA směry, rodina
#     (rodič/děti/subchecklist), kontext z archivu inline, zmínky v ## Log i v sidecaru
#     i v gitu, nahlášené, inbox, nálezy `cz check`. Read-only.
#     ID bere tolerantně: `T-314`, `t-314` i `314`. Aliasy: `about`, `info`.
python3 cz show T-314
python3 cz show T-314 --full     # nezkracuj archivní bloky ani log
python3 cz show T-314 --json     # pro orchestrátor

# 1g) KOLOVÝ BALÍČEK (v0.9.0) — soběstačný vstup pro jedno kolo.
#     Kolo pak CHECKLIST.md neotvírá vůbec: dostane položku verbatim, rozřešený
#     kontext z archivu, depends-on i se stavy, invarianty a DoD své sekce,
#     poslední 3 řádky logu a blok předchůdce k auditu.
#     Měřeno na ostrém nasazení: 262 KB → medián 7,5 KB balíčku (35× méně).
python3 cz next --packet
python3 cz next --packet --out kolo.md          # do souboru
python3 cz next --packet --json                 # pro orchestrátor
python3 cz next --batch T-337,T-338,T-339       # dávkové kolo, invarianty jednou

# 1h) INBOX (v0.9.2) — vlastník píše I ZA BĚHU KOLA.
#      Nesahá na CHECKLIST.md, nebere next-id, nekouká na zámek. Hlavní session
#      pak mezi koly vybrané záznamy převede na položky; nic se nemaže.
python3 cz inbox "klient chce jinou fakturaci"
python3 cz inbox "…" --as "Dan"      # globální přepínače jdou i ZA podpříkazem
python3 cz inbox --list
python3 cz inbox drain                                  # co je ve frontě
python3 cz inbox drain --take 1,3 -s "Sekce A"          # převeď vybrané

# 1i) ZEŠTÍHLENÍ (v0.9.0) — hotové bloky s commit-proofem a dlouhý kontext
#     otevřených položek do archivu, do živého souboru stub + odkaz.
#     Před zápisem porovná před/po (sekce, popisné řádky, INV-, DoD, ID, cz stats)
#     a při JAKÉMKOLI rozdílu nezapíše nic a řekne co by se ztratilo.
python3 cz slim --dry-run                       # rozvaha, nic nezapíše
python3 cz slim

# 1j) REGÁL HOTOVÝCH POLOŽEK (v0.11.0) — `slim` nechává hotové bloky v souboru a jen
#     krátí jejich pole; `archive` je odveze CELÉ ven, verbatim a i s ID, do
#     `<jméno>_ARCHIVE.md`. Není to kopie — v živém souboru už nejsou. `cz` regál čte
#     jako overlay, takže `depends-on` na archivované ID se dál rozřeší, `cz stats`
#     hlásí táž čísla a `cz show` položku najde i tam.
python3 cz archive --dry-run                    # rozvaha, nic nezapíše
python3 cz archive

# 1k) v cizím repu, kam ses czechlist zkopíroval: aktualizuj NÁSTROJ na novější vydání
#     (stáhne cz + runner.py z upstreamu; --check jen zjistí, --ref přišpendlí verzi)
python3 cz update

# 2) odzkoušej smyčku bez modelu (human backend)
python3 runner.py CHECKLIST.md --rounds 1

# 3) napoj vlastního agenta (prompt na stdin, nový soubor na stdout)
python3 runner.py CHECKLIST.md --rounds 20 --agent cmd --cmd "muj-agent" \
  --stall 2 --max-reopens 2 --qd-patience 2 --consolidate-every 5
```

Nebo v [Coworku](https://claude.com/claude-code) nainstaluj přiložený
`living-checklist-loop.plugin` a řekni „spusť checklist loop" / `/lcl`.

### Stropy, které drží soubor tenký (v0.9.0)

Checklist má být **rejstřík, ne archiv**. Do v0.8.0 to hlídala varování, a ta
nikoho nezastavila: v referenčním nasazení svítilo `W-FILE-SIZE` 56 kol po sobě
a `cz check` u něj končil exit 0. Od v0.9.0 to hlídá nástroj — nastavuje se
v `## Meta`:

| klíč | výchozí | co dělá |
|---|---|---|
| `max-kb` | 60 | `cz check` nad stropem **padá** (`E-FILE-SIZE`). Zápis, který soubor nad stropem ještě **zvětší**, se odmítne; **zmenšující projde vždycky**, aby zůstala průchozí cesta ven. |
| `max-field-lines` | 10 | delší `proof`/`blocker`/`dispute`/`questions` jde automaticky do archivu pod kotvu `### <ID>`, do živého souboru stub + odkaz |
| `max-field-bytes` | 600 | týž archiv, ale měřeno v **bajtech** — platí **vedle** řádkového stropu (padne-li kterýkoli, jde pole do archivu). Bez něj projde jednořádkový proof o kilobajtech, protože má `len(lines) == 1` |
| `max-log-chars` | 200 | strop na řádek `cz log`; delší se **odmítne** — detail patří do commit message kola, kde ho git indexuje |
| `archive-done` | `CHECKLIST_DONE.md` | kam se sbalují hotové položky |
| `archive-live` | `CHECKLIST_QUESTIONS.md` | kam jde dlouhý kontext otevřených položek |
| `archive-items` | `<jméno>_ARCHIVE.md` | regál pro `cz archive` — celé hotové bloky verbatim i s ID (v0.11.0). Nepovinný: bez něj se projekt chová přesně jako předtím |

**Existující projekt nic neshodí.** Dokud `max-kb` v `## Meta` není, `E-FILE-SIZE`
se nehlásí — jen varování s příkazem, který to spraví:

```bash
python3 cz sync --arm-size    # nastaví max-kb na dnešek (nebo 60 KB, co je víc)
```

Je to **ráčna**: nahoru se hodnota sama nikdy nepohne (jen `--force`) a každý
úspěšný `cz slim` ji srazí níž.

## Ukázky

```bash
python3 tests/demo_mnauzilla.py   # důkaz, ratchet, [Q]/[D], deadlock stop
python3 tests/demo_strom.py       # rozpad velkého úkolu → konsolidace podstromu
```

Obě běží přes skutečný `runner.py`, takže zároveň ověřují validaci i stopku.

<details>
<summary><b>Struktura repa</b> (rozklikněte)</summary>

```
runner.py                 model-agnostický runner (smyčka + validace + fail-fast + --check lint)
cz                        CLI pro lidský vstup s realtime validací (vč. `cz sync`/`cz doctor`/`cz stats`/`cz log`/`cz last`/`cz show`/`cz archive`)
CHECKLIST.template.md      prázdná šablona k okamžitému použití
LICENSE                    MIT
.env.local.example         vzor pro tokeny (zkopíruj na .env.local, negituje se)
.github/workflows/lcl-validate.yml   CI: runner.py --check na PR
docs/                     uživatelská dokumentace
  RUNNER.md               algoritmus smyčky a stop-podmínky
  AGENT_PROMPT.md         instrukce agenta pro jedno kolo
  EXAMPLE.md              vyplněná ukázka (firmware + deska)
  GIT.md                  napojení na providera + lineární historie
  BRIEF.md                stručné zadání — ORIGINÁL (česky)
  lang/                   překlady briefu (en, de, es, fr, it, pl, ru, zh) → link na originál
  design/                 návrhové dokumenty (pro toho, kdo chce rozumět mechanismu)
    SPEC.md               celý návrh mechanismu
    PITCH.md              krátký pitch
tests/                    živé self-testy (běží přes skutečný runner.py)
  demo_mnauzilla.py       důkaz, ratchet, [Q]/[D], fail-fast
  demo_strom.py           rozpad → konsolidace
plugin/living-checklist-loop/   zdroj Cowork/Claude-Code pluginu (skill `lcl`)
living-checklist-loop.plugin    zabalený plugin k instalaci
```

Strojový log každého projektu žije vedle jeho `CHECKLIST.md` jako `CHECKLIST.md.log`.

</details>

## Přispějte

Projekt je otevřený ([MIT](LICENSE)) a **kolaborace vítaná** — ať jste vývojář,
hardwarář, nebo si jen chcete pohrát:

- 💡 **Nápad, chyba, zpětná vazba?** Založte [issue](https://github.com/junkycoder/czechlist/issues).
  Nemusíte umět kód — stačí popsat.
- 🔧 **Vylepšení?** Pošlete [pull request](https://github.com/junkycoder/czechlist/pulls).
  CI ho zkontroluje (`runner.py --check`); držte se lineární historie
  (rebase/squash, viz [docs/GIT.md](docs/GIT.md)).
- 🌍 **Váš jazyk chybí nebo je překlad kostrbatý?** Přidejte / opravte
  [`docs/lang/`](docs/lang) a odkaz z [BRIEF.md](docs/BRIEF.md).
- ⭐ Když vám dává smysl, dejte hvězdu — ať to najdou další.

Otázky a nápady klidně do [issue](https://github.com/junkycoder/czechlist/issues).
Na hrubost není důvod; na důkaz ano. 🙂

## Licence

[MIT](LICENSE) © 2026 Daniel Fakan Hromada. Forkuj, uprav, používej.
