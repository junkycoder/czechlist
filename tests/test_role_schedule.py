#!/usr/bin/env python3
"""
Test fázového rozvrhu rolí (runner.project_phase + role_for_round).

Pointa: runner přiřazuje roli kola DETERMINISTICKY (žádná náhoda) podle fáze
projektu; kadence údržbových rolí se natahuje/zkracuje s fází (mladý = častěji,
zralý = řidčeji). Eventové role (Nahlášené → Údržbář, dozrálá umbrella → Čistič)
přebíjejí periodický rozvrh.

Spuštění:  python3 tests/test_role_schedule.py
"""
import importlib.util, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("R", os.path.join(HERE, "..", "runner.py"))
R = importlib.util.module_from_spec(spec); spec.loader.exec_module(R)


def doc(round_=5, items=10, done=0, phase=None):
    meta = f"## Meta\n- round: {round_}\n- next-id: T-099\n"
    if phase:
        meta += f"- phase: {phase}\n"
    body = "\n".join(
        f"- [{'x' if i < done else ' '}] `T-{i:03d}` úkol\n  - proof: {'ok' if i < done else ''}"
        for i in range(items))
    return meta + "\n## Sekce A\n" + body + "\n\n## Deník\n"


fails = []


def eq(label, got, want):
    if got != want:
        fails.append(f"{label}: čekáno {want!r}, dostal {got!r}")


# ---- fáze ----
eq("phase round<=3", R.project_phase(doc(round_=2)), "bootstrap")
eq("phase n==0", R.project_phase(doc(round_=9, items=0)), "bootstrap")
eq("phase active", R.project_phase(doc(round_=8, items=10, done=3)), "active")
eq("phase mature", R.project_phase(doc(round_=15, items=10, done=8)), "mature")
eq("phase Meta override", R.project_phase(doc(round_=2, phase="mature")), "mature")

# ---- deterministický vzorec (bootstrap: sync á4, cistic á3, radic á6) ----
cad_b = R.PHASE_CADENCE["bootstrap"]
d = doc(round_=5, done=0)  # žádná událost
eq("boot k1 stavitel", R.role_for_round(d, 1, "bootstrap", cad_b), "stavitel")
eq("boot k3 cistic",   R.role_for_round(d, 3, "bootstrap", cad_b), "cistic")
eq("boot k4 sync",     R.role_for_round(d, 4, "bootstrap", cad_b), "synchronizator")
eq("boot k6 kolize→cistic", R.role_for_round(d, 6, "bootstrap", cad_b), "cistic")  # cistic>radic
eq("boot k12 kolize→sync",  R.role_for_round(d, 12, "bootstrap", cad_b), "synchronizator")  # sync nej

# determinismus: stejný vstup → stejný výstup
eq("determinismus", R.role_for_round(d, 8, "bootstrap", cad_b),
   R.role_for_round(d, 8, "bootstrap", cad_b))

# ---- fáze mění hustotu: mladý má víc sync než zralý ----
def count_role(phase, role, upto=24):
    cad = R.PHASE_CADENCE[phase]
    return sum(1 for k in range(1, upto + 1)
               if R.role_for_round(d, k, phase, cad) == role)

if not (count_role("bootstrap", "synchronizator") > count_role("mature", "synchronizator")):
    fails.append("hustota: bootstrap nemá víc Synchronizátora než mature")
if not (count_role("bootstrap", "cistic") > count_role("mature", "cistic")):
    fails.append("hustota: bootstrap nemá víc Čističe než mature")

# ---- eventové role přebijí rozvrh ----
reported = ("## Meta\n- round: 5\n\n## Nahlášené\n- Bug: login padá po tokenu\n\n"
            "## Sekce A\n- [ ] `T-1` x\n\n## Deník\n")
eq("Nahlášené → udrzbar", R.role_for_round(reported, 5), "udrzbar")

empty_reported = ("## Meta\n- round: 5\n\n## Nahlášené\n\n## Sekce A\n"
                  "- [ ] `T-1` x\n\n## Deník\n")
# prázdná sekce není událost → rozhoduje kadence (kolo 1 nepadne na žádnou)
eq("prázdné Nahlášené → stavitel", R.role_for_round(empty_reported, 1), "stavitel")
if any(R.role_for_round(empty_reported, k) == "udrzbar" for k in range(1, 25)):
    fails.append("prázdné Nahlášené přesto spustilo Údržbáře")

umbrella = ("## Meta\n- round: 5\n\n## Sekce A\n- [>] `T-1` velký\n  - split-into: T-2\n"
            "- [x] `T-2` část\n  - parent: T-1\n  - proof: hotovo\n\n## Deník\n")
eq("dozrálá umbrella → cistic", R.role_for_round(umbrella, 5), "cistic")

