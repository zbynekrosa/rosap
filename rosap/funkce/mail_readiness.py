"""Read-only preflight; never starts a flow or sends credentials."""
import json
from urllib.error import HTTPError
import overview
import mail_inventory


def handlers():
    with overview.request('/core/api/config/config_entries/flow_handlers', timeout=10) as r:
        raw = r.read(1048577)
    if len(raw)>1048576: raise ValueError('Limit')
    result=json.loads(raw)
    if not isinstance(result,list) or not all(isinstance(x,str) for x in result):
        raise ValueError('Neznámý formát API')
    return set(result)


def check(identity, reader=None, snapshot=None):
    reader=reader or handlers
    snapshot=snapshot or mail_inventory.snapshot
    rows=[]
    def add(label,value): rows.append({'label':label,'value':value})
    try:
        h=reader()
        add('API Home Assistant','Dostupné (čtení)')
    except HTTPError as exc:
        h=None; add('API Home Assistant','HTTP '+str(exc.code))
    except Exception:
        h=None; add('API Home Assistant','Neověřeno')
    try:
        inv=snapshot(identity)['inventory']
        add('Místní lokalita',inv['location_name'])
    except Exception:
        inv=None; add('Místní lokalita / evidence','Nedostupná')
    for domain in ('imap','smtp'):
        add('Podpora '+domain.upper(),'Dostupná' if h is not None and domain in h else 'Nenalezena v nabídce HA' if h is not None else 'Neověřeno')
        add('Aktivní konfigurace '+domain.upper(),str(sum(a['type']==domain for a in inv['accounts'])) if inv is not None else 'Neověřeno')
    add('Oprávnění k založení integrací','Neověřeno – čtení API nestačí')
    add('Šifrovaná konfigurace','Dosud nepodporována')
    add('Skutečný import','Blokován – pouze náhled')
    return {'checks':rows,'can_import':False}
