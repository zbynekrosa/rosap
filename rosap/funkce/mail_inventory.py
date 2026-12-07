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
    return {'inventory':inventory,'provenance_inventory':with_provenance(inventory, document['data']['entries']),'disabled':disabled}


FORMAT_V2 = 'rosap-mail-inventory-v2'
ROW_KEYS = {'type','address','name','server','port','security','verify_ssl'}
LOC_KEYS = {'id','name'}

def location_valid(loc):
    return (isinstance(loc,dict) and set(loc)==LOC_KEYS and isinstance(loc['id'],str)
            and re.fullmatch(r'[A-Za-z0-9_-]{1,80}',loc['id']) and isinstance(loc['name'],str)
            and 1<=len(loc['name'].encode())<=120 and all(ord(c)>=32 for c in loc['name']))

def with_provenance(inventory, entries=None):
    loc={'id':inventory['location_id'],'name':inventory['location_name']}
    from mail_secure import read_receipts, key
    receipts=read_receipts()
    known={}
    for e in entries or []:
        if e.get('domain') not in ('imap','smtp'): continue
        k=key(e['domain'],e.get('data',{}))
        known.setdefault(k,[]).append(e.get('entry_id'))
    def source(a):
        k=a['type']+':'+a['address'].strip().casefold(); ids=known.get(k,[]); rec=receipts.get(k,{})
        if len(ids)==1 and ids[0] and rec.get('entry_id')==ids[0] and location_valid(rec.get('source')): return rec['source']
        return loc
    return {**inventory,'format':FORMAT_V2,'accounts':[dict(a,source_location=source(a),local_location=loc,origin_basis='first_observed') for a in inventory['accounts']]}

def preview_import(identity, incoming, path=PATH):
    # Read-only comparison. Never create entries or persist untrusted provenance.
    current=snapshot(identity,path)['inventory']
    if not isinstance(incoming,dict) or set(incoming)!={'format','location_id','location_name','captured_at','accounts'} or incoming['format'] not in (FORMAT,FORMAT_V2):
        raise ValueError('Nepodporovaný formát evidence.')
    sender={'id':incoming['location_id'],'name':incoming['location_name']}
    target={'id':current['location_id'],'name':current['location_name']}
    if not location_valid(sender): raise ValueError('Neplatná lokalita exportu.')
    stamp=incoming['captured_at']
    if not isinstance(stamp,str) or len(stamp)>40: raise ValueError('Neplatný čas exportu.')
    try:
        if datetime.fromisoformat(stamp.replace('Z','+00:00')).tzinfo is None: raise ValueError()
    except ValueError: raise ValueError('Neplatný čas exportu.') from None
    if not isinstance(incoming['accounts'],list) or len(incoming['accounts'])>1000: raise ValueError('Neplatný počet záznamů.')
    local={}
    for a in current['accounts']: local.setdefault((a['type'],a['address']),[]).append(a)
    results=[]; seen=set()
    for a in incoming['accounts']:
        expected=ROW_KEYS if incoming['format']==FORMAT else ROW_KEYS|{'source_location','local_location','origin_basis'}
        if not isinstance(a,dict) or set(a)!=expected: raise ValueError('Nepovolená pole evidence; hesla se nepřijímají.')
        if (a['type'] not in ('imap','smtp') or not isinstance(a['address'],str) or len(a['address'])>254 or not EMAIL.fullmatch(a['address'])
            or not isinstance(a['name'],str) or len(a['name'].encode())>200 or any(ord(c)<32 for c in a['name'])
            or not isinstance(a['server'],str) or not HOST.fullmatch(a['server']) or type(a['port']) is not int or not 1<=a['port']<=65535
            or a['security'] not in ('tls','starttls','none') or type(a['verify_ssl']) is not bool): raise ValueError('Neplatná konfigurace účtu.')
        if incoming['format']==FORMAT_V2:
            if not location_valid(a['source_location']) or a['local_location']!=sender or a['origin_basis']!='first_observed': raise ValueError('Neplatný původ záznamu.')
            origin=a['source_location']; basis='first_observed'
        else: origin=None; basis='unknown'
        key=(a['type'],a['address'])
        if key in seen: raise ValueError('Duplicitní záznam v importu.')
        seen.add(key)
        base={k:a[k] for k in ROW_KEYS}; candidates=local.get(key,[])
        status='nový' if not candidates else 'duplicita místně' if len(candidates)>1 else 'shoda' if candidates[0]==base else 'rozdíl'
        results.append(dict(base,source_location=origin,local_location=target,transfer_location=sender,origin_basis=basis,status=status))
    return {'rows':results,'local_location':target,'transfer_location':sender,'captured_at':stamp}


