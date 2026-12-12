# 38 – Učení z prvních nahraných projektů

**Cíl:** spustit `nastroje/uceni/uceni.py` na prvních projektech od uživatele (zápis 36).

## Vstup
- `projekty-uceni/prilohy_27349.zip` (26 MB): 11 DWG, školní úlohy (uloha1–8, rez4b), **bez skenů**.
- Rozbaleno do `projekty-uceni/_rozbaleno/`, každý DWG do vlastní složky `01_uloha1 … 11_uloha8` jako `vykres.dwg`. Vše mimo git.
- Bez skenu a modelu z appky nejde měřit přesnost čtení ani dělat few-shot ukázky. Proto běží jen `import`, `styl` a `slovnik`.

## Postup
- `uceni.py import`: DWG → DXF přes accoreconsole. Malé výkresy (0,2–0,4 MB) se převedou za pár sekund. Velké (5 MB DWG, tj. 31–33 MB DXF) trvají i s náhledem 4–5 min, protože obsahují knihovnu bloků (stromy, rostliny, profily).
- **Slepá ulička:** hladiny jsou pojmenované podle tloušťky čáry (`01 velmi tlustá plná`, `01 tlustá plná`, `00 tenká plná`, `00 kóty`, `00 zdivo`, …), ne podle prvku. Odhad rolí podle názvu (`spolecne.ROLE_PATTERNS`) tak našel jen 0–4 zdi.
  → `projekty-uceni/mapovani.json`: zdi = `01 velmi tlustá plná` + `00 zdivo`, osy = čerchované, skryté = čárkovaná.

- **Druhá slepá ulička:** 10 z 11 DWG má v hlavičce `$INSUNITS = 1` (palce), ale kóty mají hodnoty 2500, 7500 apod., tj. mm. Přepočet na palce rozbil filtr tloušťky zdí, takže se našlo 0 zdí. → `info.json` s `"jednotky_cad": "mm"` v každé složce.
- Druhé a třetí vytěžení už bez náhledů (`cmd_import(png=False)`), DXF se převádí jen jednou (cache podle data).

## Výsledky
| výkres | zdi | otvory | kóty | texty | značky | osy | výšky |
|---|---|---|---|---|---|---|---|
| 01_uloha1 | 154 | 0 | 247 | 282 | 7 | 0 | 6 |
| 02_uloha1 | 42 | 0 | 142 | 232 | 33 | 27 | 19 |
| 03_uloha2 | 13 | 0 | 15 | 185 | 5 | 0 | 3 |
| 04_uloh3 | 13 | 0 | 8 | 354 | 5 | 0 | 3 |
| 05_uloha3 | 13 | 0 | 0 | 472 | 5 | 44 | 3 |
| 06_uloha4 | 75 | 5 | 121 | 329 | 51 | 18 | 11 |
| 07_rez4b | 70 | 5 | 151 | 385 | 70 | 21 | 23 |
| 08_uloha5 | 97 | 5 | 3 | 497 | 109 | 40 | 46 |
| 09_uloha6 | 95 | 5 | 296 | 534 | 110 | 44 | 43 |
| 10_uloha7 | 96 | 5 | 286 | 560 | 109 | 40 | 46 |
| 11_uloha8 | 96 | 5 | 306 | 706 | 144 | 48 | 75 |

Před opravou mapování a jednotek: zdi 4 / 0 / 0 … (jen 01 a 08, 10, 11 po 2).

**Styl kanceláře** (`_knihovna/styl_kancelare.json`, 11 výkresů):
- 49 hladin pojmenovaných podle tloušťky čáry: `00 tenká plná` 0,13 mm, `01 tlustá plná` 0,25 mm, `01 velmi tlustá plná` 0,5 mm, `00 kóty` (barva 2), `00 osy` DASHDOT, `00 šrafy` (barva 253), `00 zařizováky`, `00 popis`.
- Kótovací styly: `M50` (1636×) a `M20` (12×). Zakončení `_OBLIQUE` 2,0, text 2,5 mm ISOCPEUR, DIMSCALE podle měřítka, bez desetinných míst, desetinná čárka.
- Písmo ISOCPEUR (180×) a Standard → isocpeur.ttf.
- Razítko se nenašlo, protože jde o rámeček, ne o blok s atributy. Mapování hladin appky → kancelář: ZDIVO → `01 velmi tlustá plná`, KOTY → `00 kóty`, OSY → `00 osy`, OKNA → `DVERE_OKNA`, TEXT → `00 popis`, SKRYTE → `01 tlustá čárkovaná`.

**Slovník:** 90 zkratek, z toho 65 není ve slovníku know-how. Většina kandidátů jsou ale obyčejná slova z legendy (čára, pro, řezu, na), protože slovníku chybí filtr běžných slov. Užitečné kandidáty: ČV, AKU, KZS, WC, B500B.

## Co z toho plyne
- Výkresy jsou školní úlohy podle jedné šablony (ČVUT/FSv styl: 124 PSI1, legenda „Tloušťka čar a jejich použití“, „Velikost písma 2,5 mm“). Hodí se jako **šablona kanceláře** pro výstup (balík M): hladiny podle tloušťky, kóty OBLIQUE M50, písmo ISOCPEUR.
- **Přesnost čtení ani few-shot ukázky změřit nejde**, protože chybí skeny ručních předloh.

## Příprava pro budoucí práci
- `pravda.py`: automaticky poznat mm, když `$INSUNITS` = palce, ale kóty mají hodnoty > 100 (hlídat chybnou hlavičku).
- `slovnik.py`: vyřadit běžná česká slova (seznam stop slov) a slova z legend.
- `styl.py`: rozpoznat razítko jako rámeček (hladina RAMECEK + texty), nejen jako blok s atributy.
- Napojení `styl_kancelare.json` na generátor AutoCADu a DXF výstup (balík M).

## Vedlejší otázka: agent, nebo API?
Uživatel chtěl prověřit, jestli má appka používat agenta, nebo přímé API. Závěr je zapsaný v ROZHODNUTI.md (2026-12-12).
- `js/ai.js` už je workflow řízený kódem: výřezy, průchody (geom, kóty, text), kontrola úplnosti, cache promptu, Message Batches (−50 %), serverový záložní model při odmítnutí a záchrana useknutých odpovědí.
- Agent by si sám vybíral, kolikrát a co číst. To znamená nepředvídatelnou cenu a čas, a předběžný odhad ceny v appce by přestal platit.
- Agent SDK (harness Claude Code) potřebuje Node nebo Python na serveru a v telefonu neběží. Na PC už se používá jako Claude Code + MCP server.
- Managed Agents jsou beta. Účtují běh sezení navíc k tokenům, historie sezení se ukládá u Anthropicu a klíč nesmí být v prohlížeči, takže by byla potřeba proxy.
- Kandidát na později: nástroj „zkontroluj součet řetězce kót“ z Python jádra, který Claude zavolá během čtení. Nasadit jen tehdy, když eval ukáže zlepšení.
