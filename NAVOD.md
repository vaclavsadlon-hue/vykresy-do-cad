# Výkresy do CAD – návod

Appka v telefonu udělá ze starého ručně kresleného stavebního výkresu **čistý výkres pro AutoCAD**: zdi se šrafami,
okna, dveře, kóty, osy a texty. Skener nepotřebujete, stačí fotoaparát.

Adresa appky: **https://vaclavsadlon-hue.github.io/vykresy-do-cad/**

## Postup v kostce

| Krok | Co uděláte | Kde v appce |
|---|---|---|
| 1 | Přihlásíte se | úvodní obrazovka |
| 2 | Vyfotíte výkres | **Projekty** |
| 3 | Necháte ho přečíst (to dělá Claude, umělá inteligence) | **Kontrola → Přečíst výkres** |
| 4 | Projdete místa, která nejdou určit jistě | **Kontrola → K potvrzení** |
| 5 | Pošlete si výkres do počítače | **Export → Sdílet / odeslat** |
| 6 | Otevřete ho v AutoCADu | počítač |

Dole v appce jsou čtyři záložky: **Projekty**, **Kontrola**, **Export**, **Nastavení**.

---

## 1. Než začnete (jednou)

### Appka na ploše telefonu
Z obchodu se neinstaluje. Otevřete adresu výše a:
- **iPhone (Safari):** Sdílet → **Přidat na plochu**.
- **Android (Chrome):** menu ⋮ → **Přidat na plochu** nebo **Nainstalovat aplikaci**.

Při prvním spuštění se asi minutu stahuje výpočetní část appky (zhruba 30 MB). Nahoře je „jádro: načítám…“, potom
„jádro připraveno“. K prvnímu spuštění je potřeba internet.

### Přihlášení
Appka je jen pro přihlášené a používá **jeden společný účet**. Jméno a heslo vám dá majitel appky.
Zadejte je do polí **E-mail nebo jméno** a **Heslo** a klepněte na **Přihlásit**.

Co je dobré vědět:
- Všechny skeny, čtení, opravy i exporty se ukládají do účtu. Projekt tak otevřete i v jiném telefonu.
- Protože je účet společný, **každý přihlášený vidí všechny projekty**.
- Bez internetu appka funguje dál (kromě čtení výkresu) a změny pošle do účtu, až se připojíte.
- Když přihlášení vyprší, appka se zamkne. Přihlaste se znovu, rozpracovaná práce zůstane.
- Klepnutím na obláček nahoře nebo tlačítkem **Účet** otevřete účet: **Synchronizovat teď**, **Historie operací**, **Odhlásit**.

### Nový účet a platba (po zapnutí veřejné registrace)
1. Na přihlašovací obrazovce klepněte na **Nový účet**, zadejte **e-mail** a **heslo** (aspoň 8 znaků) a **Založit účet**.
2. Přijde vám e-mail s odkazem. Klepněte na něj (když nepřišel, podívejte se do spamu nebo klepněte na
   **Poslat potvrzovací e-mail znovu**). Potom se v appce přihlaste e-mailem a heslem.
3. Appka ukáže **Platbu za registraci**. Klepněte na **Zaplatit** a zaplaťte převodem: naskenujte QR kód
   v bankovní aplikaci, nebo opište číslo účtu, částku a hlavně **variabilní symbol**.
   Chcete fakturu na firmu nebo své jméno? Před zaplacením rozbalte **Fakturační údaje (nepovinné)**,
   vyplňte je a klepněte na **Uložit údaje**. Jinak bude na faktuře jen e-mail účtu.
4. Jakmile platba dorazí na účet, appka se **sama odemkne** (kontroluje to každých asi 20 sekund, nemusíte nic dělat).
   Převod mezi bankami může trvat i do dalšího pracovního dne. Mezitím můžete appku zavřít, stav se zkontroluje při dalším otevření.
5. Po odemčení je v **Účtu** řádek s datem platby a VS. Pod ním je **faktura**. Můžete ji stáhnout (**Stáhnout PDF**),
   poslat si ji na e-mail účtu (**Poslat e-mailem**) nebo ji v telefonu **Sdílet** (např. do e-mailu či do účetní aplikace).

Platba je jednorázová a přístup platí natrvalo, bez dalších plateb a upomínek.
Vlastní účet majitele (terkymamka) funguje dál beze změny a platit nemusí (má v databázi přístup zdarma).

