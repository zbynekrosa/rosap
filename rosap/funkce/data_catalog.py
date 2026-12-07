"""Read-only local source inventory and explicitly granted remote catalog."""
from pathlib import Path
from contextlib import closing
import sqlite3
from html import escape
import remote_api
import file_transfer

KINDS=('database','application','device','service','storage')

def inventory(path=Path('/data/evidence/rosap_ha.sqlite3')):
    path=Path(path)
    if not path.is_file() or path.is_symlink() or path.parent.is_symlink():
        raise ValueError('Databáze není dostupná.')
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=2)) as db:
        db.execute('PRAGMA query_only=ON')
        tables=db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name LIMIT 101").fetchall()
        return [{'name':t[0],'fields':[r[0] for r in db.execute('SELECT name FROM pragma_table_info(?) LIMIT 200',(t[0],))]} for t in tables[:100]]

def local_identity(identity):
    d=getattr(identity,'data',None) or {}
    loc=d.get('location_name') if d.get('configured') and not getattr(identity,'error',False) else None
    return 'ROSAP HA ('+str(loc or 'nenastavena')+')'

def render(identity):
    h=lambda x:escape(str(x),quote=True)
    name=h(local_identity(identity))
    try:
        tables=inventory(); state='Metadata dostupná'; count=str(len(tables))
        details='<details id="rw-local-tables"><summary>Detail tabulek a sloupců</summary><div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr><th>Tabulka</th><th>Sloupce</th></tr></thead><tbody>'+''.join('<tr><td>'+h(t['name'])+'</td><td>'+h(', '.join(t['fields']))+'</td></tr>' for t in tables)+'</tbody></table></div></details>'
        action='<button type="button" data-rw-local-detail>Tabulky a sloupce</button>'
    except (ValueError,OSError,sqlite3.Error): state='Nedostupné'; count='—'; details=''; action='—'
    return '<p>Místní převodník: '+name+'</p><div class="rosap-table-scroll"><table class="rosap-server-table rw-source-table"><thead><tr><th>Datový zdroj</th><th>Typ</th><th>Tabulky</th><th>Stav</th><th>Akce</th></tr></thead><tbody><tr><td>'+name+'</td><td>SQLite</td><td>'+count+'</td><td>'+state+'</td><td>'+action+'</td></tr></tbody></table></div>'+details+'<p>Inventura pouze pro čtení, limit 100 tabulek / 200 sloupců na tabulku.</p><details><summary>Připojit další datový zdroj</summary><p>Databáze, aplikace, externí zařízení, služby nebo úložiště vyžadují odpovídající adaptér. V této verzi je dostupná pouze vestavěná SQLite inventura; nové zdroje nelze uložit.</p></details>'

def mapping_panel(identity):
    # Local schema only, no row values or writable configuration.
    import json
    try: tables=inventory()
    except (ValueError,OSError,sqlite3.Error): tables=[]
    schema=escape(json.dumps(tables,ensure_ascii=False),quote=True)
    return '<div id="rw-schema-map" data-local="'+schema+'"><p>Pracovní náhled mapování metadat. Žádné ukládání pravidla, přenos hodnot ani zápis.</p><div class="rw-map-grid"><section><h4>Vzdálená strana</h4><p data-map="peer">Nejprve načtěte vzdálený katalog.</p><label>Datový zdroj <select data-map="source"></select></label><label>Datová oblast <select data-map="area"></select></label></section><section><h4>Místní strana</h4><p>'+escape(local_identity(identity))+'</p><p>Datový zdroj: SQLite – místní evidence</p><label>Tabulka <select data-map="table"></select></label></section></div><div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr><th>Vzdálené pole</th><th>Místní sloupec</th></tr></thead><tbody data-map="fields"></tbody></table></div><p data-map="status" role="status">Čeká na načtení katalogu a výběr tabulek.</p></div>'

def remote(connection_id):
    c=next((x for x in remote_api.services() if x.get('id')==connection_id and x.get('enabled',True) and x.get('protocol')=='modular'),None)
    if not c: raise ValueError('Vyberte aktivní modulární připojení.')
    m=file_transfer.manifest(c).get('data_catalog',{})
    if not isinstance(m,dict) or m.get('enabled') is not True: raise ValueError('Vzdálený katalog není povolen.')
    v=file_transfer.json_request(c,'data_catalog')
    if v.get('module')!='data_catalog' or v.get('location_id')!=c['location']: raise ValueError('Neshoda identity API.')
    def label(x):
        if not isinstance(x,str) or not 1<=len(x)<=200: raise ValueError('Neplatný katalog.')
        return x
    def entries(x,limit):
        if not isinstance(x,list) or len(x)>limit: raise ValueError('Neplatný katalog.')
        return x
    try:
        i=v['identity']; identity={'app':label(i['app']),'location':label(i['location']) if i.get('location') else None}
        sources=[]
        for s in entries(v['sources'],50):
            if s['kind'] not in KINDS: raise ValueError('Neplatný typ zdroje.')
            areas=[]
            for a in entries(s['areas'],100):
                areas.append({'id':label(a['id']),'name':label(a['name']),'fields':[label(f) for f in entries(a['fields'],200)]})
            sources.append({'id':label(s['id']),'name':label(s['name']),'kind':s['kind'],'areas':areas})
        return {'identity':identity,'sources':sources}
    except (KeyError,TypeError,AttributeError): raise ValueError('Neplatný katalog.') from None

def remote_panel():
    opts=''.join('<option value="'+escape(str(c['id']),quote=True)+'">'+escape(str(c.get('name') or 'Připojení')+' – identita po ověření')+'</option>' for c in remote_api.services() if c.get('enabled',True) and c.get('protocol')=='modular')
    return '<p>Načtěte popis dat povolený vzdáleným převodníkem. Bez hodnot a zápisu.</p><div id="rw-data-catalog"><select aria-label="Připojení"><option value="">Vyberte připojení</option>'+opts+'</select> <button type="button">Načíst katalog</button><p role="status"></p><div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr><th>Datový zdroj</th><th>Datová oblast</th><th>Počet polí</th><th>Akce</th></tr></thead><tbody></tbody></table></div></div>'
