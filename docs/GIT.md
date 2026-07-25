# Git a napojení na providera (GitHub / Gitea / GitLab)

LCL má git vždy na pozadí — i kdyby jen jako ideologii (jeden verzovaný soubor).
Napojení na providera je **volitelné**, ale doporučené: dává lidem vstup přes
konvence, které už znají.

## Vstupní cesty (od nejpohodlnější)

1. **Issue → úkol.** Člověk založí Issue, kde je zvyklý. Promítne se do
   `## Nahlášené` nebo rovnou do položky, s odkazem na Issue.
2. **Přímá editace** `CHECKLIST.md`.
3. **Push do trunku** — CI (`runner.py --check`) běží **na push** (Actions), ne jako
   PR-gate; kdo edituje ručně, ověří lokálně `cz check` ještě před pushnutím.
4. **CLI `cz`** — realtime validace při editaci (viz README).

Actions pouští validaci; Artifacts mohou nést důkazy (buildy, reporty) odkazované
z `proof:`.

## Přístup agentů k providerovi

Přes `gh` (GitHub CLI), vlastní API, nebo MCP konektor. **Tokeny** si dej do
`.env.local` (v `.gitignore`, nikdy do commitu — sedí na invariant „žádný secret
v gitu"). Vzor je v `.env.local.example`.

## Obousměrně: `cz issue` (gitea / github přes API)

Vstup „Issue → úkol" je jen jeden směr. Zpátky ven umí czechlist přes
**`provider.py`** (klient bez závislostí, GitHub i Gitea jedním rozhraním) a
lidský vstup **`cz issue`**: otevřít / zavřít / znovu otevřít / aktualizovat /
**komentovat** (vč. emoji) a hlavně **odkazovat** (`#N`, `Closes #N`, trvalý
permalink na řádek kódu). Přílohy (screenshot/gif) poctivě podle providera
(Gitea přímo, GitHub přes release asset).

```bash
cz issue whoami                              # ověř token
cz issue comment 42 "Rate-limit drží." --kind oprava --where "Nastavení → Security" --closes 42
cz issue permalink runner.py:82-99           # trvalý odkaz na řádky kódu
```

**Náhled napřed:** mutující akce bez `--yes` jen ukážou, co by odešly (veřejný
komentář je citlivá operace). Styl komentářů (krátce, česky, emoji, návod „kam
kliknout", žádné patolízalství) drží `compose()`. Celý návrh a kontrakt stylu:
[`design/PROVIDER.md`](design/PROVIDER.md).

## Trunk-based, žádné PR

**Jeden trunk (`main`), žádné PR.** Vývoj je trunk-based: krátké změny se integrují
**rovnou do trunku**, žádné dlouhé feature větve, žádné „koleje" (merge commity).
Jeden přímý proud commitů — ladí to se smyčkou, která je taky lineární: jedno kolo
za druhým, každé commitne a pushne.

```bash
git config pull.rebase true          # vždy rebase, ne merge
git config merge.ff only             # jen fast-forward
```

Validace neběží jako PR-gate, ale **na push** (Actions `runner.py --check`) a lokálně
(`cz check` před commitem). Kdo pushne rozbitý soubor, dozví se to hned — ne až v PR.

### Paralelní proudy: izolovaný workspace, ne větev

Když Paralelizér označí souběžné úkoly (`parallel-with:`, SPEC §5.9) a lead pustí N
proudů, **nezakládají se PR ani dlouhé větve**. Každý proud běží v **izolovaném
workspace** (git worktree) — vlastní pracovní adresář, aby si proudy nešahaly na
neverzované soubory, běhové artefakty ani lokální DB (viz `design/DB.md`). Hotový proud
se **fast-forwardem** slije do trunku (čísla kol rozdává lead z jednoho místa, per-item
zámky drží proudy od sebe — SPEC §7). Trunk zůstává jeden; izolace je jen v pracovním
prostoru, ne v historii.

**Co do gitu nepatří** (izolace workspace): lokální DB (odvozený cache, rebuildovatelný
— `design/DB.md`), běhové artefakty, `.env.local`, neverzovaný experimentální kód.
Všechno v `.gitignore`; trunk nese jen zdroj pravdy (`CHECKLIST.md` + `.log` + kód).

## Sidecar log

Strojový log není v `CHECKLIST.md`, ale vedle něj v `CHECKLIST.md.log`
(append-only, píše runner). **Commituje se** spolu s checklistem — je součást
lineární historie.
