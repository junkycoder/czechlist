#!/usr/bin/env python3
"""
DEMO dvou protisil: rozpad (nádech) ↕ konsolidace (výdech). Přes SKUTEČNÝ runner.py.
Strojový Log NENÍ v souboru — runner ho píše do sidecar `*.log`; v souboru je jen ## Deník.

  R1 rozbíječ: T-001 je moc velký → [>] + děti T-002, T-003
  R2 dokončí dítě T-002 (proof)
  R3 dokončí dítě T-003 (proof)
  R4 čistič: podstrom dozrál → rodič [x] s INTEGRAČNÍM důkazem, děti do ## Archiv
  → hotovo → runner sám úspěšně končí
"""
import importlib.util, os
HERE = os.path.dirname(os.path.abspath(__file__))
_runner = os.path.join(HERE, "..", "runner.py")
if not os.path.exists(_runner):
    _runner = os.path.join(HERE, "04_runner.py")  # fallback ve výchozím výstupu
spec = importlib.util.spec_from_file_location("R", _runner)
R = importlib.util.module_from_spec(spec); spec.loader.exec_module(R)

def doc(round_, next_id, active, archiv, diary):
    o = ["<!-- lcl:v1 -->", "# Strom demo", "", "## Meta",
         f"- lang: cs", f"- version: 0.1.0", f"- round: {round_}",
         f"- next-id: {next_id}", "- lock: none", "",
         "## API — omezení", "> **Popis:** ochrana API.", ""]
    o += active + ["", "## Archiv"] + (archiv or ["<!-- prázdno -->"]) + ["", "## Deník"] + diary
    return "\n".join(o) + "\n"

S = {"i": 0}
D0 = ["Člověk Daniel Fakan Hromada: rate-limiting je priorita, dej to nahoru."]

def r1(_):  # rozbíječ
    return doc(1, "T-004",
      ["- [>] `T-001` Rate-limiting celého API\n  - why: proti zneužití\n  - split-into: T-002, T-003",
       "- [ ] `T-002` Rate-limit /login\n  - parent: T-001\n  - proof:",
       "- [ ] `T-003` Sdílený counter v Redis\n  - parent: T-001\n  - proof:"],
      None, D0 + ["Agent #007 Opus 4.8 Claude: T-001 byl moc velký, rozbil jsem ho na login + counter."])

def r2(_):
    return doc(2, "T-004",
      ["- [>] `T-001` Rate-limiting celého API\n  - why: proti zneužití\n  - split-into: T-002, T-003",
       "- [x] `T-002` Rate-limit /login\n  - parent: T-001\n  - proof: `pytest -k login_rl` → 3 passed",
       "- [ ] `T-003` Sdílený counter v Redis\n  - parent: T-001\n  - proof:"],
      None, D0 + ["Agent #007 Opus 4.8 Claude: T-001 byl moc velký, rozbil jsem ho na login + counter.",
                  "Agent #012 Sonnet 5 Claude: hotový login rate-limit."])

def r3(_):
    return doc(3, "T-004",
      ["- [>] `T-001` Rate-limiting celého API\n  - why: proti zneužití\n  - split-into: T-002, T-003",
       "- [x] `T-002` Rate-limit /login\n  - parent: T-001\n  - proof: `pytest -k login_rl` → 3 passed",
       "- [x] `T-003` Sdílený counter v Redis\n  - parent: T-001\n  - proof: `pytest -k redis_ctr` → 4 passed"],
      None, D0 + ["Agent #007 Opus 4.8 Claude: T-001 byl moc velký, rozbil jsem ho na login + counter.",
                  "Agent #012 Sonnet 5 Claude: hotový login rate-limit.",
                  "Agent #012 Sonnet 5 Claude: counter v Redis hotový."])

def r4(_):  # čistič — sbal podstrom s INTEGRAČNÍM důkazem
    return doc(4, "T-004",
      ["- [x] `T-001` Rate-limiting celého API\n  - why: proti zneužití\n  - proof: děti T-002,T-003 [x] + `pytest -k e2e_ratelimit` → 5 passed (integrace celku)"],
      ["- [-] `T-002` Rate-limit /login\n  - reason: rolled up into T-001",
       "- [-] `T-003` Sdílený counter v Redis\n  - reason: rolled up into T-001"],
      D0 + ["Agent #007 Opus 4.8 Claude: T-001 byl moc velký, rozbil jsem ho na login + counter.",
            "Agent #012 Sonnet 5 Claude: hotový login rate-limit.",
            "Agent #012 Sonnet 5 Claude: counter v Redis hotový.",
            "Agent #007 Opus 4.8 Claude: sbaleno — celek prošel e2e, umbrella zavřená."])

SCRIPT = [r1, r2, r3, r4]

def agent(prompt):
    i = S["i"]; S["i"] += 1
    tag = "KONSOLIDACE" if ">>> KONSOLIDAČNÍ KOLO <<<" in prompt else "normální"
    print(f"   (runner vyhlásil kolo: {tag})")
    return SCRIPT[i](None)

PATH = os.path.join(HERE, "demo_strom_CHECKLIST.md")
if os.path.exists(R.log_path_for(PATH)):
    try: os.remove(R.log_path_for(PATH))
    except OSError: pass
R.atomic_write(PATH, doc(0, "T-002",
    ["- [ ] `T-001` Rate-limiting celého API\n  - why: proti zneužití\n  - depends-on: —\n  - proof:"],
    None, D0))
print("=== START: 1 velký úkol ===")
R.loop(PATH, agent, max_rounds=10, guard=R.LoopGuard())
print("\n=== SIDECAR LOG (mimo checklist) ===")
print(R.read_log(PATH))