def identity_panel(view):
    return f'''<details class="rosap-identity" data-identity-view="{view}">
<summary class="ri-head"><strong>Identita místního serveru</strong><span data-ri="state" role="status">Načítám…</span><span class="ri-edit-label">Nastavit lokalitu ▾</span></summary>
<div data-ri="form"><div class="ri-modes"><button type="button" data-ri-action="manual" aria-pressed="true">Ručně</button><button type="button" data-ri-action="yaml" aria-pressed="false">YAML</button><button type="button" data-ri-action="json" aria-pressed="false">JSON</button></div>
<div data-ri="manual" class="ri-fields"><label>Název lokality<input data-ri="name" autocomplete="off"></label><label>Prefix lokality<input data-ri="prefix" autocomplete="off"></label></div>
<label data-ri="code-wrap" hidden>Konfigurace identity<textarea data-ri="code" rows="4" spellcheck="false"></textarea></label>
<div class="ri-actions"><button type="button" data-ri-action="validate">Ověřit</button><button type="button" class="ri-primary" data-ri-action="save">Uložit nastavení</button></div>
<small>Jedna společná identita pro všechny záložky. Po prvním nastavení nelze prefix měnit bez migrace.</small></div><p data-ri="message" role="status"></p></details>'''


def tabs(applications, layout=None, device="desktop"):
    from panel_order import render_order
    buttons={'apps':'<button type="button" data-mi-tab="apps" aria-pressed="true">App / Projekty</button>', 'mail':'<button type="button" data-mi-tab="mail" aria-pressed="false">Poštovní účty</button>'}
    return '<div class="ri-tabs" aria-label="Aplikace a projekty">'+render_order(layout,'rosap.application.tabs',buttons,device)+'</div><section data-mi-panel="apps">'+applications+'</section><section data-mi-panel="mail" hidden>'+render(layout,device)+'</section>'


