---
verze: 2
generator: ">=0.2.0"
oblast: obecne
pro: kresleni
---
# Znalosti pro kreslení přes MCP (vykresy-autocad)

Zkušenosti z hotových výkresů. Claude je čte nástrojem `znalosti` (bez tématu = seznam, s tématem = text) nebo jako MCP resources `znalosti://<tema>`.

**Vrstvy:**
- **základ** – tato složka, verzuje se v gitu spolu s generátorem; na jiný počítač se přenáší s celou složkou `autocad/`;
- **místní** – vlastní poznatky kanceláře mimo repozitář: proměnná `VYKRESY_MCP_ZNALOSTI` (víc složek oddělených `;`), jinak `Dokumenty\Vykresy\znalosti`, když existuje. Místní téma se stejným jménem se **přidá za** základní text (nepřebije ho). Aktualizace serveru místní složku nepřepíše.

**Hlavička** každého souboru (mezi `---`): `verze` tématu, `generator` (od které verze serveru platí zápisy v modelu), `oblast` (`obecne` = platí vždy, `styl` = zvyklost předlohy/kanceláře, kreslí se jen když je na papíře nebo ji uživatel zvolí), `pro` (`kresleni` / `cteni` / `oboji`).

**Jiný MCP server** může převzít sloupec „pravidlo“; sloupec „zápis v modelu“ platí jen s formátem `vykresy-acad` (`docs/model-acad.md`).

**Informace o konkrétním výkresu** (zdroj, styl, nejistá místa, kontroly) nejsou tady, nese je model výkresu v bloku `popis` (z appky i z MCP). Nejdřív čti `popis` modelu, pak témata, která jmenuje `popis.znalosti`.

| téma | oblast | obsah |
|---|---|---|
| `postup` | obecne | jak kreslit výkres přes MCP od zadání po tisk, kontroly, na co si dát pozor |
| `konvence-pudorysu` | styl | jak vypadá školní/projekční půdorys 1:50 (šrafy, okna, dveře, překlady, kóty, výškové kóty, zařízení, list) – pravidlo a zápis v modelu |
| `vektorove-pdf` | obecne | převod vektorového PDF z AutoCADu na model |
| `chyby` | obecne | chyby, které už se staly, a jejich oprava |

Příklad celé úlohy: `autocad/priklady/uloha1_z_pdf/`.
