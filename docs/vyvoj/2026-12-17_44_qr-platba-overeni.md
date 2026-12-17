# 44 – QR platba a automatické ověření platby u České spořitelny

Datum: 2026-12-17 · větev `claude/qr-platba-cs-4788d0` · souběžně se sessions „Registrace s platbou“ a „Soubor MCP v appce“.

## Cíl

- Registrace za 500 Kč s platbou QR kódem (česká QR Platba, SPAYD).
- Co nejrychleji a automaticky zjistit, že platba dorazila na účet uživatele u **České spořitelny** (Fio uživatel nemá).
- Edge Function `overeni-platby` spáruje příchozí platbu s tabulkou `platby` (VS + částka) a označí ji jako zaplacenou.

Schéma `platby`, `cloud.js` a obrazovku platby dělá registrační session. Tady jsou jen modul, test, funkce a rešerše.

## Výsledek v číslech

| test | výsledek |
|---|---|
| `nastroje/test_platba_qr.html` (SPAYD, IBAN, částka, `*`/`%`, diakritika, délky, vykreslení, Kopírovat) | **27/27** |
| zpětné dekódování QR obrázků přes OpenCV 4.11 (`nastroje/dekoduj_qr.py`) | **3/3 kódy**, každý ve 4 variantách obrazu (původní, 2× zvětšený, 3/4 zmenšený, rozmazaný) |
| `nastroje/test_overeni_platby.html` (párování, podpis JWT, zápis proti simulované DB, souběh) | **46/46** |

Oba testy jsou v `nastroje/ci_appka.py` (`platba_qr`, `overeni_platby`). U `platba_qr` CI navíc dekóduje QR obrázky.
Lokálně nešlo spustit přes `ci_appka.py`, protože tady chybí Playwright. Stránky běžely ve vestavěném prohlížeči
(dev server na portu 8767) a obrázky se dekódovaly Pythonem s OpenCV z venv hlavní session.

## 1. QR platba – `js/platba_qr.js`

- `PlatbaQR.zobraz(el, {iban, castka, vs, zprava, prijemce})` vykreslí QR kód a vrátí `{spayd, canvas}`. Pod kódem jsou
  údaje pro ruční zadání (číslo účtu odvozené z IBAN, IBAN, částka, VS, zpráva) s tlačítky **Kopírovat** a tlačítko
  **Otevřít v bankovní aplikaci**.
- Další funkce: `PlatbaQR.spayd()`, `ucetNaIban('19-2000145399/0800')`, `ibanNaUcet()`, `normIban()` (kontrola mod 97),
  `normCastka()`, `kresli()`, `matice()`.
- Formát podle oficiální specifikace <https://qr-platba.cz/pro-vyvojare/specifikace-formatu/>:
  `SPD*1.0*ACC:<IBAN>*AM:500.00*CC:CZK*X-VS:<VS>*RN:<příjemce>*MSG:<zpráva>`.
  - AM má nejvýš 10 znaků, desetinná **tečka**, 2 desetinná místa. MSG má nejvýš 60 znaků, X-VS nejvýš 10 číslic, RN nejvýš 35 znaků.
  - Hodnota nesmí obsahovat `*`. Specifikace dovoluje URL kódování, proto `*` → `%2A`. Kvůli jednoznačnosti `%` → `%25`;
    to je vlastní závěr, specifikace to výslovně neuvádí.
  - Znaková sada je ISO-8859-1. Česká písmena s háčky do ní nepatří, proto modul diakritiku odstraní
    („Žluťoučký kůň“ → „Zlutoucky kun“). Ruční údaje pod kódem jsou beze změny.
  - Úroveň opravy chyb je **M**, jak doporučuje specifikace. Kolem kódu je tichá zóna 4 moduly a tenký rámeček, na jeho
    spodní hraně nápis **„QR platba“** podle grafického manuálu <https://qr-platba.cz/graficky-manual/>. Oficiální logo
    se nepřebírá.
- **Odkaz do bankovní aplikace:** jednotné URL schéma pro SPAYD v ČR neexistuje. Specifikace zná jen MIME typ
  `application/x-shortpaymentdescriptor` a příponu `.spayd`. Tlačítko proto obrázek QR **sdílí** (Web Share API se souborem PNG)
  do bankovní aplikace, nebo ho uloží, aby se dal načíst z galerie. Na PC kód stačí naskenovat telefonem.
