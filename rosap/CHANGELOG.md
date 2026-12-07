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

## 0.1.32 – ruční modulární distribuce a sjednocení vzhledu

- Přepracovaný kandidát: tři hlavní záložky (Přehled, App / Projekty, Distribuce), místní přehled rozdělen do panelů, společná evidence App / Projektů. Metadata balíčků, zachování samostatných verzí a potvrzovaná aktualizace pouze podporovaného instalačního pilotu Guest; jiné formáty pouze ke stažení. Úplná konfigurace všech panelů a univerzální instalace nejsou dokončeny.

- Nový klient volitelných modulů `distribution` a `development_upload`: seznam autorizovaných souborů, stažení s kontrolou integrity, nahrání zdrojového archivu/checkpointu s potvrzením serveru.
- Privátní místní úložiště po připojeních, záloha změněného souboru, stažení místních archivů z UI; žádná změna oprávnění mapování HA. Vývojový zdroj lze číst ze stávajícího místního vývojového adresáře.
- Export zdrojů běžící aplikace a zdrojového checkpointu, ruční profil YAML/JSON, historie 200 výsledků. Nepřenáší provozní databáze; bezpečnostní kontrola správce zůstává povinná.
- Tyrkysová navigace, kompaktní panely s +/−, barvy tabulek pro světlý a tmavý režim; známé neimplementované serverové sekce sbaleny pod Další funkce. Existující menu, YAML editor a autorizace zachovány.
- Žádné automatické přenosy, instalace, plánovač ani restart Core. Ověření na živém HA a vzdáleném API následuje.

## 0.1.31 – modulární API
- Import připojovacího JSON/YAML ROSAP Web, ruční URL, klíč a identita lokality. GET manifest, ověření identity, monitoring. Starší TEST zachován. Bez synchronizace dat.

## 0.1.30 – kompaktní tabulka API
- Jednořádkový přehled, editace po výběru akce, minimální šířka tabulky a vodorovný posuv na úzkých displejích. Klíče a monitoring beze změny.

## 0.1.29 – monitoring vzdálených testovacích API
- Více připojení, místní migrace původního klíče, souhrn v hlavičce, průběžná kontrola jednoho syntetického záznamu. Interval 60–3600 s, nejvýše 20 služeb, jeden požadavek současně.
- Tři chyby znamenají výpadek; historie až 200 událostí; volitelné oznámení HA při výpadku a obnově.
- Bez automatické synchronizace ostrých dat. Původní navigace a grafické styly zachovány. Provozní ověření následuje.

## 0.1.28 – diagnostika API a konfigurace v banneru
- Testovací GET a POST mají jednotnou dávku 1–100; stav rozlišuje uložení a skutečný výsledek testu. HTTP, odezva a bezpečná diagnostika bez klíčů nebo obsahu odpovědi.
- YAML/JSON synchronizace a diagnostiky se otevírá přímo v původním banneru. Konfigurovatelný typ karty remote_api; místní klíč zůstává mimo YAML.
- Zachován vzhled, navigace, ostatní funkce a formát místní konfigurace. Pouze ruční syntetické testy; bez automatické synchronizace.
- Provozní ověření v HA následuje.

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

## Doplnění 0.1.16 – Přehled a zálohy
- Identita je první panel Přehledu. Všechny bannery při vstupu do záložky a návratu přes historii jsou sbalené; při chybě identity se nabídne ruční nastavení bez automatického otevření.
- Přehled čte systémový disk Supervisor /host/info a samostatné statistiky Core a Supervisoru (nejde o celkovou CPU/RAM zátěž hostitele). Nedostupné hodnoty nejsou odhadovány.
- Samostatný sbalovací panel záloh: seznam /backups/info, filtr umístění, volba sloupců, počet a součet evidovaných velikostí. Stažení místní kopie TAR přes Supervisor, po potvrzení, jednorázový token vázaný na ověřeného místního správce HA Ingress s platností 60 s; opakované použití odmítnuto. Zálohy pouze v cloudu nebo na síťovém úložišti stahujte nativním rozhraním HA. Žádné mazání, vytváření, obnovování ani odesílání záloh.
- Bez nových systémových oprávnění oproti předchozí 0.1.16. Test syntaxe Python/JS/YAML a simulace seznamu záloh a jednorázových oprávnění OK; skutečný Supervisor, velké přenosy přes Ingress a grafické zobrazení v testovací instalaci dosud neověřeny.