### Nemáte jméno a heslo? Požádejte o přístup
1. Na přihlašovací obrazovce klepněte na **Požádat o přístup**.
2. Vyplňte **jméno a příjmení** a **kontakt** (e-mail nebo telefon). Přihlašovací jméno a důvod jsou nepovinné.
3. Klepněte na **Odeslat žádost**.

Žádost se uloží. E-mailové upozornění majiteli ale zatím nemusí fungovat, proto mu o žádosti **dejte vědět i sami**.
Majitel vám přihlašovací údaje předá. Z jednoho kontaktu jde poslat jen jedna žádost za den.

### Klíč pro čtení výkresů
Čtení výkresu se platí. Aby fungovalo, je potřeba jednou v každém telefonu zadat klíč:
1. Na <https://console.anthropic.com> → *API Keys* → *Create Key*. Účet musí mít předplacený kredit.
2. V appce **Nastavení → API klíč Anthropic** klíč vložte a klepněte na **Ověřit klíč**.

Klíč je jako heslo k placené službě: nikomu ho neposílejte. Zůstává jen v tom telefonu.

---

## 2. Jak získat co nejlepší sken

Na kvalitě skenu záleží nejvíc. Co appka nevidí, to nepřečte.

**Nejlepší vůbec:** velký skener (A3 skener nebo copycentrum), 300 DPI, uložit jako PDF nebo obrázek a nahrát přes
**Z galerie / PDF / zálohy**.

**Když fotíte telefonem:**
- hlavní foťák, **ne širokoúhlý (0,5×)**,
- **celý list v záběru** se všemi čtyřmi rohy a kouskem stolu kolem,
- telefon rovně nad středem listu (pomůže stoh knih nebo stativ),
- rovnoměrné denní světlo, **bez blesku a bez svítilny** (tužka se v odlesku ztrácí) a bez stínu telefonu,
- list vyrovnat a zatížit v rozích.

### Čtyři způsoby (obrazovka Projekty)

| Tlačítko | Kdy ho použít |
|---|---|
| **Vyfotit list** | rychlé, jedna fotka; malé a čitelné výkresy (A4, A3) |
| **Detailní sken z více fotek** | **nejpřesnější**; A3 a větší, drobné kóty |
| **Průjezd zblízka** | přehled a pak pomalé přejetí telefonem nad listem |
| **Z galerie / PDF / zálohy** | hotová fotka nebo sken, PDF (jen **první strana**), záloha projektu |

**Po vyfocení** appka ukáže **Rohy listu**:
- Nahoře vidíte hodnocení fotky (zelené, oranžové nebo červené). Když je rozmazaná nebo málo ostrá, klepněte na
  **Vyfotit znovu**. Vyplatí se to.
- Zkontrolujte kolečka v rozích a případně je prstem posuňte (pod prstem je lupa).
- Vyberte **Papír** (A4, A3, A2, A1) a klepněte na **Srovnat**.
- U hotového skenu z počítačového skeneru klepněte místo toho na **Už je srovnaný**.

**Detailní sken z více fotek:** **Vyfotit celý list**, potom podle schématu vyfoťte zblízka jednotlivé části
(část vyberete klepnutím na schéma, jde ji i **Přeskočit** a vyfotit znovu). U rozlišení nechte 400 DPI a klepněte na
**Složit sken**.

**Průjezd zblízka:** vyfoťte celý list (lépe tlačítkem **Fotoaparát**) a potvrďte rohy. Pak telefon přibližte
zhruba na čtvrtinu listu a **pomalu** přejíždějte po kresbě řádek po řádku. Velký nápis radí, co dělat
(zrychlit, zpomalit, přiblížit). Malá mapka ukazuje, co ještě chybí. Nakonec **Hotovo – složit**.

---

## 3. Čtení výkresu

Otevře se záložka **Kontrola**. Zkontrolujte název projektu a klepněte na **Přečíst výkres**.

Appka nejdřív ukáže **odhad ceny a času** a zeptá se, jestli spustit. List A3 vychází podle odhadu zhruba na 5 dolarů
(asi 120 Kč) a 15–30 minut. Skutečnou spotřebu uvidíte po přečtení. (Na skutečných výkresech tyto hodnoty ještě
nikdo neověřil.)

