# Living Checklist Loop (LCL)

Jeden rostoucí markdownový soubor jako živý kontrakt, který řídí vývoj softwaru
i návrh hardwaru. Agenti (i lidé) na něm pracují ve smyčce: každé kolo jeden
agent zkontroluje předchozí práci, vezme první nehotový úkol, splní ho a doloží
**důkazem**. Soubor v čase roste a zmoudří — ověřené samozřejmosti se povyšují do
popisu sekce jako invarianty, které se už neověřují.

## Co plugin přidá

Skill **`lcl`**. Spustíš ho `/lcl`, nebo přirozeně: „spusť checklist loop",
„start LCL", „další kolo smyčky", „založ checklist loop", „zkontroluj a pokračuj".

Skill umí:

- **Založit** `CHECKLIST.md` ze šablony a pomoct s prvními sekcemi a úkoly.
- **Řídit smyčku přímo v Coworku** — Claude je agent: každé kolo auditne
  předchůdce, posune jeden úkol a doloží ho, s tvrdými pravidly (žádné `[x]` bez
  důkazu, žádná blbá poslušnost — místo toho `[Q]` otázka nebo `[D]` spor).
- **Fail fast, fail cheap** — smyčku ukončí hned, jak přestane dávat smysl
  (deadlock, stagnace, thrash, stará otázka/spor, rozpočet).
- **Automatizovaně** — přibalený `runner.py` (model-agnostický) pro běh mnoha kol
  bez dozoru přes API/CI/vlastní CLI.

## Stavy položky

`[ ]` todo · `[~]` rozpracováno · `[x]` hotovo (nutný proof) · `[?]` hotovo, ověří
člověk (verify) · `[!]` blokováno (blocker) · `[Q]` otázka(y) k zadání
(questions) · `[D]` chyba zadání (dispute) · `[-]` zrušeno.

## Přibalené soubory

- `skills/lcl/SKILL.md` — řídící instrukce skillu.
- `skills/lcl/references/mechanism.md` — celý návrh mechanismu.
- `skills/lcl/references/round-protocol.md` — přesných 6 kroků kola.
- `skills/lcl/references/runner.py` — automatizovaný runner s validací a stopkou.
- `skills/lcl/references/CHECKLIST.template.md` — prázdná šablona.
- `skills/lcl/references/EXAMPLE.md` — vyplněná ukázka (firmware + deska).

## Rychlý start

1. Řekni „založ checklist loop" a přidej prvních pár úkolů.
2. Řekni „spusť kolo" — Claude auditne předchozí práci a posune jeden úkol s důkazem.
3. Opakuj. Když se něco zasekne, dostaneš jasný důvod a co čeká na tebe.