## 0.1.16 – přehlednější rozhraní a společná identita
- Identita místního serveru je dostupná v Přehledu, Serverech, Aplikacích a projektech a Nastavení ROSAP (ověřený správce HA Ingress). Ruční nastavení, YAML i JSON používají stejný existující validační a ukládací mechanismus. UUID se nemění, změna inicializovaného prefixu je odmítnuta.
- Podzáložky Aplikace a Poštovní účty; počty IMAP/SMTP, datum načtení, filtrování typu, výběr sloupců pro aktuální zobrazení, výraznější akce. Při chybě identity se rozbalí její formulář. Export zůstává úplný, bez hesel, nezávislý na filtru.
- Výchozí sbalení konfigurovaných bannerů a diagnostiky. Pokročilý editor rozložení není editorem identity.
- Žádná nová systémová oprávnění oproti 0.1.15, žádný import integrací, automatický přenos ani restart Core. Provozní a grafické ověření v testovací instalaci dosud neprovedeno.

## 0.1.15 – offline evidence poštovních účtů

- Ruční místní přehled a export evidence bez hesel kompatibilní s ROSAP Web 0.1.21.
- Nový read-only mount HA konfigurace; export pouze přes ověřený HA Ingress správce.
- Nový banner standardně sbalený, soukromé zdroje rovněž sbalené.
- Žádný import účtů, přenos hesel ani online synchronizace.
- Test syntaktický a s umělými záznamy proti skutečnému PHP parseru Web 0.1.21; provozní test neproveden.

## 0.1.14

- Pilot aktualizace ROSAP Guest 0.1.14 → 0.1.15, pouze konkrétní archiv ověřený SHA-256.
- Místní nahrání / použití staženého archivu, kontrola podmínek, záloha zdrojů, potvrzení aktualizace s HA zálohou a kontrola stavu.
- Rozšířené oprávnění local_apps:rw a Supervisor manager. Operace pouze přes HA Ingress správce. Bez restartu Core. Provozní test čeká.

## 0.1.13

- Soukromá úložiště: tabulka zdrojů, oddělený editor, viditelné výsledky operací a podrobnosti stažení.
- Oddělení konfigurace zdroje od rozložení záložky. Bez automatické instalace.

## 0.1.12

- Rebind startup diagnostics and private sources after asynchronous navigation.
- Show real readiness results and local history of observed versions; unknown prior versions remain unknown.
- Consistent administration form styling. No automatic installation or HA restart.

## 0.1.11 – startup readiness

- Local startup diagnostics and administrator-only location editor (manual / YAML / JSON).
- Preserve existing local identity; no automatic installation or HA restart.

## 0.1.11
- Soukromá HTTPS úložiště v Aplikace a projekty; ruční a YAML/JSON konfigurace, lokální klíče, ruční stažení s SHA-256. Bez automatické instalace.

## 0.1.10.4
- Volitelné mapování vlastního portu přes Supervisor, diagnostika bez zvýšení oprávnění.
- Zachování původních voleb pro kompatibilitu.

## 0.1.10.1 TEST

- Schvalene logo ROSAP HA, hlavicka, prihlaseni a PWA ikony.
- Beze zmen autentizace, konfigurace a monitoringu.

## 0.1.9.4 TEST

- Copy complete funkce directory into image; verify renderer import at startup.
- Fall back to valid shared/default view when local YAML is invalid.
- Show configuration warning and return HTTP error page instead of dropping request.

## 0.1.9.3 TEST
- Společný vykreslovač karet, YAML/JSON editor všech hlavních záložek.
- Evidence a ovládací prvky nastavení jako konfigurovatelné karty; přehled zůstává prázdný.
- Síťové měření a autorizace beze změny.

