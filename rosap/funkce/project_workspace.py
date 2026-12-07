"""Local project workspaces and topology. No credentials in rendered markup."""
from html import escape
from threading import RLock
from urllib.parse import urlencode
from evidence import valid_key, valid_name
import sqlite3
import operational_db
import data_catalog
import remote_api
import file_transfer
import private_sources

LOCK = RLock()
NAMES = {'rosap_ha':'ROSAP HA', 'rosap_guest':'ROSAP Guest', 'rosap_web':'ROSAP Web', 'rosap_crm':'ROSAP CRM', 'rosap_re2shop':'ROSAP Re2Shop', 'rosap_aukce':'ROSAP Aukce'}

def h(v): return escape(str(v), quote=True)
def banner(title, body, open=False):
    return '<details class="rosap-local-banner"'+(' open' if open else '')+'><summary>'+h(title)+'</summary>'+body+'</details>'
def link(view,device,**query): return '?'+h(urlencode({'view':view,'device':device,**query}))

def local_id(identity):
    d=getattr(identity,'data',None) or {}
    return d.get('installation_id') if d.get('configured') and not getattr(identity,'error',False) else None

def register(registry, identity, key, name, kind):
    if registry is None: raise ValueError('Evidence není dostupná.')
    key=valid_key(key); name=NAMES[key] if key in NAMES else valid_name(name)
    if kind not in ('ha_app','project','integration','other'): raise ValueError('Neplatný typ projektu.')
    sid=local_id(identity)
    if not sid: raise ValueError('Nejprve nastavte identitu místního serveru v Přehledu.')
    with LOCK:
        item=next((x for x in registry.list_items() if x['technical_key']==key),None)
        if item is None:
            item=registry.create_item(name,key,item_type=kind,state='production' if key=='rosap_ha' else 'planned',mode='local',environment='ha_os')
        if item['environment']!='ha_os' or item['state']=='archived': raise ValueError('Položka není kompatibilní s místním serverem.')
        registry.assign_server(item['id'],sid)
        return item

def local_projects(registry,identity):
    if registry is None: return []
    sid=local_id(identity)
    items=registry.by_items()
    return [x for x in items if x['state']!='archived' and any(s['id']==sid for s in x['servers'])]

def ensure_self(registry,identity):
    if registry is not None and local_id(identity):
        return register(registry,identity,'rosap_ha','ROSAP HA','ha_app')
    return None

def diagram(identity, version):
    d=getattr(identity,'data',None) or {}
    location=d.get('location_name') or 'Místní server'
    cards=[]
    states={'online':('Ověřený API kontakt','online'),'warning':('Chyba kontroly','warning'),'offline':('Nedostupné','offline'),'unknown':('Neověřeno','unknown'),'inactive':('Neaktivní','unknown')}
    for c in remote_api.snapshot()['rows']:
        label,css=states.get(c['state'],states['unknown'])
        cards.append('<div class="rw-edge '+css+'"><span>'+('HTTPS / API' if c.get('protocol')=='modular' else 'HTTPS / TEST')+'</span></div><div class="rw-node"><small>VZDÁLENÉ PŘIPOJENÍ</small><strong>'+h(c['name'])+'</strong><span>'+h(c.get('location') or 'Lokalita neurčena')+'</span><span class="rw-state '+css+'">'+label+'</span></div>')
    remote='<div class="rw-remote-list">'+''.join('<div class="rw-remote-pair">'+c+'</div>' for c in cards)+'</div>' if cards else '<p>Žádné vzdálené připojení.</p>'
    return '<details class="rw-topology" open><summary>Schéma propojení</summary><div class="rw-topology-flow"><div class="rw-local-stack"><div class="rw-node"><small>LOKALITA</small><strong>'+h(location)+'</strong><span>Home Assistant</span></div><div class="rw-edge rw-local-edge"></div><div class="rw-app-stack"><div class="rw-node rw-own"><small>APP</small><strong>ROSAP HA</strong><span>Verze '+h(version)+'</span></div><div class="rw-vertical"></div><div class="rw-node"><small>DATOVÉ ÚLOŽIŠTĚ</small><strong>SQLite</strong><span>rosap_ha.sqlite3</span></div></div></div>'+remote+'</div><p class="rw-note">Stav při načtení stránky. Zelená čára: ověřený kontakt API, nikoli ověřená identita aplikace nebo dokončená synchronizace.</p></details>'

