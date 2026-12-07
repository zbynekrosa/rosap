## 0.1.37 – katalog a náhled mapování

Přehled datových zdrojů a detail tabulek odděleny, povolení vlastních dat odděleno od vzdáleného katalogu. Po úspěšném načtení se ověřená identita zobrazuje v přehledu a výběru připojení. Náhled mapování vzdálených polí a místních sloupců pouze v prohlížeči; bez uložení, přenosu hodnot či zápisu. Další zdroje vyžadují adaptér.

## 0.1.36 – oprava načítání katalogu

Obsluha katalogu se inicializuje také po změně záložky; prázdný výběr zobrazí hlášení. Bez změny oprávnění nebo databází.

## 0.1.35 – datový katalog, etapa 1

Lokální inventura SQLite pouze pro čtení; volitelné načtení autorizovaného vzdáleného katalogu přes existující HTTPS API. Žádné zpřístupnění místní databáze, zápis dat ani automatická synchronizace. Další databáze a externí zařízení vyžadují adaptér.

## 0.1.34 – pracovní prostory projektů a distribuce

- Globální schéma propojení před hlavní navigací v administraci HA Ingress. Zobrazuje místní identitu, SQLite a poslední ověřený kontakt připojení, nikoli potvrzení identity vzdálené aplikace.
- App / Projekty: pouze podzáložky evidovaných místních projektů, ROSAP HA automaticky přiřazen k nastavené místní identitě; přidání přes + ručně nebo z povoleného katalogu. Přidání neznamená instalaci. Databázový panel přesunut do ROSAP HA.
- Distribuce: dvě poloviny Připojení a Distribuce a synchronizace dat. Výběr oblastí omezuje vzdálená oprávnění; výchozí kompatibilita zachována. Profily projektů a přímé HTTPS zdroje se konfigurují zde. Pracovní přenosy jsou v podzáložkách projektů.
- Neveřejný upload zdrojů a checkpointů podle oprávnění Web API; přímý upload instalačních balíčků a dokumentace není podporován. Společná dokumentace se zobrazuje v ROSAP HA. Obecné instalace a automatická synchronizace nejsou implementovány; pouze stávající omezený pilot Guest. Přímé HTTPS zdroje vyžadují SHA-256 a nepodporují přesměrování.
- Existující SQLite schéma a poštovní moduly zachovány, žádná změna Supervisor slug. Historie využívá stejnou databázi, konfigurace připojení zůstává privátní. Prázdný panel historie lze přesunout do Dalších funkcí; obecné připínání všech panelů není dokončeno. Starší nejednoznačně označené soubory zůstávají k ruční kontrole. Žádné automatické zveřejnění ani restart Core.

## 0.1.33 – ROSAP HA: jednotná provozní SQLite

