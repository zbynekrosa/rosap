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
- Žádná nová systémová oprávnění oproti 0.1.15, žádný import integrací, automatický přenos ani restart Core. Provozní a grafické ověření na APCI dosud neprovedeno.


## Doplnění 0.1.16 – Přehled a zálohy
- Identita je první panel Přehledu. Všechny bannery při vstupu do záložky a návratu přes historii jsou sbalené; při chybě identity se nabídne ruční nastavení bez automatického otevření.
- Přehled čte systémový disk Supervisor /host/info a samostatné statistiky Core a Supervisoru (nejde o celkovou CPU/RAM zátěž hostitele). Nedostupné hodnoty nejsou odhadovány.
- Samostatný sbalovací panel záloh: seznam /backups/info, filtr umístění, volba sloupců, počet a součet evidovaných velikostí. Stažení místní kopie TAR přes Supervisor, po potvrzení, jednorázový token vázaný na ověřeného místního správce HA Ingress s platností 60 s; opakované použití odmítnuto. Zálohy pouze v cloudu nebo na síťovém úložišti stahujte nativním rozhraním HA. Žádné mazání, vytváření, obnovování ani odesílání záloh.
- Bez nových systémových oprávnění oproti předchozí 0.1.16. Test syntaxe Python/JS/YAML a simulace seznamu záloh a jednorázových oprávnění OK; skutečný Supervisor, velké přenosy přes Ingress a grafické zobrazení na APCI dosud neověřeny.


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