- Nechte appku otevřenou a nezhasínejte obrazovku.
- Každá přečtená část se **hned ukládá**. Když se čtení přeruší, klepněte na **Dokončit čtení** a zaplatí se jen to,
  co chybí. Znovu se neplatí nic, co už je přečtené.
- Pokud nespěcháte, v **Nastavení → Odeslání** zvolte **dávka**: je o polovinu levnější, výsledek bývá do hodiny,
  nejpozději do 24 hodin. Appku mezitím můžete zavřít a později dát **Dokončit čtení**.
- Když čtení doběhlo, ale výpočet výkresu spadl, klepněte na **Přepočítat** (zdarma).

### Dvojité čtení (u důležitých výkresů)
Claude se může splést a nemusí to na sobě poznat. V záložce **Verze** proto najdete:
- **Dočíst nejistá místa** – přečte znovu jen nejasná místa. Levné (zhruba desetina až pětina ceny čtení).
- **Přečíst podruhé a sloučit** – druhé nezávislé čtení celého listu (stojí přibližně tolik co první) a obě se
  spojí. Kde se liší, appka to označí k ověření.

Doporučení: běžný výkres jedno čtení a **Dočíst nejistá místa**. Důležitý výkres **Přečíst podruhé a sloučit**
a potom ještě **Dočíst nejistá místa**. Ani dvě čtení nenahradí vlastní kontrolu, hlavně u skvrn a špatně
čitelných čísel.

---

## 4. Kontrola

Nahoře je sken s barevnými značkami. Prsty ho posunujete a zvětšujete, **Celý list** ho vrátí.
**Vrstvy** zapínají a vypínají, co je vidět (sken, čáry ze skenu, zdi, okna a dveře, kóty, texty, místnosti,
nečitelná místa, upozornění).

Pod obrázkem jsou záložky. Když se nevejdou, **posuňte řádek se záložkami prstem doleva** (vpravo je schovaná
**Verze**).

### K potvrzení – začněte tady
Appka **nehádá**. Co nejde určit jistě, dá sem: nejasné měřítko, nečitelná nebo nejistá kóta, kóty, které spolu
nesouhlasí (ukáže o kolik), zeď bez opory ve skenu, nezadaná tloušťka, nečitelná oblast, nejistý text, plocha
místnosti, která nesedí.

U každé položky:
- klepnutím na text se obrázek přiblíží na to místo,
- když je to v pořádku, klepněte na **Potvrdit**,
- když je chyba, opravte ji v záložce **Kóty**, **Texty** nebo **Místnosti** a klepněte na **Přepočítat**.

### Ostatní záložky
- **Upozornění** – další věci ke zkontrolování. Klepnutí přiblíží místo.
- **Kóty** – opravte číslo (například `315` nebo `31⁵`), hodnota v mm se dopočítá sama. Špatnou kótu jde smazat.
- **Texty**, **Místnosti** – opravte přepis, čísla, názvy a plochy.

Po opravách vždy klepněte na **Přepočítat**.

Zdi, okna ani dveře zatím **nejde v telefonu posouvat ani přidávat**. To doděláte v AutoCADu.

### Verze (historie)
Každé čtení se uloží jako verze: kdy vzniklo, kolik stálo, co jste v ní opravili a co jste z ní vyexportovali.
- **Použít** – vrátí starší verzi i s opravami. **Bez oprav** vrátí to, co přečetl Claude, bez vašich změn.
- **Porovnat vybrané** (zaškrtněte dvě) – ukáže, co se změnilo.
- **Sloučit vybrané** – spojí dvě a více verzí. Neplatí se.

O nic nepřijdete: opravy zůstávají ve své verzi a vždy se k nim můžete vrátit. Do sloučené verze se ale ruční
opravy nepřenášejí.

---

## 5. Co dostanete v AutoCADu

**Čistý výkres.** Appka čáry ze skenu neobtahuje, ale kreslí výkres znovu podle toho, co přečetla:
- zdi jako uzavřené obrysy se šrafou podle materiálu (nepřečtený materiál zůstane bez šrafy),
- okna a dveře jako bloky (vyberou se celé),
- skutečné kóty,
- osy s bublinami, výškové kóty, texty,
- připravené rozvržení pro tisk na list (například „A3 1-100“).

Výkres je v milimetrech v měřítku 1:1.

