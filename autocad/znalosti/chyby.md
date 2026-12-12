---
verze: 1
generator: ">=0.3.0"
oblast: obecne
pro: kresleni
---
# Chyby, které už se staly

| chyba | oprava |
|---|---|
| Model z rastrového náhledu PDF: chyběly detaily (rámy oken, překlady, prahy, značky D1/P, zařízení, obklad), kóty jinde než v předloze | u vektorového PDF číst vektory (`vektorove-pdf`) a projít `konvence-pudorysu` |
| Příčky šrafované, obvodová šrafa jiná | `zdi[].vzor`, příčky `[]` |
| Výškové kóty jako značka řezu | odkazová čára se šipkou (převzatá kresba) |
| Krátké kóty 115/150 slité do „545150“ | text vyvést odkazovou čarou, kótě `" "` |
| Legenda/tabulka ořezaná výřezem, razítko přes spodní kóty | `list.okno` + `list.stred` |
| Texty tabulky rozjeté (zarovnání na střed) | `texty[].zarovnani: "vlevo"` |
| `nakresli_dwg` odmítl přepsat výkres | smazat staré soubory nebo nový název |
| Změny generátoru se neprojevily přes MCP | restart MCP serveru; mezitím `autocad/nakresli.py` |
| `kontrola_kot`: „výkres nemá model x.vk.json“ | po kreslení přes CLI uložit model s id vedle DWG |
| Popisky místností přes kóty | posunout / `pevne` texty na místa z předlohy |
