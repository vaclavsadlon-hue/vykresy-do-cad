"""
Vyrobí nastroje/test_ai_300dpi.json = simulovaný výstup Claude pro testovací výkres
(tests/fake_ai.py), souřadnice v px listu při 300 DPI. Appka ho v testovacím režimu
přepočte na DPI skutečného skenu.

python nastroje/vyrob_test_ai.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tests"))
import fake_ai  # noqa: E402

gt = json.load(open(os.path.join(HERE, "..", "tests", "data", "ground_truth.json"), encoding="utf-8"))
ai = fake_ai.make(gt, 300.0)
ai["_test"] = {"dpi": 300.0, "paper_mm": gt["paper_mm"]}
with open(os.path.join(HERE, "test_ai_300dpi.json"), "w", encoding="utf-8") as f:
    json.dump(ai, f, ensure_ascii=False, indent=1)
print("ok", len(ai["walls"]), "zdí", len(ai["dimensions"]), "kót")