# ---- Paralelizér: rozvrh + gate „je co paralelizovat" (šířka fronty) ----
# (active: sync á8, cistic á5, radic á7, paralelizer á4 — nejhustší v active)
cad_a = R.PHASE_CADENCE["active"]

wide = doc(round_=8, items=6, done=0)          # 6 souběžně splnitelných [ ], nic neoznačeno
eq("frontier šířka", len(R.actionable_frontier(wide)), 6)
eq("worth_it na široké", R.parallel_worth_it(wide), True)
eq("active k4 wide → paralelizer", R.role_for_round(wide, 4, "active", cad_a), "paralelizer")

# gate: jediná splnitelná položka se nemá s čím míjet → role se přeskočí, kolo dělá Stavitel
narrow = doc(round_=8, items=1, done=0)
eq("worth_it na úzké", R.parallel_worth_it(narrow), False)
eq("active k4 narrow → stavitel", R.role_for_round(narrow, 4, "active", cad_a), "stavitel")

# gate: když je celá fronta už označená, není co dělat → Stavitel
marked = ("## Meta\n- round: 8\n- next-id: T-099\n\n## Sekce A\n"
          "- [ ] `T-001` a\n  - parallel-with: any (izolovaný, R8)\n  - proof:\n"
          "- [ ] `T-002` b\n  - parallel-with: T-001 (R8)\n  - proof:\n\n## Deník\n")
eq("marked_parallel čte neprázdné pole", R.marked_parallel(marked), {"T-001", "T-002"})
eq("prázdná fronta když vše označené", R.parallel_frontier(marked), [])
eq("active k4 marked → stavitel", R.role_for_round(marked, 4, "active", cad_a), "stavitel")

# napříč koly: úzká fronta NIKDY nespustí Paralelizéra; široká ho v active aspoň jednou dá
if any(R.role_for_round(narrow, k, "active", cad_a) == "paralelizer" for k in range(1, 25)):
    fails.append("úzká fronta přesto spustila Paralelizéra")
if not any(R.role_for_round(wide, k, "active", cad_a) == "paralelizer" for k in range(1, 25)):
    fails.append("široká fronta v active nikdy nespustila Paralelizéra")

# priorita: při kolizi kadence Paralelizér (poslední) NEPŘEBIJE důležitější roli
# k20 v active = násobek 5 (cistic) i 4 (paralelizer) → musí vyhrát cistic
eq("kolize k20 → cistic (ne paralelizer)", R.role_for_round(wide, 20, "active", cad_a), "cistic")

# nápověda runneru: neprázdná na široké frontě, prázdná na úzké
if not R.parallel_hint(wide):
    fails.append("parallel_hint je prázdná na široké frontě")
eq("parallel_hint prázdná na úzké frontě", R.parallel_hint(narrow), "")

# ---- Model-tier politika (model_for_role) ----
eq("Stavitel = base", R.model_for_role("stavitel"), R.MODEL_TIER["base"])
eq("Stavitel economy = cheap", R.model_for_role("stavitel", economy=True), R.MODEL_TIER["cheap"])
for r in ("cistic", "radic", "synchronizator", "udrzbar", "paralelizer"):
    eq(f"{r} = strong", R.model_for_role(r), R.MODEL_TIER["strong"])
    eq(f"{r} economy beze změny (special se neekonomizuje)",
       R.model_for_role(r, economy=True), R.MODEL_TIER["strong"])
eq("neznámá role → base fallback", R.model_for_role("epic"), R.MODEL_TIER["base"])
# konzistence: každá role runneru má tier a každý tier existuje v mapě modelů
if set(R.ROLES) - set(R.ROLE_TIER):
    fails.append("některá role v ROLES nemá tier v ROLE_TIER")
if not all(t in R.MODEL_TIER for t in R.ROLE_TIER.values()):
    fails.append("ROLE_TIER ukazuje na tier mimo MODEL_TIER")
eq("local je nejnižší tier (mimo role, per-úkol)", "local" in R.MODEL_TIER, True)

# ---- Lokální delegace (local_ok_items) ----
locdoc = ("## Meta\n- round: 3\n\n## Sekce A\n"
          "- [ ] `T-001` Přelož pl.md\n  - local-ok: ollama qwen2.5 -> diff 0, R3\n  - proof:\n"
          "- [ ] `T-002` Auth\n  - proof:\n"
          "- [ ] `T-003` Formát\n  - local-ok:\n  - proof:\n\n## Deník\n")  # prázdné local-ok se nepočítá
eq("local_ok_items bere jen neprázdné", R.local_ok_items(locdoc), {"T-001"})


if fails:
    print(f"✘ test_role_schedule: {len(fails)} selhání:")
    for f in fails:
        print(f"   - {f}")
    sys.exit(1)
print("✔ test_role_schedule: OK (fáze, deterministický vzorec, hustota dle fáze, "
      "eventové role, Paralelizér: rozvrh + gate + priorita, model-tier politika)")
