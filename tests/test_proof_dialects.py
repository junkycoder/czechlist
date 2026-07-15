#!/usr/bin/env python3
"""
Test rozšířené definice důkazu ve validaci (runner._item_field_errors).

Pointa: strikce si NECHÁVÁ svou strikci — [x] pořád MUSÍ mít důkaz — ale důkaz
smí žít i v gitu (commit-hash) a otázky smí být číslované. Tak vyrostlý projekt
(např. mblue) sbaluje hotové [x] do <details> s commit ref místo `proof:` pole,
aniž by to strict check považoval za chybu. Zároveň prázdné [x] dál padá.

Spuštění:  python3 tests/test_proof_dialects.py
"""
import importlib.util, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("R", os.path.join(HERE, "..", "runner.py"))
R = importlib.util.module_from_spec(spec); spec.loader.exec_module(R)


def ok(block):
    """blok NEMÁ mít field-chybu"""
    return R._item_field_errors(block) == []


def bad(block):
    """blok MÁ mít aspoň jednu field-chybu (strikce drží)"""
    return R._item_field_errors(block) != []


CASES_OK = {
    # důkaz žije v gitu — commit-hash různých forem (sbalené [x] v <details>)
    "commit čistý":        "- [x] `T-015` migrace projde · `53dc4ff`\n",
    "commit + kontext":    "- [x] `T-041` doc srovnán · `45face3 (mblue_docs)`\n",
    "commit řetěz +":      "- [x] `T-006` doložen · `aec6010+f08ea45+d5e3905+a47c538`\n",
    # skeleton dialekt (proof: pole) dál platí
    "proof: pole":         "- [x] `T-1` hotovo\n  - proof: pytest -k rl → 3 passed\n",
    # otázky číslované i odrážkou
    "questions 1.":        "- [Q] `T-1` co\n  - questions:\n    1. jaký limit?\n    2. na IP?\n",
    "questions 1)":        "- [Q] `T-2` co\n  - questions:\n    1) jaký limit?\n",
    "questions odrážka":   "- [Q] `T-3` co\n  - questions:\n    - jaký limit?\n",
    "questions na řádku":  "- [Q] `T-4` co\n  - questions: jaký limit?\n",
}

CASES_BAD = {
    # strikce: [x] bez jakéhokoli důkazu MUSÍ padnout
    "prázdné [x]":         "- [x] `T-9` nic\n  - proof:\n",
    "[x] bez proof pole":  "- [x] `T-9` nic\n  - why: x\n",
    # ID a číslo issue NEJSOU commit-hash (nesmí projít jako důkaz)
    "jen ID + #issue":     "- [x] `T-021` (#194) něco\n  - proof:\n",
    # [Q] bez otázek dál padá
    "[Q] bez questions":   "- [Q] `T-1` co\n  - why: x\n",
}


def main():
    fails = []
    for name, blk in CASES_OK.items():
        if not ok(blk):
            fails.append(f"MĚLO PROJÍT, ale lint našel chybu: {name} → {R._item_field_errors(blk)}")
    for name, blk in CASES_BAD.items():
        if not bad(blk):
            fails.append(f"MĚLO PADNOUT (strikce!), ale prošlo: {name}")
    if fails:
        print(f"✘ test_proof_dialects: {len(fails)} selhání:")
        for f in fails:
            print(f"   - {f}")
        sys.exit(1)
    print(f"✔ test_proof_dialects: OK "
          f"({len(CASES_OK)} platných dialektů uznáno, {len(CASES_BAD)}× strikce drží)")


if __name__ == "__main__":
    main()