- **Knihovna:** `js/lib/qrcode-generator.js` = **qrcode-generator 1.4.4** (Kazuhiko Arase, licence **MIT**, hlavička souboru),
  staženo z <https://cdn.jsdelivr.net/npm/qrcode-generator@1.4.4/qrcode.js> (npm balík `qrcode-generator`), 56,7 kB, beze změn.
  Obě JS jsou v `sw.js` APP_FILES (offline). Verzi `sw.js` při sloučení zvedne `nastroje/zvys_verze.py`.
- Testovací stránka: `nastroje/test_platba_qr.html`. Používá veřejné příklady IBAN ze specifikace a z ČNB, žádný skutečný účet.
- Mez čitelnosti: při zmenšení na 2/3 (2,7 px na modul) OpenCV nepřečetlo kód s dlouhou zprávou. Při 3 px na modul přečte všechno.
  Appka kreslí 6 px na modul a zobrazuje ho na šířku 260 CSS px, což je u nejdelší zprávy asi 3,8 CSS px na modul (na telefonu 2–3× víc fyzických px).

## 2. Rešerše: jak nejrychleji ověřit platbu na účtu u ČS

Ověřeno na oficiálních stránkách 2026-12-17. Portál Erste se vykresluje JavaScriptem, proto se četl ve vestavěném prohlížeči.
Co se nepodařilo ověřit, je výslovně označeno.

### a) API České spořitelny / Erste – **doporučeno**