def render(layout=None,device='desktop'):
    html = '''<section id="mail-inventory"><details class="rosap-mail"><summary>Spojení se vzdálenou službou</summary><p id="mi-web-status"></p><label>HTTPS URL<input id="mi-web-url" type="url" autocomplete="off"></label><label>Přístupový klíč<input id="mi-web-key" type="password" autocomplete="off"></label><button type="button" data-mail="web-key">Uložit klíč</button><button type="button" data-mail="web-forget">Odebrat klíč</button></details><details class="rosap-mail mi-direction"><summary>Kontrola připravenosti místního HA</summary><button type="button" class="ri-primary" data-mail="readiness">Prověřit připravenost</button><p id="mi-ready-status" role="status">Dosud neověřeno.</p><table class="rosap-server-table"><thead><tr><th>Kontrola</th><th>Stav</th><th>Akce</th></tr></thead><tbody id="mi-ready-rows"></tbody></table></details><details class="rosap-mail mi-direction" id="mi-export"><summary>Export poštovních účtů</summary>
<div class="mi-form"><label>Rozsah <select id="mi-scope"><option value="all">Všechny účty</option><option value="selected">Vybrané účty</option></select></label><label>Cíl <select id="mi-dest"><option value="file">Soubor</option><option value="web">vzdálená služba</option></select></label><label>Obsah <select id="mi-content"><option value="secure">Včetně hesel – šifrovaný</option><option value="plain">Bez hesel – evidence</option></select></label></div>
<div id="mi-pick" hidden><button type="button" data-mail="pick-load">Načíst výběr účtů</button><div id="ms-selection" class="mi-pick-list"></div></div>
<div id="mi-export-secret" class="mi-form"><label>Přenosové heslo (min. 16 znaků)<input id="ms-export-pass" type="password" autocomplete="new-password"></label><label>Potvrzení hesla<input id="ms-confirm-pass" type="password" autocomplete="new-password"></label></div>
<div class="ri-actions"><button type="button" data-secure="export">Stáhnout export</button><button type="button" data-mail="download" disabled>Stáhnout JSON v1</button><button type="button" data-mail="download-v2" disabled>Stáhnout JSON s původem</button><button type="button" data-mail="web-upload">Exportovat na web</button><button type="button" data-mail="export-clear">Vyčistit ×</button></div><p id="mi-export-note" role="status"></p><p id="ms-export-status" role="status"></p></details>
<details class="rosap-mail mi-direction" id="mi-import"><summary>Import poštovních účtů</summary><div class="mi-form"><label>Zdroj <select id="mi-import-source"><option value="file">Soubor</option><option value="web">vzdálená služba</option></select></label><label>Cílová lokalita <span id="mi-local-target">Místní HA (automaticky)</span></label></div>
<div id="mi-file-wrap"><input type="file" id="ms-file" accept=".rosapmail,.json,application/json"><label id="mi-pass-wrap" hidden>Přenosové heslo<input id="ms-import-pass" type="password" autocomplete="off"></label></div>
<div id="mi-web-wrap" hidden class="ri-actions"><button type="button" data-mail="web-list">Načíst dostupné exporty</button><select id="mi-web-source" aria-label="Dostupná evidence z webu"></select><button type="button" data-mail="web-download">Načíst evidenci z webu</button></div>
<div id="mi-secure-result" hidden><div class="ri-actions"><button type="button" data-secure="preview">Porovnat</button><button type="button" data-secure="apply" disabled>Importovat vybrané</button><button type="button" data-secure="clear">Vyčistit ×</button></div><p id="ms-target"></p><div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr><th>Výběr</th><th>Účet</th><th>Typ</th><th>Původ</th><th>Příjemci SMTP</th><th>Stav</th></tr></thead><tbody id="ms-rows"></tbody></table></div><p id="ms-status" role="status"></p></div><div id="mi-plain-result" hidden><div class="ri-actions"><button type="button" data-mail="preview">Porovnat</button><button type="button" data-mail="clear">Vyčistit ×</button></div><p id="mi-import-status" role="status">Čeká na výběr souboru.</p><div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr><th>Účet</th><th>Typ</th><th>Zdrojová lokalita</th><th>Poslední zdroj přenosu</th><th>Místní lokalita (cíl)</th><th>Stav</th><th>Akce</th></tr></thead><tbody id="mi-import-rows"></tbody></table></div></div></details>
<div class="rosap-mail" id="mi-local"><strong>Místní poštovní účty</strong><div class="mi-metrics"><div><small>IMAP</small><strong id="mi-imap">—</strong></div><div><small>SMTP</small><strong id="mi-smtp">—</strong></div><div><small>Poslední načtení</small><strong id="mi-time">—</strong></div></div>
<div class="ri-actions"><button type="button" class="ri-primary" data-mail="read">Načíst místní účty</button><label>Typ <select id="mi-filter"><option value="all">Všechny</option><option value="imap">IMAP</option><option value="smtp">SMTP</option></select></label><details class="mi-columns"><summary>Sloupce ▾</summary><div id="mi-columns"></div></details></div><p id="mi-status" role="status">Čeká na načtení místní evidence.</p><div class="rosap-table-scroll"><table class="rosap-server-table"><thead id="mi-head"></thead><tbody id="mi-rows"></tbody></table></div>
<details class="mi-help"><summary>Technické informace a postup exportu</summary><p>Export obsahuje adresy, názvy a technické parametry, nikoli hesla ani obsah pošty. Zakázané integrace nejsou v exportu. SMTP je evidováno podle adresy odesílatele, IMAP podle přihlašovací adresy. Odlišné adresy nemusí označovat stejnou schránku.</p><p>JSON nahrajte do ROSAP_web → Distribuce → Poštovní účty. Neposílejte jej veřejně. JSON s původem je nový formát v2; web 0.1.22 přijímá pouze v1. Původ u místních účtů označuje první evidovaný zdroj, nikoli ověřenou historickou dobu vytvoření.</p></details></div></section>'''

    from panel_order import render_order
    start=html.index('<details')
    readiness=html.index('<details class="rosap-mail mi-direction">',start)
    exp=html.index('<details class="rosap-mail mi-direction" id="mi-export">')
    imp=html.index('<details class="rosap-mail mi-direction" id="mi-import">')
    loc=html.index('<div class="rosap-mail" id="mi-local">')
    export=html[exp:imp].replace('<details class="rosap-mail mi-direction" id="mi-export"><summary>Export poštovních účtů</summary>','<div id="mi-export" class="mi-direction">',1).removesuffix('</details>\n')+'</div>'
    local=html[loc:].removesuffix('</div></section>')
    local=local.replace('<div class="rosap-mail" id="mi-local"><strong>Místní poštovní účty</strong>','<details class="rosap-mail" id="mi-local"><summary>Místní poštovní účty – export</summary>',1)
    local=local.replace('<div id="mi-columns"></div></details></div>','<div id="mi-columns"></div></details><label>Export <select id="mi-export-menu"><option value="none">Vyberte způsob</option><option value="file:plain">Do souboru bez hesel</option><option value="file:secure">Do souboru včetně hesel</option><option value="web:plain">Na vzdálená služba bez hesel</option><option value="web:secure" disabled>Na vzdálená služba včetně hesel – zatím nedostupné</option></select></label></div>'+export,1)
    local=local.replace('<div class="mi-form"><label>Rozsah','<div class="mi-form" hidden><label>Rozsah',1).replace('<div id="mi-pick" hidden>','<div id="mi-pick" style="display:none" hidden>',1)
    local=local.replace('<div id="mi-export" class="mi-direction">','<div id="mi-export" class="mi-direction" hidden>',1)
    items={'web':html[start:readiness], 'readiness':html[readiness:exp], 'import':html[imp:loc], 'local':local+'</details>'}
    return '<section id="mail-inventory">'+render_order(layout,'rosap.mail.panels',items,device)+'</section>'
