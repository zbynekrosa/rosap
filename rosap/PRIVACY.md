# Privacy / Ochrana soukromí
ROSAP runs locally. No mandatory ROSAP registration or distribution server is configured. The private-source feature contacts only the HTTPS URL selected by an administrator, upon explicit verification or download. The remote server receives the connection IP and any configured authentication header. Its own privacy policy applies. No redirects are followed. No automatic telemetry is added by this feature.

Source settings and credentials are stored in the application's private persistent data directory (`/data/private_sources`, credential file mode 0600); credentials are not encrypted at rest and administrators must protect backups and host access. YAML/JSON exports exclude the separately entered credential. Do not embed secrets in URLs. Administrators may delete saved sources; downloaded packages remain in `/data/private_sources/downloads` until removed by the host administrator. No automatic installation or extraction is performed. Downloads are limited to 32 MiB and checked against a manually supplied trusted SHA-256; this is not a digital signature.

Existing features can process local HA inventory, administrator identities, network addresses and user-configured peer endpoints. The operator is responsible for access control, retention, lawful processing and the privacy information appropriate to their deployment. No claim of certified GDPR compliance is made.

Startup diagnostics use local Supervisor and HA Core APIs, and a temporary local write probe. No diagnostic results are sent to ROSAP servers. Location settings are stored locally.

Local startup history stores up to 30 observed version records, timestamps and readiness outcomes in `/data/startup_history.json`. No personal identifiers or remote transmission are required by this history.
