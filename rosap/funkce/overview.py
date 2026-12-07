"""Read-only local Supervisor monitoring; never restore, delete or upload."""
import json, os, re, time, secrets, math
from threading import RLock
from urllib.request import Request, build_opener
from mistni_server import NoRedirect
from operational_db import STORE, stamp

SLUG = re.compile(r'[a-zA-Z0-9_-]{1,64}\Z')

def request(path, timeout=8):
    token = os.environ.get('SUPERVISOR_TOKEN')
    if not token: raise ValueError('Supervisor není dostupný.')
    return build_opener(NoRedirect()).open(Request('http://supervisor'+path, headers={'Authorization':'Bearer '+token}), timeout=timeout)

def data(path):
    with request(path) as r: raw=r.read(4194305)
    if len(raw)>4194304: raise ValueError('Odpověď je příliš velká.')
    j=json.loads(raw)
    if j.get('result')!='ok' or not isinstance(j.get('data'),dict): raise ValueError('Supervisor odmítl požadavek.')
    return j['data']

def number(v):
    return v if type(v) in (int,float) and math.isfinite(v) and v>=0 else None

def resources():
    result={}
    for key,path,fields in [('disk','/host/info',('disk_total','disk_used','disk_free')),('core','/core/stats',('cpu_percent','memory_usage','memory_limit','memory_percent')),('supervisor','/supervisor/stats',('cpu_percent','memory_usage','memory_limit','memory_percent'))]:
        try:
            d=data(path); result[key]={k:number(d.get(k)) for k in fields}
        except Exception: result[key]=None
    if any(v is not None for v in result.values()):
        STORE.append('resource_history',{'time':stamp(),**result},trim=True)
    return result

def backups():
    rows=[]
    for b in data('/backups/info').get('backups',[]):
        if not isinstance(b,dict) or not isinstance(b.get('slug'),str) or not SLUG.fullmatch(b['slug']): continue
        loc=b.get('locations'); loc=loc if isinstance(loc,list) else [b['location']] if 'location' in b else []
        local=any(x is None or x=='.local' for x in loc)
        size=number(b.get('size_bytes'))
        if size is None and number(b.get('size')) is not None: size=round(b['size']*1048576)
        attrs=b.get('location_attributes'); attrs=attrs if isinstance(attrs,dict) else {}
        la=attrs.get('.local',{}); la=la if isinstance(la,dict) else {}
        rows.append(dict(slug=b['slug'],name=str(b.get('name',''))[:300],date=str(b.get('date',''))[:80],type=str(b.get('type',''))[:40],size=size,local_size=number(la.get('size_bytes')) if local else None,locations=['Místní' if x is None or x=='.local' else 'Nabu Casa' if x=='.cloud_backup' else str(x)[:120] for x in loc],local=local,protected=b.get('protected') if type(b.get('protected')) is bool else None))
    return rows

class Tickets:
    def __init__(self): self.lock=RLock(); self.items={}
    def issue(self,user,slug):
        if not isinstance(slug,str) or not SLUG.fullmatch(slug) or not any(b['slug']==slug and b['local'] for b in backups()): raise ValueError('Místní záloha není dostupná.')
        with self.lock:
            now=time.monotonic(); self.items={k:v for k,v in self.items.items() if v[0]>now}
            if len(self.items)>=64: raise ValueError('Příliš mnoho požadavků.')
            t=secrets.token_urlsafe(32); self.items[t]=(now+60,user,slug); return t
    def consume(self,user,t):
        with self.lock:
            v=self.items.get(t)
            if not v or v[0]<time.monotonic() or v[1]!=user: raise ValueError('Neplatné povolení ke stažení.')
            del self.items[t]; return v[2]

def render():
    return '''<section class="rosap-overview" data-overview><details class="rosap-local-banner"><summary>Vytížení a disky místního HA</summary><p>CPU a RAM: jednotlivé kontejnery, nikoli celý hostitel. Disk: systémové úložiště HA.</p><button type="button" data-ov="resources">Obnovit údaje</button><div data-ov-res role="status">Rozbalte a načtěte údaje.</div></details><details class="rosap-local-banner" data-ov-backups><summary>Zálohy Home Assistantu</summary><div class="ri-actions"><button type="button" data-ov="backups">Obnovit seznam</button><label>Umístění <select data-ov-filter><option value="all">Všechna</option><option value="local">Místní</option><option value="other">Ostatní</option></select></label><details><summary>Sloupce</summary><div data-ov-cols></div></details></div><p data-ov-msg role="status">Dosud nenačteno.</p><div class="mi-table-wrap"><table><thead data-ov-head></thead><tbody data-ov-rows></tbody></table></div><p>Stažení pouze místní kopie. Nabu Casa a síťové kopie: použijte správu záloh HA. Žádné mazání ani obnova.</p></details></section>'''


def server_summary(local, version):
    from html import escape
    snap = getattr(local, 'cached', None) or {}
    def d(key): return snap.get(key, {}).get('data', {})
    host, system, core, os_info, supervisor = (d(k) for k in ('host','system','core','os','supervisor'))
    rows = [('Hostitel',host.get('hostname') or system.get('hostname')), ('Platforma',host.get('operating_system') or system.get('operating_system')), ('Hardware',core.get('machine') or system.get('machine')), ('Architektura',core.get('arch') or system.get('arch')), ('Home Assistant Core',core.get('version') or system.get('homeassistant')), ('Home Assistant OS',os_info.get('version') or system.get('hassos')), ('Supervisor',supervisor.get('version') or system.get('supervisor')), ('ROSAP HA',version)]
    return '<section class="rosap-server-summary"><h3>Místní server</h3><div class="rosap-summary-grid">'+''.join('<div><small>'+escape(k)+'</small><strong>'+escape(str(v if v is not None and v != '' else 'Neověřeno'))+'</strong></div>' for k,v in rows)+'</div><small>Údaje z místní diagnostiky Supervisoru. Pokud nejsou načtené, obnovte stránku.</small></section>'


def panels():
    html=render()
    split=html.index('<details class="rosap-local-banner" data-ov-backups>')
    return {
        'resources':'<details class="rosap-local-banner" data-ov-panel="disk"><summary>Úložiště a disky</summary><p>Systémové úložiště dle Supervisoru; nejde o inventuru všech fyzických disků.</p><button type="button" data-ov="disk">Obnovit údaje</button><div data-ov-disk role="status">Rozbalte pro načtení údajů.</div></details>',
        'statistics':'<details class="rosap-local-banner" data-ov-panel="statistics"><summary>Vytížení a statistiky</summary><p>CPU a RAM jednotlivých kontejnerů Core a Supervisoru, nikoli celý hostitel.</p><button type="button" data-ov="statistics">Obnovit údaje</button><div data-ov-statistics role="status">Rozbalte pro načtení údajů.</div></details>',
        'backups':html[split:html.rindex('</section>')]
    }
