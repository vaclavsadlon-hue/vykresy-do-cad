# 06 – Oprava čtení Claudem: příliš velké schéma

**Datum:** 2026-12-07 · **Stav:** opraveno a nasazeno, čeká na nový pokus v telefonu

## Problém (první test na iPhonu se skutečným výkresem)
- Sken z iPhonu funguje: list se našel a srovnal.
- „Přečíst výkres“ skončilo chybou API 400 `invalid_request_error`: „The compiled grammar is too large… Simplify your tool schemas“.
- Příčina: `js/ai.js` posílal celé schéma odpovědi jako structured output (`output_config.format` json_schema). Schéma má 12 sekcí, výčty a nullable čísla a překročilo limit kompilované gramatiky API.

## Řešení (`js/ai.js`)
- Structured output vypnut. V `output_config` zůstává jen `effort`.
- `template(SCHEMA)` vygeneruje kompaktní šablonu JSON (2 217 znaků). Ta je na konci system promptu s vysvětlením typů (`number`, `number|null`, `a|b|c`, seznamy).
- `parseJson(text)`: odstraní ```` ``` ```` bloky a vezme text od první `{` po poslední `}`.
- `normalize(v, SCHEMA)`:
  - doplní chybějící pole, převede čísla zapsaná jako text (i s desetinnou čárkou),
  - neplatné výčtové hodnoty nahradí výchozí (`cm` u jednotek, jinak poslední hodnota, např. `unknown`, `other`, `low`),
  - prvky bez povinné souřadnice zahodí, neúplný `title_block_bbox` nahradí `null`.
- Když odpověď není platný JSON, požadavek se jednou zopakuje s upozorněním. Tokeny obou pokusů se sčítají.
- SCHEMA zůstává jediným zdrojem pravdy pro šablonu i kontrolu.
- Proti staré verzi z mezipaměti: `index.html` načítá `js/ai.js?v=2`, `sw.js` má `VERSION = 'v2-2026-12-07b'`.

## Ověření
Náhled na localhost, testovací JSON z `nastroje/test_ai_300dpi.json`:
| Vstup | Výsledek |
|---|---|
| platná odpověď v bloku ```json s textem okolo | 7 zdí, 9 otvorů, 20 kót, 4 místnosti, shodné s originálem |
| zmatená odpověď (čísla jako text, neznámý materiál, zeď bez y1, neúplný bbox, chybějící sekce) | opraveno; zeď bez souřadnice vyřazena, bbox = null, sekce prázdné |
| text bez JSON | rozpoznáno → opakování |

Konzole bez chyb. Skutečné volání Claude netestováno (nemám API klíč), ověří uživatel v telefonu.

## Otevřené / jak navázat
- Po nasazení zkusit „Přečíst výkres“ znovu (případně appku zavřít a otevřít, aby se načetla nová verze).
- Uživatel má skutečný výkres (vyfocený na iPhonu). Fotka do `testovaci-vykresy/` by byla nejlepší testovací materiál.
- Když budou odpovědi Clauda dlouhé, zvážit víc výřezů nebo rozdělení na dva dotazy (geometrie / texty).
