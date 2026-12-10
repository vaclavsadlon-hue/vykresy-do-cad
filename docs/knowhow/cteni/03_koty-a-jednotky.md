# 03 – Kóty a jednotky

Obecná pravidla kótování (prvky kóty, řetězce, pořadí od obrazu) jsou v [`docs/pravidla-vykresu.md`](../../pravidla-vykresu.md) bod 2 a 4. Zde je to, co je potřeba pro **správné přečtení čísel**.

## 1. Jednotka délkových kót – vždy určit z výkresu
| Doba / druh | Obvyklá jednotka | Jak poznat |
|---|---|---|
| dnešní stavební i konstrukční výkresy | **mm** | celá čísla: `9630`, `300`, `1250`; tloušťky 100/125/150/300/440/450 |
| staré stavební výkresy (cca do 1980, Stavoprojekt, ručně) | často **cm s horním indexem pro mm** | `45`, `30`, `15` u zdí; `360`, `472⁵`, `31⁵`; místnost `3 60` nebo `360` |
| situace, velké rozměry | **m** s desetinnou čárkou | `12,50`, `3,60` |
| výšky | **m, 3 desetinná místa, znaménko** | `+2,800`, `−0,150`, `±0,000` |
| výkresy výztuže | mm (krytí, rozteče), délky prutů v mm nebo cm podle výpisu | výpis výztuže má hlavičku s jednotkami |

Rozhodovací vodítka (použít několik, ne jen jedno):
1. Poznámka na výkresu („kóty jsou v mm“, „rozměry v cm“, „není-li uvedeno jinak, v mm“).
2. **Tloušťky zdí**: v mm 150/300/450 (cihla) nebo 115/240/365 (moderní tvarovky); v cm 15/30/45. Čtyřmístné tloušťky jsou nesmysl.
3. **Velikost místností**: obytná místnost 2,5–6 m → v mm `2500–6000`, v cm `250–600`.
4. **Horní index** (malé číslo nahoře vpravo: `12⁵`) je spolehlivý znak cm (index = mm). V mm výkresech se nepoužívá.
5. **Desetinná čárka** u délkové kóty: v cm výkresu `31,5` = 315 mm; v m výkresu `3,15` = 3150 mm.
6. Měřítko: na listu A3 v M 1:100 je celý půdorys nejvýš ~38 × 26 m – kóta `48000` mm je možná, `480000` ne.

Převod na mm (`value_mm`): mm → beze změny; cm → ×10 (index = mm: `472⁵` = 4725); m → ×1000.

## 2. Zápis otvorů v půdorysu – POZOR na dvě čísla u otvoru
Česká zvyklost (učí se na FAST VUT i FA ČVUT, běžná i na starých výkresech):
- **nad kótovací čarou** v místě otvoru je **šířka otvoru** (je to skutečná délková kóta řetězce),
- **pod kótovací čarou** je **výška otvoru** a **v závorce výška parapetu** od podlahy: např. `1750(850)`, u dveří jen `2020` nebo `1970`, u starých `150(90)` v cm.
- Součet výška + parapet = **výška nadpraží** od podlahy; v jedné fasádě a podlaží bývá nadpraží stejné (typicky 2100–2600 mm v novém, 2100–2400 v panelácích, 2400–3000 ve starých domech s vyššími podlažími).

Důsledek pro čtení: **spodní číslo u otvoru v půdorysu NENÍ úsek řetězce** (jinak u výkresu tvaru – viz bod 3). Do `dimensions` patří jen šířka (s `chain_role` detail); výšku a parapet zapsat k otvoru (`openings.height_mm`, parapet do `note`) a do `dimensions` jen tehdy, když skutečně leží na vlastní kótovací čáře. V `value_text` šířky zapsat jen šířku. Pokud model spodní číslo vloží jako kótu, kontrola součtu řetězce selže (`1750` přidané do řetězce).

Jiné zápisy otvorů:
- Zlomkem u značky otvoru: `900/1970`, `80/197` (š/v), `O 120/150`, `1200/1500 p=850`.
- Ve výpisu oken a dveří: rozměr *š × v*, „L/P“ (levé/pravé – podle pantů při pohledu ze strany otevírání), zárubeň (ocelová, obložková), práh.
- Dveře: jmenovitá šířka křídla 600/700/800/900 (dvoukřídlé 1250, 1450, 1600) × 1970 mm; **stavební otvor** pro zárubeň je asi o 70–100 mm širší a o 30–60 mm vyšší (např. 800/1970 → otvor 870–900/2005–2020). Na výkresu může být kótován kterýkoli z nich – číslo se nepřepočítává.

## 3. Dvojí hodnota a závorky
- `1500(870)` **pod kótovací čarou u otvoru v půdorysu** = výška(parapet) – viz bod 2.
- `1500(870)`, `750(1620)` **na kótovací čáře mezi hraničními značkami** (typicky výkres tvaru, stropy, řezy) = skutečná dvojí kóta: první hodnota platí pro kresbu, v závorce jiná varianta / podlaží / zrcadlový dílec. Čti obě (`value_mm`, `value_alt_mm`) a význam zapiš do `note`. Na reálném výkresu tvaru stropu (zápis [09](../../vyvoj/2026-12-07_09_detailni-cteni-ai.md)) jsou právě takové.
- Rozhoduje poloha: číslo *na* úseku s hraničními značkami = kóta; číslo *pod* čarou v místě otvoru bez vlastních značek = údaj otvoru.
- Závorka kolem celé kóty `(3600)` = informativní / referenční kóta (neplatí pro vyrovnání, ale přepisuje se).
- Podtržená kóta nebo kóta s „~“ / „cca“ = neodpovídá měřítku / orientační – přepsat doslova a upozornit.

## 4. Řetězce a jejich součty
- Řetězec podrobných kót (otvory a pilíře) + řetězec členění + řetězec os + celková kóta: **každý dá stejný součet** (± zaokrouhlení, u cm výkresů ±1 cm).
- Vnitřní kóty: tloušťka zdi + světlý rozměr + tloušťka zdi … = vnější rozměr.
- Kóta s „=“ (`3× 1200 = 3600`) – opakovaný rozměr; rozepsat na úseky jen tehdy, když jsou na papíře hraniční značky.

## 5. Výškové kóty
- Relativní k ±0,000 (čistá podlaha 1NP); absolutní v m n. m. Bpv uvedená na výkresu jednou: `±0,000 = 285,450 m n. m. Bpv`.
- V řezu: podlahy (čistá i hrubá – liší se o skladbu podlahy 50–150 mm), stropy (spodní líc), parapety, nadpraží, římsa, hřeben, atika, terén, základová spára.
- **Konstrukční výška** = rozdíl čistých podlah sousedních podlaží (typicky 2800–3300 mm, staré činžáky 3300–4000). Světlá výška = KV − strop − podlaha.
- Formát: znaménko, desetinná čárka, 3 desetinná místa. Na starých výkresech bývají jen 2 (`+3,20`) – přepsat doslova, hodnota platí.

## 6. Úhly, sklony
- Střecha: stupně (`35°`) nebo poměr; rampy, terasy, kanalizace: `%` nebo `1:12`. Šipka sklonu ukazuje po spádu (dolů).
