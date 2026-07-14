# Git a napojení na providera (GitHub / Gitea / GitLab)

LCL má git vždy na pozadí — i kdyby jen jako ideologii (jeden verzovaný soubor).
Napojení na providera je **volitelné**, ale doporučené: dává lidem vstup přes
konvence, které už znají.

## Vstupní cesty (od nejpohodlnější)

1. **Issue → úkol.** Člověk založí Issue, kde je zvyklý. Promítne se do
   `## Nahlášené` nebo rovnou do položky, s odkazem na Issue.
2. **Přímá editace** `CHECKLIST.md`.
3. **Pull Request** na soubor — CI (`runner.py --check`) ho testuje proti formátu
   a konvencím; PR neprojde, dokud validace nesedí.
4. **CLI `cz`** — realtime validace při editaci (viz README).

Actions pouští validaci; Artifacts mohou nést důkazy (buildy, reporty) odkazované
z `proof:`.

## Přístup agentů k providerovi

Přes `gh` (GitHub CLI), vlastní API, nebo MCP konektor. **Tokeny** si dej do
`.env.local` (v `.gitignore`, nikdy do commitu — sedí na invariant „žádný secret
v gitu"). Vzor je v `.env.local.example`.

## Lineární historie — pravidlo

Žádné „koleje" (merge commity), žádné souběžné větve nad jedním souborem.
Používá se **rebase, squash, fast-forward** — jeden přímý proud commitů. Ladí to
se smyčkou, která je taky lineární: jedno kolo za druhým.

```bash
git config pull.rebase true          # vždy rebase, ne merge
git config merge.ff only             # jen fast-forward
# PR mergovat přes „Rebase and merge" nebo „Squash and merge", NE „Create a merge commit"
```

## Sidecar log

Strojový log není v `CHECKLIST.md`, ale vedle něj v `CHECKLIST.md.log`
(append-only, píše runner). **Commituje se** spolu s checklistem — je součást
lineární historie.