**Hladiny** (to, co chcete vidět, nechte zapnuté):

| Hladina | Obsah | Tiskne se |
|---|---|---|
| ZDIVO_NOSNE, ZDIVO_PRICKY, SRAFA_… | zdi a jejich šrafy | ano |
| OKNA, DVERE | okna a dveře | ano |
| KOTY, KOTY_VYSKOVE | kóty | ano |
| OSY, OSY_ZNACKY | osy a bubliny | ano |
| TEXT a další | texty, popisy | ano |
| KONTROLA | značky míst ke kontrole | **ne** (po kontrole vypněte) |
| PODKLAD | čáry ze skenu, jen pro porovnání | **ne** (vypnutá) |
| SKEN | obrázek původního výkresu | **ne** |

---

## 6. Export a odeslání do počítače

Záložka **Export** (nadpis „Výstup pro AutoCAD“).

### Sken hned po naskenování (bez čtení)
Sken jde uložit hned, ještě než ho Claude přečte. Na **Kontrole** je tlačítko **Stáhnout sken**, v **Exportu**
nahoře karta **Sken listu**:
- **Sdílet sken (PDF 1:1)** – pošle PDF e-mailem, na Disk, do WhatsAppu… (na iPhonu někdy napoprvé jen připraví
  soubor, pak klepněte znovu),
- **Stáhnout sken – PDF 1:1** – `název_sken.pdf`, jedna strana přesně ve velikosti listu (A3, A4…),
- **Stáhnout sken – obrázek PNG** – `název_sken.png` v plném rozlišení. U velmi velkých listů je to `název_sken.jpg`.

Sken je vyčištěný: papír je bílý a stíny jsou pryč. Funguje to i bez internetu.

**Tisk 1:1:** PDF tiskněte se **Skutečnou velikostí** (100 %), ne s „Přizpůsobit stránce“.

**Do AutoCADu jako podklad:** příkaz `PDFATTACH` (nebo Vložit → PDF podklad), měřítko 1. Jedna jednotka v AutoCADu
odpovídá 1 mm na papíře. Pro výkres v metrech skutečnosti nastavte měřítko podle výkresu, třeba 100 pro 1 : 100.
Obrázek PNG/JPG má v sobě DPI skenu, takže i prohlížeče fotek a tisk znají jeho skutečnou velikost.

Když ještě zůstávají nepotvrzená místa, export je zamčený. Vyberte **Projít na Kontrole**, nebo **Exportovat i tak**
(výkres pak může mít chybu; zapíše se to do historie).

Soubory se připraví samy. Potom klepněte na **Sdílet / odeslat** a vyberte e-mail, Disk, WhatsApp…

**Co v balíčku je:**
- `název.dxf` – výkres,
- `název_sken.png` (nebo `.jpg`) – obrázek původního výkresu,
- `název_sken_pripojit.scr` – krátký pomocník, který obrázek v AutoCADu položí přesně pod výkres,
- `název_protokol.txt` – shrnutí a seznam míst ke kontrole.

**Styl kanceláře:** v **Nastavení → Styl kanceláře** můžete nahrát soubor `styl_kancelare.json` (vytvoří ho na počítači
`nastroje/uceni/uceni.py styl` z hotových výkresů kanceláře). DXF pak má hladiny, kóty a písmo jako u vašeho projektanta
(například zdi v „01 velmi tlustá plná“, kóty ve stylu M50 nebo M100 podle měřítka, písmo ISOCPEUR). Styl zůstává jen
v tomto zařízení a jde i do modelu pro AutoCAD. Tlačítkem **Odebrat** se vrátíte ke standardním hladinám appky.

**Android:** telefon neumí sdílet soubory `.dxf`, `.zip` ani pomocníka. Uloží je do **Stažených souborů** a do e-mailu
je přiložte odtud. Zbytek se sdílí rovnou.

### Velké výkresy a e-mail
Nad tlačítkem vidíte, jak velká příloha bude:
- **zelená** – projde do každé schránky,
- **oranžová** – Gmail, Seznam, Outlook a iCloud ano, firemní pošta možná ne,
- **červená** – na jeden e-mail je to moc.

