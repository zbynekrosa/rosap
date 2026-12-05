"""Local, read-only inventory. No credential fields are returned or persisted."""
import json
import re
import os
import stat
from datetime import datetime, timezone
from pathlib import Path

FORMAT = 'rosap-mail-inventory-v1'
PATH = Path('/homeassistant/.storage/core.config_entries')
MAX_BYTES = 16 * 1024 * 1024
EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+\Z")
HOST = re.compile(r'[A-Za-z0-9.-]{1,253}\Z')


def collect(document):
    if not isinstance(document, dict) or document.get('key') != 'core.config_entries' or document.get('version') != 1:
        raise ValueError('Nepodporovaný formát evidence HA.')
    entries = document.get('data', {}).get('entries')
    if not isinstance(entries, list):
        raise ValueError('Evidence HA není dostupná.')
    rows = []
    disabled = 0
    invalid = 0
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError('Neplatná evidence HA.')
        domain = entry.get('domain')
        if domain not in ('imap', 'smtp'):
            continue
        if entry.get('disabled_by') is not None:
            disabled += 1
            continue
        data = entry.get('data')
        if not isinstance(data, dict) or entry.get('options') not in ({}, None):
            invalid += 1
            continue
        address = data.get('username') if domain == 'imap' else data.get('sender')
        name = entry.get('title')
        server = data.get('server')
        port = data.get('port')
        verify = data.get('verify_ssl')
        security = ('tls' if port == 993 else None) if domain == 'imap' else data.get('encryption')
        if (not isinstance(address, str) or len(address) > 254 or not EMAIL.fullmatch(address)
                or not isinstance(name, str) or len(name.encode('utf-8')) > 200 or any(ord(c)<32 for c in name)
                or not isinstance(server, str) or not HOST.fullmatch(server)
                or type(port) is not int or not 1 <= port <= 65535
                or type(verify) is not bool or security not in ('tls','starttls','none')):
            invalid += 1
            continue
        # Explicit allowlist, never copy data/options, credentials, IDs or arbitrary nested fields.
        rows.append(dict(type=domain,address=address,name=name,server=server,port=port,security=security,verify_ssl=verify))
    if invalid:
        raise ValueError(f'Export zastaven: {invalid} aktivních konfigurací nelze bezpečně vyhodnotit. Neúplný přehled by mohl být zavádějící.')
    if len(rows)>1000:
        raise ValueError('Příliš mnoho účtů pro formát webu.')
    return sorted(rows,key=lambda a:(a['address'].casefold(),a['type'],a['name'])),disabled


def snapshot(identity, path=PATH):
    if not identity or identity.error:
        raise ValueError('Identita místního serveru není dostupná.')
    d=identity.identity.read()
    name=d.get('location_name')
    if not d.get('configured') or not isinstance(name,str) or not 1<=len(name.encode('utf-8'))<=120:
        raise ValueError('Nejprve nastavte název a prefix lokality v Přehledu ROSAP.')
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError('Nepovolený symbolický odkaz.')
    try:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise ValueError('Neplatný typ souboru evidence HA.')
            raw=f.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:
            raise ValueError('Evidence HA překračuje bezpečný limit.')
        document=json.loads(raw)
    except (OSError,UnicodeError,json.JSONDecodeError):
        raise ValueError('Místní evidence HA není čitelná. Ověřte oprávnění aplikace a její aktualizaci.') from None
    rows,disabled=collect(document)
    inventory=dict(format=FORMAT,location_id=d['installation_id'],location_name=name,captured_at=datetime.now(timezone.utc).isoformat(timespec='seconds'),accounts=rows)
    if len(json.dumps(inventory,ensure_ascii=False).encode())>490000:
        raise ValueError('Evidence překračuje limit importu webu.')
    return {'inventory':inventory,'disabled':disabled}


def render():
    return '''<details class="rosap-card" id="mail-inventory"><summary>Poštovní účty – offline evidence</summary>
<p>Pouze místní HA. Export obsahuje adresy, názvy a technické parametry, nikoli hesla nebo obsah pošty. Nejde o přenos přihlašovací konfigurace. Zakázané integrace nejsou v exportu. SMTP je evidováno podle adresy odesílatele, IMAP podle přihlašovací adresy; odlišné adresy nemusí označovat stejnou schránku.</p>
<p><button type="button" data-mail="read">Načíst místní účty</button> <button type="button" data-mail="download" disabled>Stáhnout úplnou evidenci JSON</button></p>
<p id="mi-status" role="status">Čeká na ruční načtení.</p><div style="overflow-x:auto"><table class="rosap-server-table"><thead><tr><th>Účet</th><th>Typ</th><th>Název</th><th>Server</th><th>Port</th><th>Šifrování</th><th>Ověření certifikátu</th></tr></thead><tbody id="mi-rows"></tbody></table></div>
<p>Soubor nahrajte do ROSAP_web → Distribuce → Poštovní účty. Neposílejte jej veřejně; obsahuje adresy a názvy účtů.</p></details>'''
