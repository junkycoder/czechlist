# Kontrakty referenčního nasazení

Tyhle dva soubory **nejsou testy tohohle repa**. Jsou to kontrakty projektu, který
czechlist řídí v ostrém provozu (mBlue), zrcadlené sem **bajtově shodně**.

**Nesmí se v nich měnit ani řádek.** Když je změna nástroje nutí měnit, je to nález,
ne úprava testu. Ověření shody s upstreamem kontraktu:

```bash
diff -r ../../test/czechlist /cesta/k/mblue/test/czechlist   # musí být prázdný
```

Proto taky leží v `test/czechlist/`, a ne v `tests/`: obojí si počítá `ROOT` jako tři
adresáře nad sebou. Jiná hloubka cesty = načtou si cizí `runner.py`.

## Jak je pouštět

```bash
python3 tests/test_contracts.py
```

**Ne přímo.** Přímé spuštění (`python3 test/czechlist/test_umbrella.py`) skončí třemi
chybami `FileNotFoundError` — třída `TestRealProject` v obou souborech čte
`<ROOT>/CHECKLIST.md`, tedy živý checklist řízeného projektu. Repo samotného nástroje
žádný nemá.

Není to regrese a není to ani v pořádku: **tři testy, které v tomhle repu nikdy nic
netestují, jsou přesně ten druh tiché zelené, kvůli kterému kontrakty existují.**
Spouštěč `tests/test_contracts.py` je proto vynechá jen tehdy, když `<ROOT>/CHECKLIST.md`
opravdu není, a nahlásí kolik jich vynechal. V nasazeném projektu běží normálně a jsou
tam smysluplné.

| kde | co běží |
|---|---|
| repo nástroje (bez `CHECKLIST.md`) | 45 testů, 3 přeskočené s důvodem |
| nasazený projekt | 48 testů |

## Proč je to takhle

Referenční nasazení jelo do 31. 7. 2026 na v0.8.0 **plus lokální patch** (`5840ead`,
T-322: deštníky `[>↑]` v pořadí práce), který se nikdy nevrátil do upstreamu.
`test_umbrella_next.py` byl psaný proti němu a hlásil zeleno — jenže proti runneru
z tohohle repa padalo 17 z 19 testů.

Obecné poučení, které z toho plyne a platí i mimo tenhle refaktoring: **lokální oprava
nástroje, která se nevrátí do upstreamu, tiše ruší platnost každé přejímky opřené
o „zelené kontrakty".**
