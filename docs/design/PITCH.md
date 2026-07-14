# Living Checklist Loop — pitch pro další tvůrce

## Problém
Agenti nemají trvalou paměť a navzájem si nevěří. Každý začíná nanovo, znovu
ověřuje už hotové věci a plodí kód/návrhy, o kterých nikdo neví, jestli opravdu
splňují zadání. Klasické issue trackery řeší „kdo a kdy", ne „co musí platit
o výsledku a jak to víme".

## Nápad
**Jeden markdownový soubor jako živý kontrakt.** Popisuje, co musí výsledek
splňovat. Agenti i lidé na něm pracují ve smyčce: každé kolo jeden agent
zkontroluje předchozí práci, vezme první nehotový úkol, splní ho a **doloží
důkazem**. Soubor v čase roste a zmoudří — ověřené samozřejmosti se „povýší" do
popisu sekce jako **invarianty**, které už nikdo znovu neověřuje.

## Proč je to jiné
- **Důkaz je povinný.** `[x]` bez `proof` je neplatný stav; runner ho odmítne.
  Když agent neumí doložit sám (typicky hardware), napíše `verify:` — přesný
  postup, jak to potvrdí člověk. Nic „hotového" nezůstane nedoloženo.
- **Vzájemná kontrola zdarma.** Každé kolo začíná auditem předchůdce. Chyby se
  chytají hned další kolo, ne až v revizi na konci.
- **Soubor se učí.** Invarianty snižují náklady: zralé checky se přestanou
  ověřovat, agent řeší jen skutečně otevřené věci.
- **Doménově neutrální.** Nezná „kód" ani „součástku", jen položku, důkaz a
  postup ověření. Stejný soubor řídí firmware i návrh desky.
- **Univerzální runtime.** Runner je 200 řádků; jediná závislost na modelu je
  funkce `text -> text`. API, lokální LLM, CLI agent nebo člověk — vyměnitelné.

## Jak to vypadá v praxi
Začneš třemi položkami. Smyčka běží. Za pár kol máš dvanáct položek, dva
invarianty a log, ze kterého kdokoli pozná historii bez čtení gitu. Aktivních
položek ubývá, invariantů přibývá — projekt konverguje.

## Co je v balíčku
- `01_SPEC` — celý mechanismus (formát, stavy, smyčka, povyšování, souběh).
- `02_CHECKLIST.template.md` — prázdná šablona, začni za minutu.
- `02b_EXAMPLE_filled.md` — reálná ukázka (firmware + deska) po 6 kolech.
- `03_RUNNER` + `04_runner.py` — algoritmus a odladěný model-agnostický runner
  s tvrdou validací (odmítne nekonzistentní kolo).
- `../AGENT_PROMPT.md` — 6 kroků, které agent dostane každé kolo.

## Vyzkoušej za 3 minuty
```
cp 02_CHECKLIST.template.md CHECKLIST.md
python3 04_runner.py CHECKLIST.md --rounds 1        # human backend, bez modelu
# nebo napoj vlastní CLI/agenta:
python3 04_runner.py CHECKLIST.md --rounds 10 --agent cmd --cmd "muj-agent"
```

Jeden soubor. Rostoucí seznam požadavků. Každý splněný s důkazem. Agenti se
střídají a hlídají navzájem. To je celé.