- Místní provozní databáze `/data/evidence/rosap_ha.sqlite3`: původní registry `items`, `servers`, `assignments`, historie souborových přenosů včetně metadat balíčků, historie změn dostupnosti API, historie spuštění, seznam monitorovaných serverů, ručně načtené statistiky. Vnořená metadata jsou zachována jako JSON v jednotlivých SQLite řádcích; vybraná pole přenosů jsou indexována. Žádné druhé aktivní JSON úložiště těchto evidencí.
- Při prvním spuštění se původní databáze zkopíruje bezpečným SQLite backup API. Jednorázový transakční import původních čtyř JSON evidencí, kontrola počtů a integrity, migrační značky. Původní soubory zůstávají nedotčené jako záloha. Při chybě se provozní zápisy nespustí. Návrat na starou verzi po nových zápisech není zpětná synchronizace.
- Přehled → Databáze ROSAP HA: tabulky, počty, velikosti podle dostupnosti dbstat, rychlá kontrola integrity a vazeb, historie migrace, ruční místní konzistentní SQLite záloha. Omezení: 30 ručních záloh, bez automatického mazání nebo obnovy. Provozní data nejsou zdrojový checkpoint.
- Limity: přenosy 10 000 (bez tichého mazání), API výpadky/obnovení 200, historie verzí spuštění 30, monitorované servery 32, ruční statistické snímky 1 000. Balíčky se evidují prostřednictvím existujících úspěšných přenosů, vzdálený katalog zůstává autoritativní.
- Identifikátory produktů `rosap_ha`, `rosap_guest`, `rosap_web`, `rosap_crm`, `rosap_re2shop`, `rosap_aukce`. Známé jednoznačné starší identifikátory položek registry se migrují při zachování UUID a vazeb. Kolize se neslučují automaticky. Technický Supervisor slug `rosap`, adresář doplňku a stávající kompatibilní API/protokolové identifikátory zůstávají kvůli kontinuitě instalace. Samostatný autentizační prostor se nemění.
- Konfigurace YAML/JSON, klíče, autentizace, identity, instalační soubory a již existující poštovní funkce beze změny. Bez zásahu do systémové DB Home Assistantu, bez nové vzdálené služby, automatického uploadu, synchronizace databázových souborů či restartu Core. Skutečné nasazení na HA ještě neověřeno.

## 0.1.32 – volitelné přenosy souborů

**Aktuální navigace:** Přehled, App / Projekty, Distribuce. Nabídka a stažené balíčky jsou v App / Projekty; připojení a vývojové přenosy v Distribuci. Balíčky se ukládají odděleně podle cíle a hashe. Deklarace operace není oprávnění k libovolné instalaci; pouze stávající ověřený pilot aktualizace Guest je dostupný po kontrolách a výslovném potvrzení. Ostatní balíčky lze stáhnout. Historie uchovává až 10 000 záznamů, rozhraní zobrazuje posledních 200; po dosažení limitu se nové přenosy zastaví.

Nastavení ROSAP HA → Synchronizace → Distribuce a přenos souborů (místní správce HA Ingress). Připojte kompatibilní modulární HTTPS API vlastní URL a klíčem. Načtěte povolené soubory a projekty. Povolení čtení a zápisu spravuje vzdálený server nezávisle. Bez připojení zůstává ostatní aplikace funkční.

- Ruční stažení dokumentů nebo schválených balíčků do `/data/rosap-transfers/<ID připojení>/downloads/` s volitelným relativním podadresářem, kontrolou velikosti a SHA-256 a zálohou původního obsahu. Nejde o instalaci ani zápis do konfigurace HA.
- Ruční nahrání vybraného ZIP, TAR nebo TAR.GZ z privátního úložiště připojení či místního vývojového adresáře odvozeného z nakonfigurovaného prefixu. Vyžaduje kontrolu obsahu správcem a potvrzení, že neobsahuje citlivé údaje. Serverové oprávnění k projektu musí být aktivní.
- Export běžícího zdrojového stromu nebo zdrojového checkpointu do privátního úložiště; checkpoint není záloha provozního stavu. Základní metadata jsou přibalena bez místních údajů. Místní soubory lze stáhnout v rozhraní.
- Jedno uložené ruční nastavení cest a metadat na připojení, ručně nebo YAML/JSON. Historie posledních 200 operací, včetně času, výsledku a kontrolního součtu. Žádné automatické přenosy, plánovač, instalace nebo restart HA Core.
- Maximální přenos 32 MiB (server může nastavit nižší limit); archivy se nespouštějí ani nerozbalují. Vnořené archivy a známé citlivé typy souborů jsou odmítnuty. Kontrola není zárukou anonymizace. Soubory a revize se nemažou automaticky.

Grafika sjednocena do kompaktního stylu s tyrkysovou aktivní navigací, světlým/tmavým režimem a sbalenými panely. Jednoznačně neimplementované sekce serveru jsou pod Další funkce. Provozní ověření po aktualizaci je nutné.