def render(registry, identity, selected, device, version, layout=None):
    message=''
    try:
        ensure_self(registry,identity)
        items=local_projects(registry,identity)
    except (ValueError,OSError,RuntimeError,sqlite3.Error) as e:
        items=[]; message='Místní evidence není dostupná: '+h(e)
    # The running app is visible even before the local location is configured.
    if not any(x['technical_key']=='rosap_ha' for x in items):
        items.insert(0,{'technical_key':'rosap_ha','name':'ROSAP HA','item_type':'ha_app','state':'production','servers':[]})
    items.sort(key=lambda i:(i['technical_key']!='rosap_ha',i['name'].casefold()))
    if layout:
        lookup={i['technical_key']:i for i in items}; items=[lookup[k] for k in layout.resolve('rosap.workspace.tabs',list(lookup),device)]
    item=next((x for x in items if x['technical_key']==selected),next(x for x in items if x['technical_key']=='rosap_ha')); key=item['technical_key']
    tabs=''.join('<a class="rosap-subtab'+(' active' if x is item else '')+'" href="'+link('aplikace',device,project=x['technical_key'])+'"'+(' aria-current="page"' if x is item else '')+'>'+h(x['name'])+'</a>' for x in items)
    add='<details class="rosap-local-banner" data-rw-add hidden><summary>Přidat App / Projekt</summary><p>Výběr povoleného vzdáleného katalogu nebo ruční evidence místního projektu. Přidání samo o sobě neinstaluje.</p><button type="button" data-rw-catalog>Vyhledat dostupné projekty</button><div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr><th>App / Projekt</th><th>Verze</th><th>Zdroj</th><th>Akce</th></tr></thead><tbody data-rw-catalog-rows></tbody></table></div><div class="ft-fields"><label>Název <input data-rw-name maxlength="120"></label><label>Technický identifikátor <input data-rw-key maxlength="40" placeholder="muj_projekt"></label><label>Typ <select data-rw-kind><option value="project">Projekt</option><option value="ha_app">App</option><option value="integration">Integrace</option><option value="other">Jiné</option></select></label></div><button type="button" data-rw-save>Přidat do evidence</button> <button type="button" data-rw-cancel>Zrušit</button><p data-rw-message role="status"></p></details>'
    own=key=='rosap_ha'
    rows=[('Název',item['name']),('Technický identifikátor',key),('Typ',{'ha_app':'App','project':'Projekt','integration':'Integrace','other':'Jiné'}.get(item['item_type'],item['item_type'])),('Platforma','Home Assistant'),('Lokalita',(getattr(identity,'data',None) or {}).get('location_name') or 'Nenastavena'),('Běžící verze',version if own else 'Neověřeno'),('Stav','Spuštěno' if own else 'Evidováno – instalace neověřena')]
    info='<table class="rosap-server-table"><tbody>'+''.join('<tr><th>'+h(k)+'</th><td>'+h(v)+'</td></tr>' for k,v in rows)+'</tbody></table>'
    db=operational_db.render() if own else banner('Databáze a datová úložiště','<p>Databáze tohoto projektu nebyla ověřena. ROSAP HA ji nemění ani nevytváří.</p>')
    extra=''.join('<p><a href="'+link(v,device)+'">'+h(t)+'</a></p>' for v,t in [('nastaveni','Nastavení aplikace a uspořádání'),('vyvojove_prostredi','Vývojové prostředí'),('diagnostika','Diagnostika'),('samostatna_aplikace','Samostatný přístup'),('zabezpeceni','Zabezpečení'),('zalohovani','Nastavení záloh')]) if own else '<p>Další funkce tohoto projektu nejsou nakonfigurovány.</p>'
    return '<section class="rw-workspace" data-rw-project="'+h(key)+'"><nav class="rw-project-tabs">'+tabs+'<button type="button" data-rw-plus aria-label="Přidat App nebo projekt">+</button></nav>'+add+('<p>'+message+'</p>' if message else '')+render_transfer(key,False,layout,device,info=info,db=db,extra=extra)+'</section>'

def distribution(device,registry=None,identity=None,layout=None):
    from panel_order import render_order
    left_panels={'data_sources':banner('Datové zdroje',data_catalog.render(identity)), 'current':banner('API připojení',connection_panel(),True), 'locations':banner('App / Projekt / Lokality','<p><a href="'+link('lokality_a_servery',device)+'">Evidence serverů a lokalit</a></p>'), 'diagnostics':banner('Diagnostika spojení','<button type="button" data-rwc-refresh>Obnovit diagnostiku</button>'+table_conn_history()), 'more':banner('Další funkce','<p><a href="'+link('repozitare',device)+'">Distribuční repozitáře</a></p><p><a href="'+link('domeny_a_webove_adresy',device)+'">Domény a webové adresy</a></p>')}
    left=render_order(layout,'rosap.distribution.connections',left_panels,device)
    choices={'rosap_ha':'ROSAP HA'}
    try: choices.update({i['technical_key']:i['name'] for i in local_projects(registry,identity)})
    except (ValueError,OSError,RuntimeError,sqlite3.Error): pass
    options=''.join('<option value="'+h(k)+'">'+h(v)+'</option>' for k,v in choices.items())
    right=render_transfer(None,True,layout,device).replace('<select data-rwf="project"></select>','<select data-rwf="project">'+options+'</select>',1)
    return '<section class="rw-distribution"><div class="rw-column"><h3>Připojení</h3>'+left+'</div><div class="rw-column"><h3>Distribuce a synchronizace dat</h3>'+banner('Zpřístupnění dat','<p>Místní datové zdroje nejsou v této verzi zpřístupněny přes API. Nejsou udělena žádná oprávnění k čtení hodnot ani zápisu.</p>')+banner('Vzdálený datový katalog',data_catalog.remote_panel())+banner('Synchronizace dat',data_catalog.mapping_panel(identity))+right+'</div></section>'