Co s tím:
- **Obrázek skenu:** nechte **Automaticky**. Menší je **JPEG**, nejmenší **JPEG 200 DPI**, případně **Bez obrázku**.
- **Balení:** **Vše v jednom ZIP** výkres zmenší a drží soubory pohromadě.
- Moc velký export se pošle **po částech** (každé klepnutí na Sdílet = další e-mail).
- **Poslat odkazem ke stažení (platí 7 dní):** soubory se nahrají do účtu a místo přílohy pošlete odkaz
  (**Sdílet odkaz** nebo **Kopírovat**). Hodí se hlavně na Androidu.

Další tlačítka: **Stáhnout vše jako ZIP**, **Stáhnout DXF**, **Stáhnout vyčištěný sken**, **Stáhnout protokol (TXT)**.

### Záloha projektu
**Export → Záloha projektu (pro jiné zařízení)** stáhne jeden soubor `název_zaloha.json` se skenem i vším přečteným.
Na jiném telefonu ho otevřete přes **Z galerie / PDF / zálohy**. Běžně ji nepotřebujete, protože projekty jsou
v účtu. Hodí se jako pojistka. Do e-mailu bývá moc velká.

### Výkres ještě není přečtený?
Samotný sken stáhnete hned (viz **Sken hned po naskenování** výše). Navíc se v Exportu nabízí **Jen podklad k překreslení**. Dostanete jen obrázek a čáry ze skenu s velkým nápisem
„PODKLAD K PŘEKRESLENÍ“. **Není to hotový výkres** a rozměry v něm neplatí.

### Čtení na počítači ve vlastním Claude Code (bez API klíče)
Výkres jde přečíst i na PC ve vlastním Claude Code místo čtení v telefonu. Nepotřebujete klíč v appce a nic se
neplatí přes API.

1. Hned po naskenování dejte **Export → Balík pro Claude Code (čtení na PC)**. Stáhne se `název_claude-code.zip`
   se skenem, výřezy (stejné jako při čtení v appce) a zadáním.
2. Na PC ZIP rozbalte, otevřete složku v Claude Code a napište **„přečti výkres“**. Claude Code postupuje podle
   souboru `CTENI.md` v balíku: přečte přehled a výřezy a nakonec spustí `python sloucit.py`. Vznikne `cteni.json`.
3. Dál máte dvě cesty:
   - **Zpátky do appky:** otevřete projekt → **Kontrola → Načíst čtení z Claude Code** a vyberte `cteni.json`.
     Čtení se uloží jako nová verze „Claude Code na PC“ a appka podle něj spočítá výkres. Pak potvrďte nejistá místa
     a exportujte jako obvykle. Když je `cteni.json` z jiného skenu, appka vás varuje.
   - **Rovnou na PC** (s repem appky): `python nastroje/z_balicku.py název_claude-code.zip cteni.json vystup/`.
     Vznikne DXF, model pro AutoCAD, PDF a protokol (volitelně `--styl styl_kancelare.json`). Model pak AutoCAD
     nakreslí přes MCP `vykresy-autocad` (viz [autocad/README.md](autocad/README.md)).

---

## 7. Otevření v AutoCADu

1. Všechny soubory uložte **do jedné složky** (ZIP nejdřív rozbalte).
2. Otevřete `název.dxf`.
3. Přetáhněte `název_sken_pripojit.scr` myší do okna AutoCADu. Obrázek se připojí do hladiny SKEN přesně pod
   výkres. (Tento krok zatím nebyl v AutoCADu vyzkoušený.)
4. Když to nevyjde, připojte obrázek ručně příkazem **IMAGEATTACH** (připojit obrázek). Bod vložení a měřítko
   jsou napsané v protokolu.
5. Uložte jako DWG a pracujte dál.

### Nativní DWG, které AutoCAD nakreslí sám
Na počítači s AutoCADem jde výkres nechat nakreslit přímo AutoCADem, s kótami, které se při úpravě zdí samy
přepočítají. Postup je v **[autocad/NAVOD_AUTOCAD.md](autocad/NAVOD_AUTOCAD.md)**.

---

## 8. Když něco nejde

| Co se děje | Co udělat |
|---|---|
| „jádro: chyba“ nahoře | připojte se k internetu a appku znovu otevřete |
| Čtení se přerušilo | **Dokončit čtení** (nezaplatíte nic dvakrát) |
| Appka na starším telefonu spadla | zavřete ostatní aplikace a zkuste znovu |
| Nová verze appky se neukazuje | **Nastavení → Aktualizovat aplikaci** |
| Chcete nahlásit chybu | **Nastavení → Protokol chyb → Poslat / kopírovat** (klíč v něm není) |