## 0.1.31 – modulární API
- Volitelné připojení k administrátorem zvolenému HTTPS API, ručně nebo prostřednictvím JSON/YAML. GET manifest, ověření identity a monitoring. Žádné automatické přenosy dokumentace či kontaktů. Starší TEST zachován.

## 0.1.26 – zjednodušení Nastavení ROSAP HA
- Další nastavení je výchozí zavřený banner s odkazy Domény a webové adresy a Distribuční repozitáře pod sebou.
- Synchronizace a Diagnostika ROSAP HA jsou vlastní zavřené bannery; diagnostika zobrazuje existující kontrolu oprávnění. Synchronizace nepřidává nový synchronizační mechanismus.
- Samostatná aplikace a pravidla vývojového prostředí, zabezpečení a zálohování odstraněny z nabídky Nastavení; jejich soubory, přímé adresy, existující konfigurace a provozní funkce zachovány. Editor pořadí nabízí nové bannery. YAML/JSON editor zůstává dole.
- Starší místní či sdílené YAML s původním bannerem Nastavení platformy se převádí při čtení, bez automatického přepisu souboru. Pošta, ROSAP Web a ROSAP Guest beze změny. Bez restartu Core.
- Lokální test syntaxe a vykreslení; provozní ověření v HA následuje.

## 0.1.23 – SMTP příjemci

Šifrovaný export v3 zahrnuje adresu a název SMTP příjemců; import v2 je nadále čitelný, ale bez příjemců. Nový export je nutný pro jejich doplnění. Existující účty se nepřepisují; chybějící příjemci se doplňují standardním HA subentry flow. Existující příjemci se nemění. Entity vytváří HA; názvy entity_id a automatizace se nepřenášejí. Provozní ověření subentry API dosud neprovedeno.

## 0.1.22 – šifrovaný offline přenos IMAP/SMTP (první provozní ověření)
- Zachován kompaktní vzhled 0.1.21; nový výchozí zavřený banner v Aplikace a projekty → Poštovní účty.
- Export jednotlivé adresy nebo všech aktivních podporovaných konfigurací, včetně hesel, pouze správce místního HA Ingress. AES-256-GCM, Scrypt N=131072/r=8/p=1, náhodná sůl a nonce, přenosové heslo minimálně 16 znaků. Soubor .rosapmail obsahuje Base64 šifrovaného formátu, ne prostý JSON. Nepublikovat na GitHub ani nenahrávat na ROSAP Web.
- Náhled bez hesel, výběr řádků a potvrzení místní identity; standardní Config Flow podle schématu Home Assistant 2026.12.0. SMTP má povinné options a verify_ssl; IMAP vyžaduje heslo. Kontrola dynamického schématu před odesláním. Žádné přímé změny core.config_entries. Zachované účty, včetně zakázaných, se nepřepisují.
- Po nejasném výsledku se další pokus stejného účtu zablokuje lokálním záznamem /data/mail_transfer_receipts.json bez hesel. Po ověřeném zamítnutí a ukončení formuláře lze znovu zkusit. Úmyslně bez automatického mazání záznamů. Původ při dalším šifrovaném exportu se zachová, pokud HA vrátí identifikátor vytvořené integrace; jinak je uvedena místní lokalita. Běžná evidence bez hesel zůstává beze změny. Pokročilé SMTP podintegrace, uživatelské entity a automatiky se nepřenášejí.
- Podporovány IMAP TLS/993 a SMTP TLS/STARTTLS s ověřením certifikátu, známá schémata verze 1.1; neznámé parametry blokují export. Limit 200 konfigurací a přibližně 300 kB před Base64. Přenos pouze přes důvěryhodné HTTPS přihlášení HA. Neobsahuje vzdálené zadávání příkazů ani instalaci Guest/Web.
- Lokálně ověřena syntaxe Python a JS, autentizované šifrování, odmítnutí změněného souboru a chybného hesla, modelové zakládání obou integrací, duplicitní a zakázané účty, blokování nejasného výsledku, ochrana cílové identity. Docker build ARM64, skutečný Core Config Flow s heslem a doručení zpráv dosud neověřeny. Nejprve přenést jedinou skutečnou adresu a prověřit IMAP/SMTP v HA. Žádný restart Core.