def table(headers, marker):
    return '<div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr>'+''.join('<th>'+h(x)+'</th>' for x in headers)+'</tr></thead><tbody data-rwf="'+h(marker)+'"></tbody></table></div>'
def act(label, name): return '<button type="button" data-rwf-act="'+h(name)+'">'+h(label)+'</button>'

def history_panel(title):
    return '<div data-rwf="history-slot"><details class="rosap-local-banner" data-rwf-history><summary>'+h(title)+'</summary><button type="button" data-rwf="history-pin" hidden>Připnout</button>'+table(['Čas','Připojení','App / Projekt','Operace','Soubor','Výsledek'],'history')+'</details></div>'

def more_panel(body):
    return '<details class="rosap-local-banner" data-rwf-more-panel><summary data-rwf="more-title">Další funkce</summary>'+body+'<div data-rwf="more-slot"></div></details>'

def render_transfer(project,configuration,layout=None,device='desktop',info='',db='',extra=''):
    from panel_order import render_order
    start='<section id="rw-file-transfers" data-mode="'+('config' if configuration else 'project')+'" data-project="'+h(project or '')+'">'
    status='<p data-rwf="status" role="status">Načítám distribuční nastavení…</p>'
    connection='<label>Připojení <select data-rwf="connection"></select></label>'
    if configuration:
        areas=table(['Oblast','Směr','Vzdáleně','Místní povolení','Výsledek'],'areas')
        policies=banner('Oprávnění souborových přenosů',connection+' '+act('Ověřit nabídku a oprávnění','list')+' '+act('Obnovit připojení','refresh')+status+'<p>Ruční přenosy. Výběr pouze omezuje oprávnění povolená na vzdáleném serveru. Automatická synchronizace není aktivní.</p>'+areas+act('Uložit výběr oblastí','policy'),True)
        mapping=banner('Distribuční balíčky','<p>Vyberte projekt a nastavte jeho distribuční připojení a výchozí cesty. Samotné stažení a instalace jsou v podzáložce projektu.</p><div class="ft-fields"><label>App / Projekt <select data-rwf="project"></select></label><label>Zdrojová cesta <input data-rwf="source"></label><label>Cílový podadresář <input data-rwf="target"></label><label>Výchozí verze <input data-rwf="version"></label><label>Typ archivu <select data-rwf="kind"><option value="source">Zdrojové kódy</option><option value="checkpoint">Checkpoint</option></select></label></div>'+act('Uložit profil projektu','profile')+' '+act('Odebrat přiřazení','unassign')+ '<details><summary>JSON / YAML</summary>'+act('Vygenerovat JSON','code')+'<textarea data-rwf="code" rows="7" spellcheck="false"></textarea>'+act('Uložit JSON/YAML','import')+'</details>'+table(['App / Projekt','Připojení','Cílový podadresář','Akce'],'profiles')+private_sources.render('configuration'))
        history=history_panel('Historie přenosů')
        more=more_panel('<p>Místní soubory bez jednoznačných metadat zůstávají dostupné k ruční kontrole. Není dovoleno z jejich názvů odvozovat instalaci nebo projekt.</p>'+act('Načíst nepřiřazené místní soubory','local')+table(['Soubor','Typ','Velikost','Akce'],'local'))
        return start+render_order(layout,'rosap.distribution.transfers',{'sync':policies,'packages':mapping,'history':history,'more':more},device)+'</section>'
    # The connection is selected automatically from Distribution; no API settings here.
    lead='<div class="rw-project-source"><span data-rwf="connection-label">Distribuční zdroj zatím neověřen.</span> '+act('Načíst dostupné verze a soubory','list')+' '+act('Obnovit místní evidenci','refresh')+'</div>'+status
    files=banner('Verze a instalace','<p>Dostupné verze jsou řazeny od nejnovější. Stažení neznamená instalaci. Instalační akce se nabídne po ověření podporovaného adaptéru.</p>'+table(['Verze','Soubor','Původ','Velikost','Akce'],'packages')+ '<h4>Přímé veřejné / privátní zdroje</h4>'+table(['Verze','Soubor','Zdroj','Stav','Akce'],'direct')+'<h4>Místní balíčky a revize</h4>'+act('Načíst místní soubory','local')+table(['Verze','Soubor','Velikost','Stav','Akce'],'local'))
    sources=banner('Zdrojové kódy a checkpointy','<p>Neveřejný přenos archivu na nakonfigurovaný ROSAP Web. Web musí pro tento projekt povolit nahrávání. Přímý upload instalačních balíčků a dokumentace tato verze Web API neposkytuje.</p><div class="ft-fields"><label>Zdrojová cesta <input data-rwf="source" placeholder="Úplná cesta k archivu"></label><label>Verze <input data-rwf="version" placeholder="0.0.1"></label><label>Typ <select data-rwf="kind"><option value="source">Zdrojové kódy</option><option value="checkpoint">Checkpoint</option></select></label></div><label><input type="checkbox" data-rwf="confirm"> Ověřil jsem, že archiv neobsahuje klíče, hesla ani citlivé provozní údaje.</label><p>'+act('Nahrát neveřejně na Web','upload')+(' '+act('Vytvořit archiv běžících zdrojů','export') if project=='rosap_ha' else '')+'</p>'+table(['Verze','Soubor','Velikost','Stav','Akce'],'local-other'))
    doc=banner('Dokumentace a historie',('<p>Společná interní dokumentace ROSAP, kterou vzdálený katalog eviduje u ROSAP Webu. Přístup musí být povolen na Webu.</p>'+table(['Verze','Soubor','Původ','Velikost','Akce'],'docs')+'<h4>Místní dokumentace a revize</h4>'+table(['Verze','Soubor','Velikost','Stav','Akce'],'local-docs')) if project=='rosap_ha' else '<p>Projektová dokumentace zatím není nabízena samostatným Web API. Zachované soubory a historie se zobrazí v místní evidenci, pokud jsou označené tímto projektem.</p>')
    history=history_panel('Historie přenosů a aktualizací')
    panels={'info':banner('Základní informace',info,True),'versions':files,'sources':sources,'docs':doc,'database':db or banner('Databáze a datová úložiště','<p>Neověřeno.</p>'),'history':history,'more':more_panel(extra+(private_sources.render('pilot') if project=='rosap_guest' else ''))}
    return start+lead+render_order(layout,'rosap.workspace.panels.'+project,panels,device)+'</section>'

