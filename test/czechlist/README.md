# Kontrakty referenčního nasazení

Tyhle soubory **nejsou testy tohohle repa**. Jsou to kontrakty projektu, který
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

**Ne přímo.** Přímé spuštění (`python3 test/czechlist/test_umbrella.py`) skončí chybami
`FileNotFoundError` — testy vázané na prostředí čtou `<ROOT>/CHECKLIST.md`, tedy živý
checklist řízeného projektu. Repo samotného nástroje žádný nemá.

Není to regrese a není to ani v pořádku: **testy, které v tomhle repu nikdy nic
netestují, jsou přesně ten druh tiché zelené, kvůli kterému kontrakty existují.**
Spouštěč `tests/test_contracts.py` je proto vynechá jen tehdy, když `<ROOT>/CHECKLIST.md`
opravdu není, a **vyjmenuje** je. V nasazeném projektu běží normálně a jsou tam smysluplné.

Poznávají se dvojím způsobem, protože mBlue je značí dvojím způsobem: celá třída
`TestRealProject`, nebo jednotlivý test s prefixem `test_real_project_*` v jinak
nástrojové třídě (`TestBlockedUmbrellaIsNotInTheFrontier`). Druhý případ přibyl s R-10
a spouštěč, který uměl jen ten první, na něm spadl.

| kde | co běží |
|---|---|
| repo nástroje (bez `CHECKLIST.md`) | 169 testů, 9 přeskočených s důvodem |
| nasazený projekt | 178 testů |

## Proč je to takhle

Referenční nasazení jelo do 31. 7. 2026 na v0.8.0 **plus lokální patch** (`5840ead`,
T-322: deštníky `[>↑]` v pořadí práce), který se nikdy nevrátil do upstreamu.
`test_umbrella_next.py` byl psaný proti němu a hlásil zeleno — jenže proti runneru
z tohohle repa padalo 17 z 19 testů.

Obecné poučení, které z toho plyne a platí i mimo tenhle refaktoring: **lokální oprava
nástroje, která se nevrátí do upstreamu, tiše ruší platnost každé přejímky opřené
o „zelené kontrakty".**

**A stalo se to hned znovu.** Mezi v0.9.4 a v0.11.0 nasbíralo referenční nasazení
**13 commitů** na nástroji, které tu nebyly — celé R-10 (regál), `cz next --batch` do
subchecklistů, bajtový strop na pole, tři nové kontroly v `cz doctor` a tři z pěti
souborů v téhle složce. Upstream o nich nevěděl a `cz update` je do jiných projektů
nikdy nedoručil. Zrcadlení kontraktů samo o sobě drift nezastaví; **zastaví ho jedině
to, že se sem oprava vrátí.**
