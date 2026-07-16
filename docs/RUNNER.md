# Runner — algoritmus smyčky

Runner je tenká orchestrace okolo souboru. Nemá vlastní paměť; jediný stav je
v `CHECKLIST.md` a v gitu. Jedno spuštění = jedno kolo = jeden agent.

## Kontrakt runneru

```
loop(checklist_path, call_agent, max_rounds):
  opakuj max_rounds-krát:
    text        = read(checklist_path)
    if all_done(text): stop("hotovo")           # žádná [ ] / [~] / [!]
    reclaim_stale_locks(text)                    # claim starší než 30 min
    prompt      = build_prompt(text)             # viz AGENT_PROMPT.md
    new_text    = call_agent(prompt)             # <-- jediné místo závislé na modelu
    validate(new_text)                           # invarianty formátu, viz níže
    atomic_write(checklist_path, new_text)       # temp + rename
    git_commit(checklist_path, round_no)         # druhá vrstva historie
```

`call_agent` je jediný bod závislý na konkrétním modelu/nástroji. Cokoli, co
dostane text a vrátí upravený text, funguje: API model, lokální LLM, CLI agent,
nebo dokonce člověk. Tím je runner univerzální.

## Validace po kole (tvrdá pravidla)

Runner odmítne zápis (a kolo zopakuje / eskaluje na člověka), když:

1. položka `[x]` má prázdný `proof:` — porušení zlatého pravidla,
2. `[?]` nemá `verify:`, `[!]` nemá `blocker:`, `[Q]` nemá `questions:`,
   `[D]` nemá `dispute:`,
3. změnilo se ID existující položky (ID jsou neměnná),
4. ubyl řádek z `## Log` (log je append-only),
5. `round` se nezvýšil o 1, nebo `lock` zůstal viset na dokončené položce,
6. povýšený invariant nemá stopu (kolo + odkaz na důkaz).

Tyto kontroly drží soubor konzistentní i když agent udělá chybu — špatné kolo se
prostě neuloží.

## Výběr úkolu (deterministicky)

Ber první položku v pořadí souboru, která je `[ ]` a všechna její `depends-on`
jsou `[x]`. Pořadí v souboru = priorita. Když nic nevyhovuje kvůli závislostem,
agent to zaloguje jako `[!] blocker: čeká na <ID>` u nejbližší blokované položky.

## Audit předchozí práce

Před výběrem nového úkolu agent najde poslední `[x]` (podle logu) a přezkoumá
její `proof`: existuje odkazovaný soubor/artefakt? projde uvedený příkaz znovu?
Když ne → `[ ]` nebo `[?]`, zaloguj `audit <ID> REOPEN` a oprav to přednostně.

## Role a fázový rozvrh

Runner přiřazuje každému kolu **roli** deterministicky (žádná náhoda) — vzorec je
předpověditelný a natahuje/zkracuje se podle **fáze projektu**:

- **Stavitel** — default; posouvá jednu feature dle 6 kroků. Rozbíječ je jeho
  reaktivní klobouk (velký úkol → `[>]`).
- **Čistič / Řadič** — periodická údržba obsahu / pořadí (konsolidace, §5.4–5.5).
- **Synchronizátor** — periodicky drží checklist v souladu s codebase (§5.7).
- **Údržbář** — eventově: když je něco v `## Nahlášené` nebo po velkém časovém skoku.

Fáze (`bootstrap` / `active` / `mature`) se odvodí z `round`, počtu položek a poměru
hotových; každá má vlastní kadenci (mladý projekt = častější sync/úklid, zralý = řidší).
Přepíšeš ji `--phase`, nebo polem `- phase:` v Meta. `--consolidate-every N` je override
kadence Čističe. Eventové role (Údržbář, Čistič nad dozrálou umbrellou) přebíjejí rozvrh.
Runner sám zůstává hloupý: vloží roli do promptu (viz `build_prompt`), práci dělá agent.

## Konec smyčky — fail fast, fail cheap

Stopka se vyhodnocuje **na začátku kola, ještě před voláním agenta** — když nemá
smysl pokračovat, smyčka skončí bez utracení jediného tokenu. `LoopGuard.check()`
zastaví, jakmile platí kterékoli:

| podmínka | proč | výsledek |
|----------|------|----------|
| **hotovo** | žádné otevřené položky | ✔ úspěch |
| **deadlock** | žádný splnitelný `[ ]` (vše `[!]`/`[Q]`/`[D]`/`[~]`/`[?]`) | ⛔ hned na člověka |
| **stagnace** | `--stall` kol beze změny stavů | ⛔ smyčka se točí naprázdno |
| **thrash** | položka reopenutá víc než `--max-reopens`× | ⛔ ping-pong, potřeba člověk |
| **stará otázka/spor** | `[Q]`/`[D]` nezodpovězená víc než `--qd-patience` kol | ⛔ eskalace na člověka |
| **rozpočet** | dosažen `--rounds` | ⛔ tvrdý strop |
| **nevalidní kolo** | agent vrátil nekonzistentní soubor | ⛔ zásah člověka |

Filozofie: raději zastavit brzo a levně a vrátit řízení člověku, než spálit kola
na něčem, co se stejně nevyřeší samo. Deadlock a stagnace jsou nejlevnější — nic
se nevolá, jen se přečte soubor.

Výchozí prahy jsou schválně nízké (2). Zvedni je u pomalu konvergujících úkolů,
sniž je, když chceš tvrdší fail-fast.