---

## Slovníček

| Slovo v appce | Co to znamená |
|---|---|
| projekt | jeden výkres se vším, co k němu patří |
| sken, list | obrázek výkresu srovnaný do skutečné velikosti papíru |
| přečíst výkres | Claude projde sken a zapíše, co na něm je |
| přepočítat | appka znovu sestaví výkres po vašich opravách |
| K potvrzení | místa, kde appka nechce hádat a potřebuje váš pohled |
| verze | uložený stav jednoho čtení; jde se k němu vrátit |
| sloučit | spojit více čtení do jednoho |
| výřez | kousek listu, který se čte zvlášť zblízka |
| tokeny | jednotky, podle kterých se čtení platí; čím víc, tím dražší |
| API klíč | heslo, kterým se platí čtení |
| dávka | levnější čtení, na které se chvíli čeká |
| DPI | jemnost skenu; víc = ostřejší a větší soubor |
| DXF, DWG | výkresové soubory pro AutoCAD (DWG je jeho vlastní) |
| ZIP | více souborů zabalených do jednoho |
| hladina | vrstva výkresu, kterou jde v AutoCADu vypnout |
| šrafa | čárkování plochy podle materiálu |
| kóta | zapsaný rozměr |
| protokol | textový soupis, co appka udělala a co zkontrolovat |
| podklad | obrázek nebo čáry pro obkreslení, ne hotový výkres |

---

## Pro správce a vývoj