## 0.1.18 – oddělení importu a exportu evidence
- Dva výchozí zavřené bannery. V1 zůstává pro ROSAP Web 0.1.22; V2 přidává zdrojovou a místní lokalitu ke každému řádku, ID a označení prvního evidovaného původu. Historický původ staršího V1 není doložen.
- Import JSON pouze porovnává s místním HA, cílová identita je určena serverem. Žádné zápisy do integrací, hesla, trvalé uložení původu importovaných účtů nebo přímé API webu. Tyto funkce vyžadují navazující vývoj.
- Bez nových systémových oprávnění.

## 0.1.17 – sjednocení rozhraní
- ROSAP HA v levém panelu; jednotný nadpis stránky, společné barvy a zavřené rolovátko identity. Přehled obsahuje souhrn místního serveru z existující diagnostiky. Bez změny oprávnění nebo operací se zálohami.

# ROSAP

Version 0.1.18

Application and project manager
for Home Assistant.

Features:

- Responsive desktop and mobile interface.
- Five navigation tabs in one row.
- Clickable header opens the overview.
- Asynchronous navigation.
- Browser caching of static assets.
- Unified application and project registry.
- Ingress authorization diagnostics.

Local identity and registry setup: configure location_name and location_prefix in app options. Remote pairing and synchronization remain disabled.

## Installation pilot
HA Ingress administrators only: upload the approved ROSAP Guest 0.1.15 archive, check prerequisites, stage sources, explicitly confirm update with Supervisor backup, then verify installed state. No fresh install, arbitrary package, dependency installation or HA Core restart. This release adds read-write local_apps and Supervisor manager permissions; live testing pending.

## Offline evidence poštovních účtů (0.1.15)
Aplikace a projekty → Poštovní účty – offline evidence. Pouze místní HA Ingress správce; ruční načtení a stažení úplného JSON `rosap-mail-inventory-v1` pro ROSAP Web 0.1.21. Nepřenáší hesla ani zprávy; soubor přesto obsahuje osobní údaje. Vyžaduje nastavenou identitu lokality. Nové mapování `homeassistant_config` je pouze pro čtení, avšak zpřístupňuje aplikaci celý konfigurační adresář HA; exportér čte pouze `.storage/core.config_entries`. Nepřepisuje jej. Při neznámé aktivní konfiguraci export zastaví, aby nevznikl neúplný přehled. Zakázané integrace nejsou zahrnuty. SMTP je identifikováno adresou odesílatele, IMAP přihlašovací adresou. Jde o vývojový pilot, nikoli šifrovaný export přihlašovacích údajů ani import účtů. Web 0.1.21 zpracovává evidenci pouze dočasně. Funkčnost na skutečném HA vyžaduje ověření.

## 0.1.16 – přehlednější rozhraní a společná identita
- Identita místního serveru je dostupná v Přehledu, Serverech, Aplikacích a projektech a Nastavení ROSAP (ověřený správce HA Ingress). Ruční nastavení, YAML i JSON používají stejný existující validační a ukládací mechanismus. UUID se nemění, změna inicializovaného prefixu je odmítnuta.
- Podzáložky Aplikace a Poštovní účty; počty IMAP/SMTP, datum načtení, filtrování typu, výběr sloupců pro aktuální zobrazení, výraznější akce. Při chybě identity se rozbalí její formulář. Export zůstává úplný, bez hesel, nezávislý na filtru.
- Výchozí sbalení konfigurovaných bannerů a diagnostiky. Pokročilý editor rozložení není editorem identity.
- Žádná nová systémová oprávnění oproti 0.1.15, žádný import integrací, automatický přenos ani restart Core. Provozní a grafické ověření v testovací instalaci dosud neprovedeno.


