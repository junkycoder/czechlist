#!/usr/bin/env python3
"""
DEMO: LCL prověří sám sebe naostro. Projekt = krmítko „Mňauzilla 3000".
Přes SKUTEČNÝ runner.py. Strojový Log je v sidecar `*.log`, v souboru jen ## Deník.

  R1 slabý (naoko) důkaz
  R2 ratchet: audit ho reopenuje, agent to vezme za své + notes
  R3 dokončení dalšího úkolu + POVÝŠENÍ invariantu
  R4 [!] blok (lab), + [Q] otázka a [D] spor (čokoláda!)
  → není splnitelný [ ] úkol → runner sám FAIL-FAST zastaví (deadlock)
"""
import copy, importlib.util, os
HERE = os.path.dirname(os.path.abspath(__file__))
_runner = os.path.join(HERE, "..", "runner.py")
if not os.path.exists(_runner):
    _runner = os.path.join(HERE, "04_runner.py")
spec = importlib.util.spec_from_file_location("R", _runner)
R = importlib.util.module_from_spec(spec); spec.loader.exec_module(R)

def render_item(it):
    L = [f"- [{it['state']}] `{it['id']}` {it['name']}"]
    if it.get("why"):  L.append(f"  - why: {it['why']}")
    L.append(f"  - depends-on: {it.get('deps') or '—'}")
    if it["state"] == "x": L.append(f"  - proof: {it['proof']}")
    if it["state"] == "!": L.append(f"  - blocker: {it['blocker']}")
    if it["state"] == "Q":
        L.append("  - questions:")
        for q in it["questions"]: L.append(f"    - {q}")
    if it["state"] == "D": L.append(f"  - dispute: {it['dispute']}")
    if it.get("notes"):  L.append(f"  - notes: {it['notes']}")
    return "\n".join(L)

def render(st):
    o = ["<!-- lcl:v1 -->", "# Krmítko Mňauzilla 3000", "",
         "## Meta", "- lang: cs", "- version: 0.1.0", f"- round: {st['round']}",
         f"- next-id: {st['next_id']}", "- lock: none", ""]
    for s in st["sections"]:
        o += [f"## {s['title']}", f"> **Popis:** {s['popis']}",
              "> **Invarianty (neověřovat, platí trvale):**"]
        o += [f"> - {i}" for i in s["invariants"]] if s["invariants"] else ["> - _(zatím žádné)_"]
        o.append("")
        for it in s["items"]:
            o.append(render_item(it)); o.append("")
    o += ["## Deník"] + st["diary"]
    return "\n".join(o) + "\n"

state = {
  "round": 0, "next_id": "T-004",
  "sections": [
    {"title": "Firmware — dávkování", "popis": "ESP32 řídí šnekový dávkovač.",
     "invariants": [], "items": [
        {"state":" ","id":"T-001","name":"Odměř dávku 15 g ±1 g","why":"nesmí přežrat","deps":""},
        {"state":" ","id":"T-002","name":"Rozvrh: krmit 8:00 a 18:00","why":"pravidelnost","deps":"T-001"},
     ]},
    {"title": "Deska (HW) — motor", "popis": "DC motor + koncový spínač.",
     "invariants": [], "items": [
        {"state":" ","id":"T-003","name":"Motor se zastaví do 3 s","why":"bezpečnost packy","deps":""},
     ]},
  ],
  "diary": ["Člověk Daniel Fakan Hromada: založeno, dávkování je priorita."],
}

def item(st, id_):
    for s in st["sections"]:
        for it in s["items"]:
            if it["id"] == id_: return it
def add_item(st, i, it): st["sections"][i]["items"].append(it)

def r1(_):
    state["round"] = 1
    t = item(state,"T-001"); t["state"]="x"; t["proof"]="ručně zvážil 1 dávku, cca 15 g"
    state["diary"].append("Agent #007 Opus 4.8 Claude: dávkování prý hotové (jen ruční vážení).")
    return render(state)

def r2(_):
    state["round"] = 2
    t = item(state,"T-001"); t["state"]="x"
    t["proof"]="`pytest fw/dose/test_dose.py` → 6 passed; 20 dávek = 15.0±0.6 g"
    t["notes"]="1 ruční vzorek není důkaz. Kalibrace: 1 otáčka = 5 g. Pro T-002 volej dose() přes await."
    state["diary"].append("Agent #012 Sonnet 5 Claude: reopen T-001 — 1 vzorek není důkaz. Doložil pořádně.")
    return render(state)

def r3(_):
    state["round"] = 3
    t = item(state,"T-002"); t["state"]="x"
    t["proof"]="`pytest test_schedule.py` → 3 passed; cron 8:00/18:00 v simulaci"
    state["sections"][0]["invariants"].append(
        "INV-1 · Dávkování má regresní test (test_dose.py), hlídá CI. (R3, důkaz T-001)")
    state["diary"].append("Agent #007 Opus 4.8 Claude: rozvrh hotový, povýšil jsem INV-1.")
    return render(state)

def r4(_):
    state["round"] = 4; state["next_id"] = "T-006"
    t = item(state,"T-003"); t["state"]="!"
    t["blocker"]="potřebuje osciloskop + lab; termín 14.7."
    add_item(state, 0, {"state":"Q","id":"T-004","name":"Denní limit dávek?","deps":"",
        "questions":["Q1: kolik dávek/den max?","Q2: reset o půlnoci, nebo klouzavé okno?"]})
    add_item(state, 0, {"state":"D","id":"T-005","name":"Krmit čokoládou (přání strejdy)","deps":"",
        "dispute":"čokoláda je pro kočky toxická (theobromin). Návrh: kuřecí granule."})
    state["diary"].append("Agent #007 Opus 4.8 Claude: T-003 čeká na lab; strejdovu čokoládu jsem zamítl [D].")
    return render(state)

SCRIPT = [r1, r2, r3, r4]; _step = {"i": 0}
def scripted_agent(_prompt):
    i = _step["i"]
    if i >= len(SCRIPT): raise RuntimeError("agent volán víc, než měl!")
    _step["i"] += 1
    return SCRIPT[i](None)

PATH = os.path.join(HERE, "demo_krmitko_CHECKLIST.md")
if os.path.exists(R.log_path_for(PATH)):
    try: os.remove(R.log_path_for(PATH))
    except OSError: pass
R.atomic_write(PATH, render(state))
print("=== START (round 0) — 3 úkoly ===\n")
R.loop(PATH, scripted_agent, max_rounds=10, guard=R.LoopGuard(stall=2, max_reopens=2, qd_patience=2))
print("\n=== agent zavolán %dx (dál runner odmítl) ===" % _step["i"])
print("\n=== SIDECAR LOG (mimo checklist) ===\n" + R.read_log(PATH))