- Appka je webová a běží na adrese výše (GitHub Pages, nahraní změn ji aktualizuje).
- Na počítači: dvakrát klikněte na **`Spustit aplikaci.bat`** (běží na http://localhost:8765, okno nechte otevřené).
  Kameru nepotřebujete, použijte **Z galerie / PDF / zálohy**.
- Účty a žádosti o přístup: viz `docs/vyvoj/2026-12-09_18_jeden-ucet.md`.
- Registrace s platbou: viz `docs/vyvoj/2026-12-17_43_registrace-platba.md` a postup níže.

### Nasazení registrace s platbou (dělá majitel, jednou)
Všechno se zadává v dashboardu Supabase (supabase.com → projekt). Do repa ani do appky nepatří žádné heslo, klíč ani číslo účtu.
1. **Migrace:** SQL Editor → vložit celý obsah `supabase/migrace/20261217_04_registrace_platby.sql` → Run.
   Migrace běží jako jedna transakce. Účtu **terkymamka** nastaví přístup zdarma (`trvaly_pristup`) ještě **před**
   zapnutím zámku. Na konci ověří, že terkymamka přístup má; když ne, skončí chybou a nezmění se nic.
   Ostatní stávající účty přístup zdarma nedostanou. Kdyby ho někdo měl mít, nastavíte ho jen v SQL editoru:
   `update public.profily set trvaly_pristup = true where jmeno = '<jméno účtu>';`.
   Hned potom spusťte další migrace, které na ni navazují (např. `20261217_09_soukrome_mcp_soubor.sql`).
2. **Kontrola zámku:** SQL Editor → vložit `supabase/testy/rls_registrace.sql` → Run. Poslední řádek musí být
   „VŠE PROŠLO“ (test po sobě všechno vrátí, nic nezůstane).
3. **Správce:** SQL Editor → `update public.profily set spravce = true where jmeno = '<vaše jméno účtu>';`
   Správce vidí v Účtu sekci **Správa plateb** s tlačítkem **Potvrdit platbu** (záloha, kdyby automatika nenašla platbu).
4. **Tajemství pro platby:** Edge Functions → Secrets → přidat `UCET_IBAN` (IBAN vašeho účtu) a `UCET_CISLO`
   (číslo účtu/kód banky). Volitelně `APP_ORIGIN` = adresa appky (např. `https://<uzivatel>.github.io`).
5. **Edge Function:** Edge Functions → Deploy new function → název `zalozit-platbu`, obsah
   `supabase/functions/zalozit-platbu/index.ts`. Nechat zapnuté „Enforce JWT verification“.
   (Nebo v terminálu: `supabase functions deploy zalozit-platbu`.)
6. **Automatické ověření plateb:** Edge Function `overeni-platby` (dodává ji session „QR platba a ověření“, má vlastní návod).
   Do té doby platby potvrzuje správce ručně (bod 3).
7. **E-maily:** Authentication → URL Configuration → Site URL = adresa appky, do Redirect URLs přidat tutéž adresu.
   Authentication → Sign In / Providers → Email: zapnout **Confirm email**. Pro větší počet registrací nastavit
   vlastní SMTP (Authentication → Emails → SMTP Settings), vestavěná služba posílá jen pár e-mailů za hodinu.
8. **Zapnout registraci:** Authentication → Sign In / Providers → zapnout **Allow new users to sign up**
   a v `js/config.js` nastavit `registrace: true` (pak verze přes `nastroje/zvys_verze.py` a nahrát).
9. **Nastavení ceny a platnosti** (kdykoli, bez nového nasazení), SQL Editor:
   - jednorázově, natrvalo (výchozí): `update public.nastaveni set platnost_dni = null;`
   - s omezenou platností (jen kdyby se to někdy změnilo): `update public.nastaveni set platnost_dni = 365;`
   - cena: `update public.nastaveni set cena = 500;`
   - doklad: `'faktura'` (výchozí, faktura PDF po zaplacení) nebo `update public.nastaveni set doklad = 'potvrzeni';`
     (bez faktury, jen řádek o platbě v appce)
10. **Údaje prodávajícího na fakturu** (jen v databázi, nikdy do repa ani do appky). SQL Editor:
    ```sql
    insert into public.prodavajici (jmeno, adresa, ico, rejstrik, email)
    values ('<jméno a příjmení>', '<ulice a č. p.>\n<PSČ obec>', '<IČO, 8 číslic>',
            '<např. Fyzická osoba zapsaná v živnostenském rejstříku>', '<kontaktní e-mail>')
    on conflict (id) do update set jmeno = excluded.jmeno, adresa = excluded.adresa, ico = excluded.ico,
      rejstrik = excluded.rejstrik, email = excluded.email, upraveno = now();
    ```
    Údaje vidí jen databáze. Uživatel je dostane až jako součást své faktury. Bez nich se faktura nevystaví a číslo
    se nespotřebuje. Platby zaplacené dřív se dají doplnit: `select public.vystavit_chybejici_doklady();`.
    - **Neplátce DPH** (výchozí): na faktuře je „Nejsem plátce DPH.“ a žádná DPH.
    - **Plátce DPH:** doplnit `dic` (`update public.prodavajici set dic = 'CZ…';`) a zapnout
      `update public.nastaveni set dph_platce = true, sazba_dph = 21;`. Faktura je pak „Faktura – daňový doklad“
      se základem a DPH (cena 500 Kč je včetně DPH).
    - Čísla faktur jdou popořadě bez mezer, zvlášť pro každý rok (`20270001`, `20270002`, …).
    - Text položky: `update public.nastaveni set predmet = '…';`
    - **Náležitosti faktury si nechte zkontrolovat od účetní** (údaje, rejstřík, číslování, archivace).
      Appka je jen vyplní podle nastavení.
11. **Faktura e-mailem** (nepovinné, bez toho jde faktura stáhnout a sdílet):
    účet u služby [Resend](https://resend.com) s ověřenou vlastní doménou → Edge Functions → Secrets:
    `RESEND_API_KEY`, `MAIL_FROM` (např. `Výkresy do CAD <faktury@vase-domena.cz>`), volitelně `OWNER_EMAIL`
    (skrytá kopie každé faktury vám). Pak nasadit funkci `poslat-doklad` (obsah `supabase/functions/poslat-doklad/index.ts`,
    „Enforce JWT verification“ zapnuté). Faktura se posílá jen na e-mail účtu, jiný příjemce zadat nejde.

Pořadí je důležité: registraci (bod 8) zapínejte až po migraci (bod 1). Jinak by noví uživatelé měli přístup bez platby.
- **Nastavení → Testování** (bez placení a bez kamery) slouží k vývoji; běžný uživatel ho nepotřebuje.
- Jádro je v `py/vykresy/`. Při změně `.py` zvyšte `PY_VERSION` v `js/worker.js` a `VERSION` v `sw.js`.
- Testy: `tests/run_all.py`; testy appky bez placeného čtení jsou v `nastroje/`.
