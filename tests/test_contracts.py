#!/usr/bin/env python3
"""Kontrakty referenčního nasazení (mBlue), puštěné nad TÍMHLE repem.

    python3 tests/test_contracts.py

PROČ TAKHLE: `test/czechlist/test_umbrella.py` (29) a `test_umbrella_next.py` (19)
jsou soubory mBlue, zrcadlené sem **bajtově shodně**. Nesmí se v nich měnit ani řádek —
když je změna nástroje nutí měnit, je to nález, ne úprava testu (zadání v0.9.0). Proto
se sem nekopírují upravené, ale tak jak jsou, a **do stejné hloubky cesty**: obojí si
počítá `ROOT` jako tři adresáře nad sebou, takže `test/czechlist/` musí zůstat
`test/czechlist/`, jinak by si načetly cizí `runner.py`.

Ověření shody s upstreamem kontraktu:

    diff -r ../mblue/test/czechlist test/czechlist   # musí být prázdný

Tenhle soubor je jen spouštěč. Dělá jedinou věc navíc: `TestRealProject` (2 testy)
čte živý `CHECKLIST.md` projektu, který czechlist řídí — v repu samotného nástroje
žádný takový není, takže se ty dva přeskočí. V mBlue běží dál a jsou tam smysluplné.
"""
import importlib.machinery
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTRACT_DIR = os.path.join(ROOT, "test", "czechlist")

# Testy vázané na živý checklist řízeného projektu, ne na nástroj. Přeskakují se jen
# tehdy, když tu žádný živý checklist není — v mBlue se pouštějí normálně.
ENV_BOUND = {"TestRealProject"}


def _load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    loader.exec_module(mod)
    return mod


def load_tests(loader, standard_tests, pattern):    # noqa: ARG001 (unittest protokol)
    has_live_checklist = os.path.exists(os.path.join(ROOT, "CHECKLIST.md"))
    suite = unittest.TestSuite()
    skipped = []
    for fn in sorted(os.listdir(CONTRACT_DIR)):
        if not fn.startswith("test_") or not fn.endswith(".py"):
            continue
        mod = _load(f"contract_{fn[:-3]}", os.path.join(CONTRACT_DIR, fn))
        for case in loader.loadTestsFromModule(mod):
            for test in case:
                if type(test).__name__ in ENV_BOUND and not has_live_checklist:
                    skipped.append(test.id().split(".", 1)[-1])
                    continue
                suite.addTest(test)
    # Vynechaný test se MUSÍ ozvat. Tři testy, které tiše nic netestují, jsou přesně
    # ten druh zelené, kvůli které kontrakty existují.
    if skipped:
        print(f"POZOR: {len(skipped)} kontraktů vynecháno — {os.path.join(ROOT, 'CHECKLIST.md')} "
              f"neexistuje, takže nemají co číst (v nasazeném projektu běží):")
        for s in skipped:
            print(f"   - {s}")
    return suite


if __name__ == "__main__":
    if not os.path.isdir(CONTRACT_DIR):
        sys.exit(f"kontrakty chybí: {CONTRACT_DIR}")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(load_tests(unittest.TestLoader(), None, None))
    sys.exit(0 if result.wasSuccessful() else 1)