## 0.1.9.2
- Serverové karty řízené YAML, kompaktní tabulka, převod YAML/JSON v editoru.
- Zachován monitoring a evidence.

## 0.1.9.1
- Okamžité měření po uložení evidence, automatická aktualizace výsledků a odstranění nefunkčních sekcí ze serverů.

## 0.1.9 TEST
- Místní evidence vzdálených serverů, ruční zadání/YAML, HTTP monitoring. Vyhledávání a autorizace zatím neimplementovány.

## 0.1.8.6
- Read-only Tailscale reachability analytics in Servers.

## 0.1.8.5

- Separate platform, server and project UI scopes.
- Move server and project domain cards without changing stored YAML or order IDs.
- Add nested server placeholders; no networking or authorization changes.
- Leave overview unchanged.

## 0.1.8.4

- Centralize layout editing under Nastavení ROSAP only.
- Preserve all available layout groups and existing local ordering.
- Leave YAML editing and server identity unchanged.

## 0.1.8.3

- One collapsible local server group, titled by location.
- Independent collapsed identity, system information, applications, integrations and diagnostics sections.
- No networking or authorization changes.

## 0.1.8.2

- Collapsible installation identity and current server panels, open by default.

## 0.1.8.1

- Display installation identity before local server information.
- Show location and prefix first.

## 0.1.8

- Persistent installation identity activated.
- Local location options and idempotent local registry entry.
- Admin-only identity display.
- No remote permissions, ports or synchronization enabled.

## 0.1.7

- Automatic local server information.
- Supervisor API default role.
- Background data refresh.
- Server information diagnostics.

## 0.1.5

- Administrator-only YAML editing.
- User-bound page and editor sessions.
- Server-side authorization on every write.
- Validation and explicit save confirmation.
- Local configuration and automatic backup.
- Unsaved changes protection.
- Asynchronous navigation integration.

## 0.1.4

- Administrator-only read-only YAML panel.
- YAML clipboard support.
- Ingress authorization diagnostics.
- Asynchronous navigation preserved.
- Mobile repaint fix preserved.
- Web configuration writes remain disabled.

## 0.1.3

- Experimental mobile repaint fix.
- Visibility and viewport checks.
- No additional network requests.
- Existing asynchronous navigation preserved.

## 0.1.2

- Compact mobile navigation in one row.
- Clickable ROSAP header.
- Asynchronous navigation.
- Static asset caching.
- Versioned static asset URLs.
- Reduced duplicate YAML validation.
- Disabled editor assets are not loaded.
- Existing desktop layout preserved.

## 0.1.1

- Responsive desktop tabs and mobile square tiles.
- Configurable navigation order.
- Separate desktop and mobile layouts.
- Unified application and project registry.
- Server-based and item-based registry views.
- Persistent installation identity foundation.
- YAML configuration management.
- Persistent layout configuration and backups.
- Ingress authorization diagnostics.
- Web-based configuration writes remain disabled.
- Multi-server synchronization is not enabled yet.

# Changelog

## 0.1.0

- Initial ROSAP application.
- Home Assistant App Store metadata.
- Administrator-only Ingress.
- Independent application container.

## 0.1.10
- Nová konfigurovatelná záložka Správci: místní samostatné účty, vytváření, změna hesla a odstranění výhradně přes autorizovaný HA Ingress.
- Volitelný samostatný HTTPS přístup na 8449 (výchozí vypnuto, port nezveřejněn). Vyžaduje certifikát /ssl/fullchain.pem a /ssl/privkey.pem pro odpovídající DNS název.
- PWA manifest, ikony a service worker bez ukládání soukromých dat do offline cache. Vlastní přihlášení, omezení pokusů, scrypt a odvolatelné časově omezené relace.
- Účty nejsou synchronizovány a nemění administrátory HA; samostatný účet má plný přístup správce ROSAP. Testovací a ostré instance zůstávají oddělené.
- Lokální HTTP a HTTPS testy prošly; reálné nasazení na HA a instalace PWA dosud neověřeny.

## 0.1.10.2
- Místní YAML konfigurace samostatného HTTPS přístupu a diagnostika certifikátů. Interní port 8449; mapování spravuje HA.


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