def connection_panel():
    return '''<section data-rwc-root><div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr><th>App / Projekt</th><th>Typ</th><th>Stav</th><th>Akce</th></tr></thead><tbody data-rwc="rows"></tbody></table></div><p data-rwc="counts">Načítám připojení…</p><p data-rwc="status" role="status"></p><details class="rosap-local-banner" data-rwc="connect"><summary>Připojit</summary><button type="button" data-rwc-act="manual">Připojit ručně</button> <button type="button" data-rwc-act="code">Připojit JSON / YAML</button><section data-rwc="import" hidden><label>Připojovací kód<textarea data-rwc="text" rows="6" maxlength="8192" autocomplete="off" spellcheck="false"></textarea></label><button type="button" data-rwc-act="import">Uložit připojení</button> <button type="button" data-rwc-act="cancel">Zrušit</button></section><section data-rwc="editor" hidden><div class="ft-fields"><label>Název <input data-rwc="name" maxlength="80"></label><label>HTTPS URL <input data-rwc="url" type="url" maxlength="2048"></label><label>Klíč <input data-rwc="key" type="password" autocomplete="new-password" placeholder="Prázdný ponechá klíč u stejné URL"></label><label>Typ <select data-rwc="protocol"><option value="modular">Modulární HTTPS/API</option><option value="test">TEST</option></select></label><label data-rwc="location-label">ID místní lokality pro API klíč <input data-rwc="location" maxlength="80"></label><label data-rwc="limit-label" hidden>Dávka TEST <input data-rwc="limit" type="number" min="1" max="100" value="10"></label><label>Interval (s) <input data-rwc="interval" type="number" min="60" max="3600" value="60"></label></div><p><label><input data-rwc="enabled" type="checkbox" checked> Aktivní</label> <label><input data-rwc="notify" type="checkbox"> Oznámení HA</label></p><button type="button" data-rwc-act="save">Uložit připojení</button> <button type="button" data-rwc-act="cancel">Zrušit</button></section></details><div data-rwc="detail" hidden></div></section>'''


def table_conn_history():
    return '<div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr><th>Čas</th><th>API</th><th>Stav</th><th>Výsledek</th></tr></thead><tbody data-rwc-history></tbody></table></div>'
