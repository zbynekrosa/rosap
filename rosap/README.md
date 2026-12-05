# ROSAP

Version 0.1.14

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
