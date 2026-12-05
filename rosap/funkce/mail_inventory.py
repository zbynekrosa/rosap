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
        raise ValueError('Nejprve nastavte název a prefix lokality v panelu Identita místního serveru.')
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


def identity_panel(view):
    return f'''<section class="rosap-identity" data-identity-view="{view}">
<div class="ri-head"><strong>Identita místního serveru</strong><span data-ri="state" role="status">Načítám…</span><button type="button" data-ri-action="toggle" aria-expanded="false">Nastavit lokalitu</button></div>
<div data-ri="form" hidden><div class="ri-modes"><button type="button" data-ri-action="manual" aria-pressed="true">Ručně</button><button type="button" data-ri-action="yaml" aria-pressed="false">YAML</button><button type="button" data-ri-action="json" aria-pressed="false">JSON</button></div>
<div data-ri="manual" class="ri-fields"><label>Název lokality<input data-ri="name" autocomplete="off"></label><label>Prefix lokality<input data-ri="prefix" autocomplete="off"></label></div>
<label data-ri="code-wrap" hidden>Konfigurace identity<textarea data-ri="code" rows="4" spellcheck="false"></textarea></label>
<div class="ri-actions"><button type="button" data-ri-action="validate">Ověřit</button><button type="button" class="ri-primary" data-ri-action="save">Uložit nastavení</button></div>
<small>Jedna společná identita pro všechny záložky. Po prvním nastavení nelze prefix měnit bez migrace.</small></div><p data-ri="message" role="status"></p></section>'''


def tabs(applications):
    return '<div class="ri-tabs" aria-label="Aplikace a projekty"><button type="button" data-mi-tab="apps" aria-pressed="true">Aplikace</button><button type="button" data-mi-tab="mail" aria-pressed="false">Poštovní účty</button></div><section data-mi-panel="apps">'+applications+'</section><section data-mi-panel="mail" hidden>'+render()+'</section>'


def render():
    return '''<section class="rosap-mail" id="mail-inventory"><div class="ri-head"><h2>Poštovní účty</h2><span>Offline evidence · bez hesel</span></div>
<div class="mi-metrics"><div><small>IMAP</small><strong id="mi-imap">—</strong></div><div><small>SMTP</small><strong id="mi-smtp">—</strong></div><div><small>Poslední načtení</small><strong id="mi-time">—</strong></div></div>
<div class="ri-actions"><button type="button" class="ri-primary" data-mail="read">Načíst místní účty</button><button type="button" data-mail="download" disabled>Stáhnout JSON</button><label>Typ <select id="mi-filter"><option value="all">Všechny</option><option value="imap">IMAP</option><option value="smtp">SMTP</option></select></label><details class="mi-columns"><summary>Sloupce ▾</summary><div id="mi-columns"></div></details></div>
<p id="mi-status" role="status">Čeká na načtení místní evidence.</p><div class="rosap-table-scroll"><table class="rosap-server-table"><thead id="mi-head"></thead><tbody id="mi-rows"></tbody></table></div>
<details class="mi-help"><summary>Technické informace a postup exportu</summary><p>Export obsahuje adresy, názvy a technické parametry, nikoli hesla ani obsah pošty. Zakázané integrace nejsou v exportu. SMTP je evidováno podle adresy odesílatele, IMAP podle přihlašovací adresy. Odlišné adresy nemusí označovat stejnou schránku.</p><p>JSON nahrajte do ROSAP_web → Distribuce → Poštovní účty. Neposílejte jej veřejně.</p></details></section>'''