## Doplnění 0.1.16 – Přehled a zálohy
- Identita je první panel Přehledu. Všechny bannery při vstupu do záložky a návratu přes historii jsou sbalené; při chybě identity se nabídne ruční nastavení bez automatického otevření.
- Přehled čte systémový disk Supervisor /host/info a samostatné statistiky Core a Supervisoru (nejde o celkovou CPU/RAM zátěž hostitele). Nedostupné hodnoty nejsou odhadovány.
- Samostatný sbalovací panel záloh: seznam /backups/info, filtr umístění, volba sloupců, počet a součet evidovaných velikostí. Stažení místní kopie TAR přes Supervisor, po potvrzení, jednorázový token vázaný na ověřeného místního správce HA Ingress s platností 60 s; opakované použití odmítnuto. Zálohy pouze v cloudu nebo na síťovém úložišti stahujte nativním rozhraním HA. Žádné mazání, vytváření, obnovování ani odesílání záloh.
- Bez nových systémových oprávnění oproti předchozí 0.1.16. Test syntaxe Python/JS/YAML a simulace seznamu záloh a jednorázových oprávnění OK; skutečný Supervisor, velké přenosy přes Ingress a grafické zobrazení v testovací instalaci dosud neověřeny.


### 0.1.19 – přímá evidence
Ruční přenos evidence přes HTTPS na ROSAP Web 0.1.23, místní klíč, vyčištění náhledu a akce podrobnosti/skrytí. Bez hesel a bez změn integrací. Provozní ověření dosud neprovedeno.


### 0.1.20 – kontrola připravenosti (diagnostická etapa)
Kontrola nabídky konfiguračních flow IMAP/SMTP přes místní Core API a počtu aktivních konfigurací. Čtení není důkaz oprávnění k založení. Import integrací a přenos hesel zatím blokovány. Žádné zápisy do HA, nové systémové oprávnění ani restart.

### 0.1.21 – ověření Config Flow v kontrole připravenosti
- Místní správce spouští a ukončuje pouze IMAP/SMTP konfigurační formuláře bez zadávání údajů.
- HTTP 401/403 je odmítnutí oprávnění, nikoli absence integrace.
- Akce otevře standardní správu integrací HA; žádné pomocné účty nejsou nutné.
- Šifrovaný export a skutečný automatický import dosud nejsou dostupné.

### 0.1.21 – kompaktní vzhled
- Jemnější fialové rámečky, menší navigace, nadpisy, mezery a tabulky; mobilní ovládání zachováno. Beze změn importu, oprávnění a chování bannerů. Grafické ověření na HA dosud neprovedeno.


## 0.1.24 – sjednocení poštovních účtů
Čtyři bannery (web, připravenost, export, import) a společná místní tabulka. Výběr více účtů pro soubor. Web zatím pouze úplná evidence bez hesel; šifrovaná distribuce webem čeká na aktualizaci webu. Import lokálního šifrovaného souboru včetně SMTP příjemců zachován. Cíl určuje místní HA.


### 0.1.25 – uspořádání a poštovní evidence
- Přesun údajů místního serveru do Přehledu; výchozí zavřeno.
- Stávající editor pořadí rozšířen o karty YAML, Přehled, podzáložky aplikací a poštovní bannery.
- Místní poštovní účty – export, výběr přímo v tabulce, obnovení po importu.
- Původ z ověřené historie importu podle ID integrace.
- Mazání, nahrazení a změna hesel účtů nejsou součástí ROSAP HA. Po importu probíhá kontrola stavu načtení integrace a evidence SMTP příjemců; skutečné doručení ani entity se automaticky netestují. Šifrovaný webový přenos zůstává nedostupný.
