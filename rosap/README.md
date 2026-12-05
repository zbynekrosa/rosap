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
