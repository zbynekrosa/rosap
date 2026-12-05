"""Local preflight: start and cancel only IMAP/SMTP user flows; never submit credentials."""
import json, os, re
from urllib.request import Request, build_opener
from mistni_server import NoRedirect
from threading import Lock

_probe_lock = Lock()
FLOW_PATH = "/core/api/config/config_entries/flow"

def flow_request(method, path, payload=None, timeout=8):
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token: raise ValueError("Supervisor token unavailable")
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    data = json.dumps(payload).encode() if payload is not None else None
    with build_opener(NoRedirect()).open(Request("http://supervisor" + path, data=data, headers=headers, method=method), timeout=timeout) as r:
        raw = r.read(1048577)
        if len(raw)>1048576: raise ValueError("Limit")
        return json.loads(raw) if raw else {}

def probe(domain, request=None):
    if domain not in ("imap", "smtp"): raise ValueError("Unsupported domain")
    request = request or flow_request
    if not _probe_lock.acquire(blocking=False): return "Probíhá jiná kontrola", False
    try:
        try:
            result = request("POST", FLOW_PATH, {"handler":domain})
        except HTTPError as exc:
            return (f"HTTP {exc.code} – " + ("oprávnění odmítnuto" if exc.code in (401,403) else "zahájení selhalo"), False)
        except Exception:
            return "Zahájení neověřeno (API nebo časový limit)", False
        if not isinstance(result,dict): return "Neznámá odpověď HA", False
        kind = result.get("type")
        if kind == "abort": return "HA ukončil konfigurační proces", False
        if kind == "create_entry": return "Neočekávané vytvoření – zkontrolujte integrace HA", False
        fid = result.get("flow_id")
        if not isinstance(fid,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",fid): return "Nelze bezpečně ukončit formulář – zkontrolujte HA", False
        try:
            request("DELETE", FLOW_PATH+"/"+fid)
        except HTTPError as exc:
            if exc.code != 404: return "Formulář zahájen, ukončení nepotvrzeno", False
        except Exception:
            return "Formulář zahájen, ukončení nepotvrzeno", False
        return ("Zahájení povoleno, formulář ukončen", True) if kind in ("form","menu") else ("Nečekaný krok, formulář ukončen", False)
    finally:
        _probe_lock.release()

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


def check(identity, reader=None, snapshot=None, prober=None):
    reader=reader or handlers
    snapshot=snapshot or mail_inventory.snapshot
    prober=prober or probe
    rows=[]; permissions=[]
    def add(label,value,domain=None): rows.append({'label':label,'value':value,'domain':domain})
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
        supported=h is not None and domain in h
        count=sum(a['type']==domain for a in inv['accounts']) if inv is not None else None
        add('Podpora '+domain.upper(),'Dostupná' if supported else 'Nenalezena v nabídce HA' if h is not None else 'Neověřeno')
        add('Aktivní konfigurace '+domain.upper(),str(count) if count is not None else 'Neověřeno',domain if supported and count==0 else None)
        if supported:
            value,ok=prober(domain); permissions.append(ok)
            add('Oprávnění Config Flow '+domain.upper(),value,domain if not ok else None)
            if count==0: add('Příprava '+domain.upper(),'Žádný účet. Není nutný pomocný účet; lze přidat skutečný účet v HA.',domain)
        else: add('Oprávnění Config Flow '+domain.upper(),'Neověřeno – podpora nepotvrzena')
    add('Šifrovaná konfigurace','Offline AES-256-GCM – vyžaduje přenosové heslo')
    add('Skutečný import','Dostupný v šifrovaném přenosu; výsledek závisí na HA')
    return {'checks':rows,'can_import':inv is not None and len(permissions)==2 and all(permissions)}
