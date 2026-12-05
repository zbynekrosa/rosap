"""Explicit administrator initiated HTTPS inventory transfer; no redirects."""
import json, re, urllib.request, urllib.error, ssl
from pathlib import Path
import os, tempfile
import mail_inventory
PATH=Path('/data/mail-web-key.json')
URL='https://www.rosap.cz/wp-admin/admin-post.php?action=rosap_mail_api'
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def execute(identity, action, data):
    if not identity or identity.error: raise ValueError('Identita není dostupná.')
    local=identity.identity.read()
    if not local.get('configured'): raise ValueError('Nejprve nastavte identitu.')
    site=local['installation_id']
    if action=='web_status': return {'location_id':site,'configured':PATH.is_file()}
    if action=='web_key':
        key=data.get('key')
        if not isinstance(key,str) or not re.fullmatch('[0-9a-f]{64}',key): raise ValueError('Neplatný klíč.')
        fd,p=tempfile.mkstemp(dir=PATH.parent)
        try:
            with os.fdopen(fd,'w') as f: json.dump({'id':site,'key':key},f)
            os.replace(p,PATH)
        finally:
            if os.path.exists(p): os.unlink(p)
        return {'configured':True}
    if action=='web_forget':
        PATH.unlink(missing_ok=True); return {'configured':False}
    try: cfg=json.loads(PATH.read_text())
    except (OSError,ValueError): raise ValueError('Nejprve nastavte klíč ROSAP Web.') from None
    if cfg.get('id')!=site: raise ValueError('Klíč patří jiné lokalitě.')
    op={'web_list':'list','web_download':'download','web_upload':'upload'}[action]
    url=URL+'&op='+op; payload=None
    if op=='download':
        source=data.get('source')
        if not isinstance(source,str) or not re.fullmatch('[A-Za-z0-9_-]{1,80}',source): raise ValueError('Neplatný zdroj.')
        url+='&source='+source
    if op=='upload': payload=json.dumps(mail_inventory.snapshot(identity)['provenance_inventory'],ensure_ascii=False).encode()
    req=urllib.request.Request(url,data=payload,headers={'X-ROSAP-Location':site,'X-ROSAP-Mail-Token':cfg['key'],'Content-Type':'application/json','Accept':'application/json'})
    try:
        with urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()),urllib.request.ProxyHandler({})).open(req,timeout=20) as r: raw=r.read(500001)
        if len(raw)>500000: raise ValueError('Odpověď webu je příliš velká.')
        result=json.loads(raw)
    except (OSError,ValueError) as e: raise ValueError('Spojení s ROSAP Web selhalo. Zkontrolujte klíč a oprávnění.') from None
    if op=='download': return mail_inventory.preview_import(identity,result)
    if op=='list':
        return {'locations':[{'location_id':x['location_id'],'location_name':x['location_name']} for x in result['locations'] if mail_inventory.location_valid({'id':x['location_id'],'name':x['location_name']})]}
    return {'saved':result.get('saved') is True}
