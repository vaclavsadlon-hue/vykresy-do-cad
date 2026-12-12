# Jak nahrát hotové projekty, aby se z nich appka „učila“

Claude se přeučit nedá. Vaše projekty ale appce pomůžou třemi způsoby:
1. **změří, jak přesně čte**,
2. dají jí **vzorové ukázky** správného čtení,
3. naučí ji **styl vaší kanceláře** (hladiny, kóty, razítko).

Soubory zůstávají **jen na vašem počítači**. Do internetu ani do veřejného repozitáře se nic nenahrává.

## Co připravit (jeden „pár“ = jeden list)
| soubor | co to je | povinné |
|---|---|---|
| `vykres.dwg` (nebo `.dxf`) | hotový CAD výkres téhož listu od projektanta | ano |
| `sken.jpg` | fotka nebo sken ručního výkresu | ano |
| `<název>_model.json` | z appky: Export → **Stáhnout model pro AutoCAD (JSON)** | pro měření a ukázky |
| `<název>_sken.png` | z appky: Export → **Stáhnout vyčištěný sken** | pro ukázky |
| `info.json` | např. `{"meritko": 100, "druh": "pudorys"}` | ne |

## Kam to dát
Do složky `projekty-uceni` v kořeni projektu (vedle `index.html`). Každý list má vlastní podsložku:

```
projekty-uceni/
  01_RD-Novak_pudorys-1NP/
    vykres.dwg
    sken.jpg
    RD-Novak_model.json
    RD-Novak_sken.png
  02_RD-Novak_rez-A/
    ...
```
Názvy složek pište bez diakritiky a mezer. Pořadové číslo na začátku pomáhá s přehledem.

## Kolik projektů
- **Začít:** stačí 3–5 párů. Hned uvidíte čísla přesnosti.
- **Dobře:** 10–20 párů různých druhů (půdorysy, řezy, základy, krov), různých let a autorů.
- **Styl kanceláře:** 3–5 DWG nakreslených podle vaší šablony.

## Spuštění (na PC)
```powershell
python nastroje/uceni/uceni.py vse
```
Příkaz převede DWG přes AutoCAD bez okna, změří přesnost, vytáhne styl a vybere ukázky. Výsledky najdete v `projekty-uceni/_vysledky/` (přesnost a historie) a v `projekty-uceni/_knihovna/` (styl, ukázky, slovník).

Ukázky si prohlédněte (`_knihovna/fewshot/*_nahled.jpg`). Teprve pak je schvalte:
```powershell
python nastroje/uceni/uceni.py fewshot --schvalit 01_RD-Novak_pudorys-1NP__1
```

## Soukromí a cena
- Projekty jsou v `.gitignore` a nikdy se necommitují.
- Nástroje nevolají placené API.
- Ukázky se v appce použijí, až se zapnou s API klíčem. Odhad: nejdetailnější čtení A3 zdraží asi o 3 % (≈ 5 Kč za list).