Katalog API ČS (<https://developers.erstegroup.com/docs/apis/bank.csas>) má tři skupiny: **PSD2**, **Prémiové** a **Veřejné**.

- **PSD2 API** (Account Information v4 a další) jsou podle FAQ „pouze pro licencované konzumenty“ (TPP s licencí ČNB).
- **Premium – Accounts API v3** je podle FAQ <https://developers.erstegroup.com/support/faq/bank.csas> pro „klienty ČS bez licence“.
  Na otázku „Jaké API mám použít pro párování plateb na vlastním účtu?“ FAQ odpovídá: Accounts API.
  - **Cena:** 300 Kč/měsíc za každý napojený účet, ale **„Zpoplatnění se netýká účtů fyzických osob (FO)“**
    (FAQ, sekce Ceny, a dokumentace API). Podnikatelský účet (OSVČ/firma) tedy platí 300 Kč/měsíc.
  - **Notifikace o transakcích (webhook):** `POST /my/accounts/{id}/notification` s `notificationUrl`. Banka pak po každé
    nové příchozí i odchozí transakci zavolá naši URL (jen HTTPS, port 443). Tělo je stejné jako jedna transakce z GET Transactions.
    Hlavička `fingerprint` nese JWT podepsaný **RS512**, ověřuje se klíčem z `GET /.well-known/jwks`. Při výpadku banka
    notifikace posílá zpětně (dokumentace API uvádí až 4 hodiny, tutoriál hodinu) a neúspěšné doručení opakuje.
    **Notifikace chodí i po vypršení refresh tokenu.** Nejvýš 10 notifikací na účet, uživatele a aplikaci.
    Zdroj: <https://developers.erstegroup.com/docs/apis/bank.csas/bank.csas.v3%2Faccounts>,
    <https://developers.erstegroup.com/docs/tutorial/csas-tutorials-accounts-list>.
  - **Transakce:** `GET /my/accounts/{id}/transactions?fromDate=…` je stránkované. Jednoznačný identifikátor je `entryReference`
    (FAQ). VS je v `remittanceInformation.structured.creditorReferenceInformation.reference` (`"VS:501"`) nebo
    v `endToEndIdentification` (`VS0250117002/SS…/KS…`). API má hodinovou kvótu volání (chyba 429).
  - **Přihlášení:** OAuth2 code grant přes `https://bezpecnost.csas.cz/api/psd2/fl/oidc/v1`. Access token platí zhruba 5 min,
    **refresh token 180 dní** (<https://developers.erstegroup.com/docs/tutorial/csas-how-to-call-api>). Souhlas se uděluje
    v George (výběr účtů).
  - **Produkce:** registrace na portálu je zdarma a sandbox vrací statická data. O produkční klíč se žádá v portálu, banka
    třetí stranu ověřuje při onboardingu (FAQ „Jakým způsobem ověřujete třetí strany?“). Na pobočku chodit netřeba (FAQ).
    **Neověřeno:** jak dlouho schválení trvá a co přesně banka u fyzické osoby, která API používá pro vlastní účet, kontroluje.
    Stránka „going to production“, na kterou FAQ odkazuje, vrací „Příručka nenalezena“.
- **Public – Transparent accounts API v3** (`https://www.csas.cz/webapi/api/v3/transparentAccounts`, sandbox na webapi.developers…):
  veřejný seznam transparentních účtů a jejich transakcí, přístup s `WEB-API-key` z portálu.
  - Transparentní účty u ČS mají i fyzické osoby: seznam <https://www.csas.cz/cs/transparentni-ucty> má 2 178 účtů,
    mezi nimi jména soukromých osob.
  - **Nevýhoda:** všechny pohyby včetně **jmen plátců** jsou veřejné, takže by se zveřejnil každý, kdo zaplatí registraci.
    Účet by navíc musel být jen pro tyto platby.
  - **Neověřeno:** cena transparentního účtu u ČS (oficiální produktovou stránku jsem nenašel; podnikatelský ceník je
    <https://www.csas.cz/banka/content/inet/internet/cs/RR_MSE.ACH..xml,pdf_IE>) a zpoždění, s jakým se pohyby na
    transparentním účtu objevují.
  - Při existenci Premium API to nemá smysl.

### b) E-mailové notifikace z George

- Podle návodu Fakturoidu <https://www.fakturoid.cz/podpora/parovani/cs> (neoficiální zdroj) se zapínají v George →
  Nastavení → Informační zprávy → Příchozí platby → Aktivovat, kanál e-mail, a jen ve webovém George. ČS dovoluje
  **jediný** e-mail pro zprávy banky, proto se doporučuje přeposílání z vlastní schránky.
- **Neověřeno z oficiálních stránek:** obsah e-mailu (VS, částka, protiúčet), odesílací doména, rychlost a poplatek.
  Stránky nápovědy George na csas.cz vracely 404.
- Automatické zpracování by bylo možné například takto:
  - **Resend inbound** (<https://resend.com/docs/dashboard/receiving/introduction>): je i ve Free plánu a nabízí subdoménu
    `<id>.resend.app`. Webhook `email.received` nese jen metadata. Tělo, hlavičky a výsledky `spf`/`dkim`/`dmarc` se načtou
    přes API (<https://resend.com/docs/api-reference/emails/retrieve-received-email>).
  - **Cloudflare Email Workers** (<https://developers.cloudflare.com/email-routing/>): zdarma, ale potřebují vlastní doménu na
    Cloudflare. Výsledky SPF/DKIM/DMARC dává jen první hlavička `Authentication-Results` od `mx.cloudflare.net`.
  - **Gmail API push** (<https://developers.google.com/gmail/api/guides/push>): potřebuje Google Cloud Pub/Sub a obnovu `watch`
    aspoň jednou za 7 dní. Nejvíc práce.
- **Pravost:** rozhodovat jen podle DMARC výsledku přijímacího serveru (DKIM zarovnaný s doménou banky v `From`).
  Přeposlání přes Gmail rozbije SPF a DKIM obvykle přežije. Formát e-mailu se může kdykoli změnit, parsování je křehké
  a e-mail je přes přeposílání pomalejší i méně spolehlivý než webhook z API. Jen **záložní varianta**, kdyby banka produkční
  přístup k Premium API nepovolila.

### c) Agregátory (AISP)

- **GoCardless Bank Account Data** (dříve Nordigen), dokumentace <https://docs.gocardless.com/bank-account-data/overview>:
  souhlas na „up to 90 days“ a banky mohou omezit dotazy až na „4 API calls per day for every account“. To je pro rychlé
  ověření nevhodné. Ceník (`/bank-account-data/pricing/`) vrací 404, pokrytí ČS je jen na Google tabulce (nenačteno),
  podle třetích stran (Fintable) ČS podporují (`CESKA_SPORITELNA_GIBACZPX`).
  **Neověřeno:** zda GoCardless ještě přijímá nové zákazníky (oficiální oznámení jsem nenašel).
- **Salt Edge** (<https://www.saltedge.com/products/account_information>): ceník 404, formulář chce název firmy.
- **Finbricks** (<https://finbricks.com>, dceřiná společnost KB SmartSolutions): ceník je jen na poptávku a smlouvu, služba
  je B2B a pro jednotlivce nevhodná.
- **Enable Banking** (<https://enablebanking.com>): ceník ani pokrytí ČS se nenačetly.
- Souhlas 180 dní: v PSD2 je běžný, ale u agregátorů jsem ho neověřil. ČS u vlastního Premium API uvádí refresh token na 180 dní.
- **Shrnutí:** agregátor znamená prostředníka, nižší frekvenci (PSD2 bez přítomnosti uživatele až 4×/den), obnovu souhlasu
  a často firmu. Pro jeden vlastní účet u ČS nemá oproti Premium API žádnou výhodu.

### d) Platební brány

Ceny jsou z veřejných ceníků 2026-12-17, bez DPH a bez smluvních slev.

| brána | měsíčně | QR / převod | karta | IČO | zdroj |
|---|---|---|---|---|---|
| GoPay | Start 12 měs. zdarma, pak 80 Kč | QR i online převod 0,95 % (500 Kč → 4,75 Kč) + 10 Kč za vyúčtování | 0,95 % | **ano** („Stačí vaše údaje a IČO“) | <https://www.gopay.com/cs/cena/>, <https://www.gopay.com/cs/> |
| Comgate | Start zdarma | převod v ČR 1 % (Profi 0,62 %) | 1 % (Profi 0,67 % + 1 Kč) | formulář chce IČ | <https://www.comgate.eu/cs/ceniky-platebni-brany> |
| ThePay | 139 Kč do obratu 250 tis. | sazba QR neověřena (sazebník je PDF) | 0,99 % | neověřeno | <https://www.thepay.eu/cs/cenove-hladiny/> |
| Stripe | 0 Kč | Pay by Bank 0,5 % + 6,50 Kč (500 Kč → 9 Kč), QR nenalezeno | EEA 1,5 % + 6,50 Kč (500 Kč → 14 Kč) | neověřeno | <https://stripe.com/cz/pricing> |

Brány potvrdí platbu okamžitě a mají ověřený webhook (v jejich API dokumentaci, tu jsem nečetl). Výplata jde na účet u ČS,
u Comgate „obvykle druhý den“. Všechny ale znamenají **IČO** (u GoPay výslovně), smlouvu a onboarding. To je otevřené
rozhodnutí uživatele (IČO, doklady), viz níže.

### e) Okamžité platby

ČNB (<https://www.cnb.cz/cs/platebni-styk/certis/okamzite-platby/>):

- převod v CZK mezi klienty českých bank proběhne „během několika málo sekund“, nonstop i o víkendech;
- přístup k okamžitým platbám má 99 % klientů bank, v říjnu 2026 tvořily asi 45 % mezibankovních převodů;
- limit jedné platby je 2,5 mil. Kč a příjemce musí přijmout až do této výše.

**Neověřeno:** stránka ČS o okamžitých platbách (adresy vracely 404). Pokud plátce pošle běžný převod, dorazí podle
zúčtování bank, typicky týž nebo další pracovní den.

Pro 500 Kč z mobilní aplikace je tedy obvyklé, že jsou peníze na účtu u ČS **do pár sekund**. Notifikace z Premium API
pak přijde hned po zaúčtování.

### Doporučení

**Premium Accounts API České spořitelny s notifikací (webhookem) do Edge Function `overeni-platby`, k tomu záložní
kontrola transakcí z pg_cron každých 10 minut.**

| kritérium | Premium API ČS | e-mail z George | agregátor | platební brána |
|---|---|---|---|---|
| rychlost | sekundy (okamžitá platba + push) | sekundy až minuty, závisí na přeposílání | hodiny (4×/den) | sekundy |
| cena | **0 Kč** na účtu FO, 300 Kč/měs. na podnikatelském | 0 Kč | neověřeno, spíš placené | ~5 Kč za platbu + měsíční poplatek |
| spolehlivost | podepsané notifikace, opakování, `entryReference` | křehké parsování, formát se může změnit | souhlas 90 dní | vysoká |
| náročnost pro jednoho člověka | jednorázová registrace a žádost o produkci, souhlas 1× za 180 dní (jen kvůli záložní kontrole) | malá, ale bez záruk | střední, často firma | IČO, smlouva, onboarding |
| osobní údaje | zůstávají v bance a v Supabase | totéž | prostředník | brána |

Když banka produkční přístup nepovolí, je záložní plán e-mail z George přes Resend inbound s kontrolou DMARC. Do té doby
stačí ruční potvrzení správcem, které dělá registrační session. Platební bránu má smysl zvážit, až bude rozhodnuto o IČO.

### Co musí uživatel sám založit nebo zapnout

Podrobně v `supabase/functions/overeni-platby/README.md`:

1. Registrace na <https://developers.erstegroup.com>. Aplikace s **Premium – Accounts API v3**, scope `siblings.accounts`,
   redirect URI. Vyzkoušet sandbox, pak **požádat o produkci**.
2. Rozhodnout, na který účet se platí: **osobní účet FO** (API zdarma) nebo podnikatelský (300 Kč/měsíc).
3. Udělit souhlas v George (autorizační odkaz) a vyměnit kód za refresh token.
4. Zjistit `id` účtu z `GET /my/accounts` a založit notifikaci na URL funkce.
5. Uložit Supabase secrets: `CS_WEB_API_KEY`, `CS_ACCOUNT_ID`, `CS_CLIENT_ID`, `CS_CLIENT_SECRET`, `CS_REFRESH_TOKEN`,
   `CRON_SECRET`, volitelně `OWNER_EMAIL` a `RESEND_API_KEY` (už existují kvůli `zadost-o-pristup`).
6. Nasadit `supabase functions deploy overeni-platby --no-verify-jwt` a v SQL editoru zapnout pg_cron (SQL je v README).
7. Za 180 dní obnovit souhlas. Webhook funguje dál, vypadne jen záložní kontrola, a funkce to zapíše do logu.

## 3. Edge Function `supabase/functions/overeni-platby`

- `index.ts` (Deno) má dvě cesty:
  - **Webhook z ČS:** chybí `fingerprint` → 403. Neplatný podpis → 403; klíče se jednou zkusí znovu stáhnout (nejvýš
    jednou za 5 min, kdyby banka vyměnila klíč). Zpracovává se **jen podepsaný obsah JWT**, tělo požadavku se ignoruje.
    Notifikace k jinému účtu než `CS_ACCOUNT_ID` se ignorují. Odpověď je jen `{ok:true}`, podrobnosti jdou do logu.
  - **Cron:** hlavička `x-cron-secret` se porovnává v konstantním čase. Funkce načte transakce za poslední 3 dny
    (+1 den kvůli UTC) přes refresh token a stejně je spáruje.
  - Chyba → 500, banka notifikaci zopakuje a cron dopáruje.
- `parovani.js` (čistý modul, testuje se v prohlížeči):
  - `zTransakceCs()` převede transakci ČS na jednotný tvar: `bankovni_id = 'cs:' + entryReference`, směr, stav BOOK, částka,
    měna, VS, VS ze zprávy, plátce, zpráva.
  - `vyhodnot()` rozhodne zaplaceno, kontrola, ignorovat nebo duplicitní.
  - `overFingerprint()` ověří RS512 přes WebCrypto, přijme oba tvary payloadu z dokumentace (`{accountId, transaction}`
    i transakci přímo) a timestamp v okně 5 h.
- `zapis.js`:
  - PATCH `platby?id=eq.X&stav=eq.ceka&bankovni_id=is.null` → `stav='zaplaceno'`, `zaplaceno_at`, `zdroj_overeni='banka'`,
    `bankovni_id`. Unikátní `bankovni_id` a podmínka v PATCH brání dvojímu započtení i při souběhu webhooku a cronu.
  - Když PATCH nezmění nic, funkce zjistí, zda tutéž transakci nezapsal souběžný běh (duplicitní), jinak jde platba ke kontrole.
- Pravidla:

  | situace | výsledek |
  |---|---|
  | VS a částka sedí | zaplaceno |
  | přeplatek | zaplaceno + kontrola `preplatek` (rozdíl vrátit ručně) |
  | nedoplatek | jen kontrola `nedoplatek`, platba čeká |
  | bez VS, ale 10místný VS ve zprávě | zaplaceno + kontrola `vs_ve_zprave` |
  | bez VS / neznámý VS a částka = cena nebo slovo „výkres/registrace“ ve zprávě | kontrola `chybi_vs` / `neznamy_vs` |
  | jiná příchozí platba na osobní účet (výplata apod.) | **ignoruje se**, nikam se neukládá |
  | VS už zaplacen jinou transakcí | kontrola `zaplaceno_dvakrat` |
  | ručně potvrzená platba bez bankovního id, pak přijde z banky | kontrola `uz_potvrzeno_rucne` |
  | zrušená platba | kontrola `platba_zrusena` |
  | jiná měna | kontrola `jina_mena` |
  | stejná transakce znovu (opakovaná notifikace, cron) | duplicitní, bez zápisu |

- Kontrola = řádek v `platby_kontrola` (jednou na `bankovni_id` + důvod) a e-mail správci přes Resend (`OWNER_EMAIL`).
  Když tabulka chybí, pošle se jen e-mail, a jen z webhooku (cron by tutéž platbu hlásil každých 10 minut).
- VS se porovnává bez nul zleva (banky VS doplňují nulami) a částky v haléřích.

### Požadavky na registrační session (nic z toho jsem nevytvářel)

1. Tabulka **`platby_kontrola`**: `bankovni_id text`, `platba_id uuid`, `duvod text`, `castka`, `mena`, `vs`, `datum`,
   `data jsonb`, `vytvoreno`, `vyreseno_at`, `poznamka`, `unique (bankovni_id, duvod)`, RLS bez politik. Přesné SQL je
   v README funkce.
2. `ma_pristup` se odvodí ze `platby.stav = 'zaplaceno'` (trigger nebo pohled). Funkce mění jen `platby`.
3. `platby.vs` je 10 číslic. Funkce hledá obě podoby (s nulami i bez).
4. Obrazovka platby volá `PlatbaQR.zobraz(el, {iban, castka: 500, vs, zprava: 'Registrace Vykresy do CAD'})`. IBAN příjemce
   přijde z konfigurace nebo z `zalozit-platbu`, ne z repa. Do `index.html` přidat `js/lib/qrcode-generator.js`
   a `js/platba_qr.js` (s `?v=`) a spustit `nastroje/zvys_verze.py`.

## Slepé uličky a poznámky

- Portál developers.erstegroup.com i nápověda csas.cz se vykreslují JavaScriptem a obyčejné stažení vrátí jen titulek.
  Proto se četly ve vestavěném prohlížeči (cookies odmítnuty). Několik oficiálních adres ČS vrací 404 (nápověda George,
  okamžité platby, „going to production“).
- Dev server `app` na portu 8765 držela jiná session a servírovala jinou kopii repa. Proto lokální konfigurace `app-qr`
  na portu 8767; `.claude/launch.json` se necommituje.
- Simulovaná DB nejdřív vracela 409 i při UPDATE nula řádků. Skutečný Postgres nic neporuší, takže se netestovala správná
  větev souběhu. Opraveno; souběh teď končí výsledkem `duplicitni/zapsano_soubezne`.
- Deno ani Node na PC nejsou. Typy v `index.ts` proto nikdo nekontroloval, logika je v JS modulech a ty jsou otestované.

## Příprava pro další práci

- Po získání produkčního klíče ověřit na skutečné platbě:
  - skutečný tvar `notificationBody` (dokumentace ukazuje dva);
  - kde ČS posílá VS u příchozí okamžité platby (`structured` nebo `endToEnd`);
  - token endpoint `…/oidc/v1/token` s `grant_type=refresh_token` (z dokumentace, neověřeno voláním);
  - že JWKS obsahuje `n`/`e` (schéma JwkKey je má).
- Ukázkový `fingerprint` z dokumentace se nedá ověřit bez produkčního JWKS (potřebuje API klíč). Test proto používá vlastní pár
  klíčů RSA a ověřuje stejný algoritmus.
- Obnova refresh tokenu po 180 dnech: zvážit připomínku správci e-mailem asi 14 dní předem (datum souhlasu uložit do secrets
  nebo tabulky).
