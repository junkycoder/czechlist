# Living Checklist Loop (LCL)

> **czechlist** — český checklist, co si píše (a kontroluje) sám. 🇨🇿 ✅

Jeden rostoucí markdownový soubor jako živý kontrakt, který řídí vývoj softwaru
i návrh hardwaru. Agenti (i lidé) na něm pracují ve smyčce: každé kolo jeden
agent zkontroluje předchozí práci, vezme první nehotový úkol, splní ho a doloží
**důkazem**. Soubor v čase roste a zmoudří.

## Proč

Agenti nemají trvalou paměť a nevěří si. LCL dává projektu jediný zdroj pravdy,
kde je paměť i kontrakt „co musí platit o výsledku". Funguje pro SW i HW, protože
zná jen položku, důkaz a postup ověření — ne „kód" nebo „součástku".

## Klíčové vlastnosti

- **Povinný důkaz** — `[x]` bez `proof` je neplatný stav; runner ho odmítne.
- **Ratchet** — každé kolo začíná auditem předchůdce; nalezená chyba se odškrtne,
  agent si ji vezme za svou a ukáže, jak to má být. Chyba nevydrží dvě kola.
- **Přenos kontextu** — `notes:` předává poznání dalšímu agentovi.
- **Dozrávající invarianty** — ověřené samozřejmosti se povyšují do popisu sekce
  a už se neověřují.
- **Blbuvzdornost** — místo předstíraného splnění vadného zadání agent zvedne
  `[Q]` (otázka) nebo `[D]` (spor). Zákaz blbé poslušnosti.
- **Čtyři údržbové role** — **rozbíječ** rozbije moc velký úkol (`[>]` + děti),
  **čistič** slučuje/maže/sbaluje hotové podstromy, **řadič** přerovnává pořadí =
  prioritu, **údržbář** srovná časový posun a přejme hlášení (lead pod člověkem).
  Uzavření umbrelly vyžaduje integrační důkaz (celek se ověřuje jako celek).
- **Vstup shora / výstup dole** — `## Nahlášené` (feedback/bug/idea, jen člověk,
  i zvenku, na očích) + `## Vyřešeno` (Údržbář: řešení + verze) nahoře; lidský
  `## Deník` (`Autor: text`, historie nedotknutelná) úplně dole.
- **Log bokem** — strojový log NENÍ v souboru (bobtnal by), píše ho runner do
  sidecar `CHECKLIST.md.log`.
- **Identita a jazyk** — `lang:` je hlavní metadatum; může být i vlastní varianta
  (dialekt, osobní styl). Dokument nese identitu svých lidských tvůrců.
- **Git-friendly, volitelně** — Issues→úkoly, PR validované přes CI (`--check`),
  Actions/Artifacts; `gh`/API/MCP; secrets v `.env.local`; lineární historie.
- **CLI `cz`** — lidský vstup s realtime validací (`cz add/done/report/diary…`).
- **Fail fast, fail cheap** — smyčka se ukončí hned, jak přestane dávat smysl
  (deadlock, stagnace, thrash, stará otázka/spor, rozpočet), ještě před voláním
  agenta.

## Stavy položky

`[ ]` todo · `[~]` rozpracováno · `[x]` hotovo (proof) · `[?]` hotovo, ověří
člověk (verify) · `[!]` blokováno (blocker) · `[Q]` otázka(y) (questions) ·
`[D]` spor o zadání (dispute) · `[>]` rozpadnuto na děti (split-into) ·
`[-]` zrušeno/sloučeno.

## Struktura repa

```
runner.py                 model-agnostický runner (smyčka + validace + fail-fast + --check lint)
cz                        CLI pro lidský vstup s realtime validací (vč. `cz init`)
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

## Rychlý start

```bash
# 1a) prázdný projekt: založ si checklist ze šablony
cp CHECKLIST.template.md CHECKLIST.md

# 1b) NEBO existující codebase: naimportuj ji (audit → předvyplněný CHECKLIST.md)
python3 cz init            # ./cz init, když je spustitelný

# 2) odzkoušej smyčku bez modelu (human backend)
python3 runner.py CHECKLIST.md --rounds 1

# 3) napoj vlastního agenta (prompt na stdin, nový soubor na stdout)
python3 runner.py CHECKLIST.md --rounds 20 --agent cmd --cmd "muj-agent" \
  --stall 2 --max-reopens 2 --qd-patience 2 --consolidate-every 5
```

Nebo v Coworku nainstaluj `living-checklist-loop.plugin` a řekni
„spusť checklist loop" / `/lcl`.

## Ukázky

```bash
python3 tests/demo_mnauzilla.py   # důkaz, ratchet, [Q]/[D], deadlock stop
python3 tests/demo_strom.py       # rozpad velkého úkolu → konsolidace podstromu
```

Obě běží přes skutečný `runner.py`, takže zároveň ověřují validaci i stopku.

## Licence

[MIT](LICENSE) © 2026 Daniel Fakan Hromada. Forkuj, uprav, používej.
