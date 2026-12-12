# 36 – Učení z hotových projektů (session *uceni-z-projektu*)

## Cíl
Odpovědět na otázku uživatele, zda pomůže nahrát hotové projekty, a postavit k tomu funkční nástroje.

## Odpověď a doporučení
- **Fine-tuning:** přehled modelů Anthropic (platform.claude.com, ověřeno 2026-12-12) ho pro současné modely, včetně `claude-opus-5-5`, neuvádí. „Učení“ tedy znamená měření, ukázky v promptu a šablony.
- **Doporučené pořadí:**
  1. **(e) + (a) Regresní měření na párech** sken + DWG. Bez čísel nejde poznat, zda změna pomáhá. Přínos má už 3–5 párů, dobrá čísla dává 10–20.
  2. **(c) Styl kanceláře** (3–5 DWG) → šablona pro balík M. Projektant hned uvidí výstup ve „svých“ hladinách.
  3. **(b) Few-shot ukázky:** 3–4 schválené výřezy. Zapnout až po ostrém čtení (balík A) a změřit na regresi (bod 1), zda pomáhají.
  4. **(d) Slovník zkratek:** kandidáti z textů projektů. Do veřejného know-how dávat jen obecné zkratky.
- **Cena few-shot** (Opus 5.5, cache): 3 ukázky ≈ 6,3 tis. tokenů obrázků + 4,3 tis. tokenů odpovědí. Odhad appky pro nejdetailnější čtení A3: 7,61 $ → 7,84 $ (+3,0 %).
- **Soukromí:** knihovna `projekty-uceni/` je v `.gitignore`. Lze ji dát i do soukromého bucketu Supabase (RLS podle `user_id`), to zatím nehotové.

## Řešení (soubory)
- `nastroje/uceni/uceni.py`: příkazová řádka s příkazy `synteticky`, `import`, `porovnej`, `regrese`, `styl`, `slovnik`, `fewshot` (`--schvalit`, `--balik`) a `vse`.
- `dwg.py`: převod DWG ↔ DXF přes `accoreconsole` (`autocad/vykresy_acad/accore.py`), DXFOUT 2018. Jeden převod trvá 2,7–3,0 s.
- `pravda.py`: z DXF vytěží pravdu ve formátu `vykresy-model`:
  - zdi z dvojic líců (párování střídáním vnitřek/venek, se šrafou bod ve šrafě), slučování přes otvory a T-styky, L-rohy;
  - otvory z bloků (jinak ze shluků čar), přichycené na zeď;
  - kóty DIMENSION (změřená délka i text, přepsaný text se označí);
  - texty a atributy, víceřádkový MTEXT po řádcích, místnosti z atributů, značky, výšky, osy;
  - razítko z rozvržení a role hladin.

  Pomocné a netisknuté hladiny se vynechají. Když názvy hladin nesedí, role určí `mapovani.json`.
- `porovnej.py`: posun najde hlasováním (kóty podle hodnot, zdi podle tlouštěk). Pak počítá skóre: kóty (místo + hodnota), zdi (pokrytí délky, tloušťky, chyba osy), otvory, texty a razítko. Celkové skóre je 0,4 kóty + 0,3 zdi + 0,15 otvory + 0,15 texty.
- `styl.py`: hladiny, kótovací a textové styly, bloky, razítko a rozvržení. Navrhne mapování hladin appky na hladiny kanceláře. `merge()` sloučí styl z více výkresů do šablony.
- `fewshot.py`: převod pravda → px skenu (posun + `px_affine`). Hladově vybírá výřezy podle obsahu a podle chyb appky. Vzorová odpověď je ve schématu `js/ai.js` a kóty píše jako na papíře (cm: 31⁵). Ukázky mají náhledy, schvalují se, z nich vzniká balík.
- `slovnik.py`: kandidáti zkratek porovnaní se slovníkem `docs/knowhow/cteni/02_…`.
- `synteticky.py`: náhradní projekt ze `tests/data`. CAD ve stylu kanceláře (hladiny A-*, KANC_100, bloky s atributy, razítko) → DWG → zpět. Čtení appky = `fake_ai` + jádro.
- `js/ai.js`: few-shot za přepínačem `cfg.fewshot === true` a `AI.setFewshot(balík)`:
  - ukázky jdou jako dvojice user/assistant, zarážka cache je na poslední ukázce;
  - přehled listu a kontrola úplnosti ukázky nedostávají;
  - `estimate` ukázky započítá;
  - bez zapnutí je požadavek bajt po bajtu stejný jako dřív. UI přepínač zatím chybí.
- `.gitignore`: přidán `projekty-uceni/`. Návod pro uživatele: `docs/NAHRANI_PROJEKTU.md`.

## Naměřené výsledky
- `nastroje/uceni/test_uceni.py`: **18/18 OK**.
  - Pravda z DWG→DXF se shoduje s `ground_truth.json` přesně: 7/7 zdí (obdélníky v mm), 20/20 kót, 9/9 otvorů, 4/4 místností, razítko.
  - Porovnání: kóty 19/20, jediná chyba je záměrně špatně přečtená 315 → 345. Zdi 100 % (tloušťky 100 %, chyba osy medián 1 mm, max 13 mm), otvory 9/9, texty 27/27, celkem 98,0 %.
  - DXF appky jako jiný styl kanceláře: kóty, zdi i otvory 100 %, texty 90,9 % (legenda a kontrolní značky appky nejsou čtení).
  - Few-shot: vybraný výřez obsahuje místo chyby (kóta 315 pod skvrnou).
- Výkon: výkres 25× větší (175 zdí, 675 textů) se vytěží za 0,9 s.
- Prohlížeč (bez API):
  - `nastroje/test_fewshot.html`: všechny kontroly OK s balíkem (3 ukázky, 82 prvků prošlo schématem beze změny) i s vestavěným balíkem;
  - `test_uspora.html`: 28/28;
  - `test_odolnost.html`: 63/63.

## Omezení a slepé uličky
- Zdi se hledají jen vodorovné a svislé, šikmé čáry se jen počítají (`sikme_cary_zdi`).
- Pozice textů z CAD se od papíru liší o pár mm (atributy). Few-shot ukázky proto musí schválit člověk.
- Few-shot vyžaduje „vyčištěný sken“ z appky, protože souřadnice musí patřit k modelu (`sheet.px`).
- Skutečný projekt ani model skutečného výkresu (`IMG_3255_model.json`) na disku nebyl. Ověřeno je to jen na syntetice.

## Pro hlavní session (sloučit)
- **README:** řádek 36.
- **ROZHODNUTI:** fine-tuning není → měření + ukázky + šablona. Projekty jen lokálně (`projekty-uceni/` v `.gitignore`).
- **DALSI_PRACE:**
  - čeká na projekty uživatele podle `docs/NAHRANI_PROJEKTU.md`;
  - po balíku A zapnout few-shot v UI a změřit regresí;
  - balík M může číst `_knihovna/styl_kancelare.json`.
- Při testování jsem dočasně přidal do `.claude/launch.json` konfiguraci na portu 8779 a pak ji vrátil.
