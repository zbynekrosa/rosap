## Project workspaces (0.1.34)

The local administrator topology displays configured location labels and last contact status, not API keys. Project profiles and local opt-out permissions remain in private configuration; remote grants remain authoritative. Explicit uploads require confirmation of archive review. Direct HTTPS downloads require configured SHA-256 and do not follow redirects. Project registration and receipts reuse the local SQLite registry and history; no new telemetry, automatic synchronization or publication. Project labels and local paths are private operational data. Existing mail and authentication storage remain unchanged.

## Local operational SQLite (0.1.33)

ROSAP HA stores the local registry, file-transfer receipts and package provenance, API availability transitions, startup version history, peer monitoring configuration, and bounded manually requested resource snapshots in `/data/evidence/rosap_ha.sqlite3`. No new outbound telemetry is introduced. These records may contain local paths, network addresses, identifiers and endpoint URLs. Treat the database and local backups as private operational data; they are not public source archives. File mode 0600 is used, not encryption at rest. Legacy database and JSON inputs remain unchanged for recovery, not active dual writes. Manual consistent local backup is available only to local HA Ingress administrators, and is not automatically sent anywhere. Existing account credentials, standalone authentication, mail data and HA Core database are not migrated. Historical notes below describe their respective releases.

## Optional file transfer (0.1.32)

The revised release retains transfer receipts and provenance metadata in private local storage (up to 10,000 records, latest 200 displayed). No automatic publication. Only the existing restricted, explicitly confirmed Guest update pilot may initiate an installation operation; other packages remain download-only.

Transfers are initiated explicitly by a local HA Ingress administrator to a user-configured HTTPS endpoint. Existing location credentials remain local; no new API keys or required remote service. Uploaded files may contain personal data or secrets: review and authorize each file before sending. The client rejects known sensitive paths, file types and nested archives but cannot guarantee that source code is free of sensitive data. Runtime source exports exclude local operational state and include generic metadata. Downloads and previous revisions remain in private app storage, segregated by configured connection. A local history records the last 200 results (file name, digest, size, duration and outcome). No automatic publication, transmission, installation or Core restart. Local configuration and history are not included in public source packages.

## 0.1.23 – SMTP příjemci

Šifrovaný export v3 zahrnuje adresu a název SMTP příjemců; import v2 je nadále čitelný, ale bez příjemců. Nový export je nutný pro jejich doplnění. Existující účty se nepřepisují; chybějící příjemci se doplňují standardním HA subentry flow. Existující příjemci se nemění. Entity vytváří HA; názvy entity_id a automatizace se nepřenášejí. Provozní ověření subentry API dosud neprovedeno.

# Privacy / Ochrana soukromí
ROSAP runs locally. No mandatory ROSAP registration or distribution server is configured. The private-source feature contacts only the HTTPS URL selected by an administrator, upon explicit verification or download. The remote server receives the connection IP and any configured authentication header. Its own privacy policy applies. No redirects are followed. No automatic telemetry is added by this feature.

Source settings and credentials are stored in the application's private persistent data directory (`/data/private_sources`, credential file mode 0600); credentials are not encrypted at rest and administrators must protect backups and host access. YAML/JSON exports exclude the separately entered credential. Do not embed secrets in URLs. Administrators may delete saved sources; downloaded packages remain in `/data/private_sources/downloads` until removed by the host administrator. No automatic installation or extraction is performed. The administrator-confirmed Guest installation pilot stores the approved archive and source backups in /data/guest_install, and sends update requests to the local Supervisor. No package or backup is uploaded to an external server by the pilot. Downloads are limited to 32 MiB and checked against a manually supplied trusted SHA-256; this is not a digital signature.

Existing features can process local HA inventory, administrator identities, network addresses and user-configured peer endpoints. The operator is responsible for access control, retention, lawful processing and the privacy information appropriate to their deployment. No claim of certified GDPR compliance is made.

Startup diagnostics use local Supervisor and HA Core APIs, and a temporary local write probe. No diagnostic results are sent to ROSAP servers. Location settings are stored locally.

Before 0.1.33, local startup history stored up to 30 observed version records, timestamps and readiness outcomes in `/data/startup_history.json`. No personal identifiers or remote transmission are required by this history.

## Offline evidence 0.1.15
Nové mapování konfiguračního adresáře HA pouze pro čtení rozšiřuje přístup aplikace k citlivým lokálním datům. Exportér po výslovném požadavku ověřeného místního HA Ingress správce čte soubor config entries, ale vrací pouze typ, adresu, název, server, port, šifrování a ověření TLS plus identitu lokality a čas. Nevydává hesla, tokeny ani surový obsah souboru, nevytváří trvalou kopii a neodesílá data na web automaticky. JSON stáhne správce ručně; chraňte jej jako osobní údaje. Žádné změny integrací. Přístup do samostatné HTTPS aplikace k této operaci zakázán.

## Doplnění 0.1.16 – Přehled a zálohy
- Identita je první panel Přehledu. Všechny bannery při vstupu do záložky a návratu přes historii jsou sbalené; při chybě identity se nabídne ruční nastavení bez automatického otevření.
- Přehled čte systémový disk Supervisor /host/info a samostatné statistiky Core a Supervisoru (nejde o celkovou CPU/RAM zátěž hostitele). Nedostupné hodnoty nejsou odhadovány.
- Samostatný sbalovací panel záloh: seznam /backups/info, filtr umístění, volba sloupců, počet a součet evidovaných velikostí. Stažení místní kopie TAR přes Supervisor, po potvrzení, jednorázový token vázaný na ověřeného místního správce HA Ingress s platností 60 s; opakované použití odmítnuto. Zálohy pouze v cloudu nebo na síťovém úložišti stahujte nativním rozhraním HA. Žádné mazání, vytváření, obnovování ani odesílání záloh.
- Bez nových systémových oprávnění oproti předchozí 0.1.16. Test syntaxe Python/JS/YAML a simulace seznamu záloh a jednorázových oprávnění OK; skutečný Supervisor, velké přenosy přes Ingress a grafické zobrazení v testovací instalaci dosud neověřeny.

## Offline encrypted mail transfer 0.1.22
Only local HA Ingress administrators may export supported mail credentials or initiate selected local Config Flows. Credentials and transfer passphrases are processed in memory; no plaintext credential export is written by ROSAP. HA stores created integrations using its standard storage. Local receipts retain account identifiers, source identity and status without passwords. Use trusted HTTPS, protect downloaded encrypted files and passphrases, and never distribute them through the public repository or ROSAP Web.

## Modular API 0.1.31
The optional remote API monitor sends the administrator-configured location identifier and authentication key to the selected HTTPS endpoint. It verifies TLS and does not follow redirects. Configuration is stored locally in `/data/remote-api.json` with restricted file permissions when saved; the key is not encrypted at rest. Monitoring is configurable and can be disabled. No contact data, internal documentation or integration packages are transferred by the modular manifest client. No mandatory remote server is configured.
