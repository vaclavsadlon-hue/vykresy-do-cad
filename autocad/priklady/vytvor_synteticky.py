"""Model výkresu syntetického domu z tests/make_synthetic.py (stejné rozměry), osa y nahoru.

python autocad/priklady/vytvor_synteticky.py  → autocad/priklady/synteticky_model.json
"""
import json
import os

W, H, E = 12450, 9450, 450
c = E / 2          # osa obvodové zdi


def Y(y_down):
    return H - y_down


model = {
    "format": "vykresy-acad", "verze": 1,
    "nazev": "Půdorys 1.NP", "druh": "pudorys", "meritko": 100, "list": {"format": "A3"},
    "razitko": {"akce": "Rodinný dům (syntetický test)", "vykres": "Půdorys 1.NP", "datum": "2026-12-10", "cislo": "D.1.1-01"},
    "zdi": [
        {"id": "Z1", "osa": [[c, Y(c)], [W - c, Y(c)]], "tloustka": E, "material": "cihla", "nosna": True},
        {"id": "Z2", "osa": [[c, c], [W - c, c]], "tloustka": E, "material": "cihla", "nosna": True},
        {"id": "Z3", "osa": [[c, c], [c, H - c]], "tloustka": E, "material": "cihla", "nosna": True},
        {"id": "Z4", "osa": [[W - c, c], [W - c, H - c]], "tloustka": E, "material": "cihla", "nosna": True},
        {"id": "Z5", "osa": [[5550, c], [5550, H - c]], "tloustka": 300, "material": "cihla", "nosna": True},
        {"id": "P1", "osa": [[5550, Y(4575)], [W - c, Y(4575)]], "tloustka": 150, "material": "cihla", "nosna": False},
        {"id": "P2", "osa": [[c, Y(6075)], [5550, Y(6075)]], "tloustka": 150, "material": "cihla", "nosna": False},
    ],
    "otvory": [
        {"id": "O1", "druh": "okno", "zed": "Z1", "od": 1500 - c, "sirka": 1200, "vyska": 1500, "parapet": 900, "popis": "120/150"},
        {"id": "O2", "druh": "okno", "zed": "Z1", "od": 7500 - c, "sirka": 1800, "vyska": 1500, "parapet": 900, "popis": "180/150"},
        {"id": "O3", "druh": "okno", "zed": "Z2", "od": 2000 - c, "sirka": 1200, "vyska": 1500, "parapet": 900, "popis": "120/150"},
        {"id": "O4", "druh": "okno", "zed": "Z2", "od": 8000 - c, "sirka": 1200, "vyska": 1500, "parapet": 900, "popis": "120/150"},
        {"id": "O5", "druh": "okno", "zed": "Z3", "od": Y(3700) - c, "sirka": 1200, "vyska": 1500, "parapet": 900, "popis": "120/150"},
        {"id": "O6", "druh": "okno", "zed": "Z4", "od": Y(7200) - c, "sirka": 1200, "vyska": 1500, "parapet": 900, "popis": "120/150"},
        {"id": "D1", "druh": "dvere", "zed": "Z5", "od": Y(2400) - c, "sirka": 900, "vyska": 1970, "popis": "90/197", "pant": "do", "strana": "vpravo"},
        {"id": "D2", "druh": "dvere", "zed": "P1", "od": 9800 - 5550, "sirka": 800, "vyska": 1970, "popis": "80/197", "pant": "od", "strana": "vpravo"},
        {"id": "D3", "druh": "dvere", "zed": "P2", "od": 3500 - c, "sirka": 800, "vyska": 1970, "popis": "80/197", "pant": "od", "strana": "vpravo"},
    ],
    "koty": [
        {"smer": "h", "cara": H + 2000, "body": [[0, H], [W, H]]},
        {"smer": "h", "cara": H + 1200, "body": [[x, H] for x in (0, 1500, 2700, 7500, 9300, W)]},
        {"smer": "h", "cara": -1200, "body": [[x, 0] for x in (0, 2000, 3200, 8000, 9200, W)]},
        {"smer": "v", "cara": -2000, "body": [[0, H], [0, 0]]},
        {"smer": "v", "cara": -1200, "body": [[0, Y(y)] for y in (0, 2500, 3700, H)]},
        {"smer": "v", "cara": W + 1200, "body": [[W, H], [W - E, Y(4500)], [W - E, Y(4650)], [W, Y(6000)], [W, Y(7200)], [W, 0]]},
    ],
    "mistnosti": [
        {"cislo": "101", "nazev": "Obývací pokoj", "plocha": 27.47, "podlaha": "parkety", "p": [2900, Y(3000)]},
        {"cislo": "102", "nazev": "Pokoj", "plocha": 14.11, "podlaha": "parkety", "p": [2900, Y(7500)]},
        {"cislo": "103", "nazev": "Kuchyň", "plocha": 25.52, "podlaha": "dlažba", "p": [8800, Y(2400)]},
        {"cislo": "104", "nazev": "Ložnice", "plocha": 27.41, "podlaha": "koberec", "p": [8800, Y(6800)]},
    ],
    "osy": [
        {"oznaceni": "B", "p1": [5550, -2600], "p2": [5550, H + 2600], "znacka": "p2"},
    ],
    "texty": [
        {"text": "PŮDORYS 1.NP", "p": [W / 2, -3200], "vyska": 5.0},
    ],
    "nejista": [
        {"p": [W + 1200, Y(5325)], "co": "kóta 135", "poznamka": "pod skvrnou, ověřit na papíře"},
    ],
}

if __name__ == "__main__":
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "synteticky_model.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(model, f, ensure_ascii=False, indent=1)
    print(out)
