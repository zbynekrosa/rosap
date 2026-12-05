"""Local administrator-only encrypted mail transfer. No plaintext export or HA storage writes."""
import base64, json, os, re, stat, threading
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from urllib.error import HTTPError
import mail_inventory as mi
import mail_readiness as mr

MAGIC=b'ROSAPMAIL\x02'
LIMIT=300000
LOCK=threading.Lock()
FIELDS={ 'imap':set('username password server port charset folder search event_message_data ssl_cipher_list verify_ssl'.split()), 'smtp':set('sender sender_name server port encryption username password verify_ssl'.split()) }
OPTIONS={'timeout','reply_to','reply_to_name'}
RECEIPTS=Path('/data/mail_transfer_receipts.json')

def entries(path=None):
    p=path or mi.PATH
    if p.parent.is_symlink() or p.is_symlink(): raise ValueError('Nepovolená cesta evidence.')
    with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode): raise ValueError('Neplatná evidence.')
        raw=f.read(mi.MAX_BYTES+1)
    if len(raw)>mi.MAX_BYTES: raise ValueError('Limit evidence.')
    d=json.loads(raw)
    if d.get('key')!='core.config_entries' or d.get('version')!=1 or not isinstance(d.get('data',{}).get('entries'),list): raise ValueError('Neznámá evidence HA.')
    return d['data']['entries']

def local(identity):
    if not identity or identity.error: raise ValueError('Nejdříve nastavte identitu lokality.')
    d=identity.identity.read(); loc={'id':d.get('installation_id'),'name':d.get('location_name')}
    if not d.get('configured') or not mi.location_valid(loc): raise ValueError('Nejdříve nastavte identitu lokality.')
    return loc

def address(domain,d): return d.get('username') if domain=='imap' else d.get('sender')
def key(domain,d):
    a=address(domain,d)
    return domain+':'+a.strip().casefold() if isinstance(a,str) and a.strip() else None

def validate(r):
    if not isinstance(r,dict) or set(r)!={'domain','data','source'} or not mi.location_valid(r['source']): raise ValueError('Neplatný záznam přenosu.')
    dom=r['domain']; d=r['data']
    if dom not in FIELDS or not isinstance(d,dict) or set(d)-FIELDS[dom]-({'options'} if dom=='smtp' else set()): raise ValueError('Nepodporované schéma pošty.')
    for k in ('server','username','password'):
        if not isinstance(d.get(k),str) or not 1<=len(d[k])<=4096: raise ValueError('Chybí přihlašovací údaj.')
    a=address(dom,d)
    if not isinstance(a,str) or not mi.EMAIL.fullmatch(a) or not mi.HOST.fullmatch(d['server']): raise ValueError('Neplatná adresa účtu nebo serveru.')
    if type(d.get('port')) is not int or not 1<=d['port']<=65535 or d.get('verify_ssl') is not True: raise ValueError('Vyžadováno bezpečné TLS a platný port.')
    if dom=='imap':
        if d['port']!=993 or d.get('ssl_cipher_list','python_default') not in ('python_default','intermediate','modern'): raise ValueError('Nepodporované zabezpečení IMAP.')
        if any(not isinstance(d.get(k,''),str) for k in ('charset','folder','search')) or not isinstance(d.get('event_message_data',[]),list) or any(x not in ('text','headers') for x in d.get('event_message_data',[])): raise ValueError('Nepodporované parametry IMAP.')
    else:
        if d.get('encryption') not in ('tls','starttls') or not isinstance(d.get('options'),dict) or set(d['options'])-OPTIONS: raise ValueError('Nepodporované nastavení SMTP.')
        o=d['options']
        if 'timeout' in o and (type(o['timeout']) is not int or not 1<=o['timeout']<=1800): raise ValueError('Neplatný timeout SMTP.')
        if any(not isinstance(o[k],str) for k in ('reply_to','reply_to_name') if k in o) or ('sender_name' in d and not isinstance(d['sender_name'],str)): raise ValueError('Nepodporované nastavení SMTP.')
    return r

def read_receipts():
    if not RECEIPTS.exists(): return {}
    d=json.loads(RECEIPTS.read_text());
    if not isinstance(d,dict): raise ValueError('Historie importu je neplatná.')
    return d

def save_receipt(k,v):
    d=read_receipts(); d[k]=v
    tmp=RECEIPTS.with_suffix('.tmp')
    fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as f: json.dump(d,f,ensure_ascii=False); f.flush(); os.fsync(f.fileno())
    os.replace(tmp,RECEIPTS)

def collect(identity, selection):
    loc=local(identity); out=[]; seen=set(); receipts=read_receipts()
    if selection!='all' and (not isinstance(selection,str) or not mi.EMAIL.fullmatch(selection)): raise ValueError('Vyberte účet nebo všechny účty.')
    for e in entries():
        dom=e.get('domain'); d=e.get('data',{})
        if dom not in FIELDS or e.get('disabled_by') is not None: continue
        a=address(dom,d)
        if selection!='all' and (not isinstance(a,str) or a.casefold()!=selection.casefold()): continue
        if not isinstance(d,dict) or set(d)-FIELDS[dom] or e.get('version')!=1 or e.get('minor_version',1)!=1: raise ValueError('Účet používá nepodporované schéma HA; export zastaven.')
        data=dict(d); opts=e.get('options') or {}
        if dom=='smtp': data['options']=opts
        elif opts: raise ValueError('Nepodporované volby IMAP.')
        k=key(dom,d); receipt=receipts.get(k,{})
        source=receipt.get('source') if receipt.get('entry_id')==e.get('entry_id') and mi.location_valid(receipt.get('source')) else loc
        r=validate({'domain':dom,'data':data,'source':source})
        if k in seen: raise ValueError('Duplicitní zdrojové konfigurace; export zastaven.')
        seen.add(k);out.append(r)
    if not 1<=len(out)<=200: raise ValueError('Žádné účty nebo překročen limit 200 konfigurací.')
    return {'sender':loc,'rows':out}

def derive(p,s):
    if not isinstance(p,str) or not 16<=len(p)<=1024: raise ValueError('Přenosové heslo musí mít nejméně 16 znaků.')
    return Scrypt(salt=s,length=32,n=2**17,r=8,p=1).derive(p.encode())

def encrypt(doc,p):
    raw=json.dumps(doc,ensure_ascii=False).encode(); salt=os.urandom(16); nonce=os.urandom(12); header=MAGIC+salt+nonce
    if len(raw)>LIMIT-100: raise ValueError('Příliš velký export; rozdělte účty.')
    return base64.b64encode(header+AESGCM(derive(p,salt)).encrypt(nonce,raw,header)).decode()

def decrypt(blob,p):
    try:
        if not isinstance(blob,str) or len(blob)>LIMIT*4//3+8: raise ValueError()
        raw=base64.b64decode(blob,validate=True); n=len(MAGIC)
        if not raw.startswith(MAGIC) or not n+44<=len(raw)<=LIMIT: raise ValueError()
        doc=json.loads(AESGCM(derive(p,raw[n:n+16])).decrypt(raw[n+16:n+28],raw[n+28:],raw[:n+28]))
        if set(doc)!={'sender','rows'} or not mi.location_valid(doc['sender']) or not isinstance(doc['rows'],list) or not 1<=len(doc['rows'])<=200: raise ValueError()
        keys=set()
        for r in doc['rows']:
            validate(r); k=key(r['domain'],r['data'])
            if k in keys: raise ValueError()
            keys.add(k)
        return doc
    except Exception: raise ValueError('Soubor nelze ověřit nebo rozšifrovat. Zkontrolujte heslo a formát.') from None

def existing():
    return {key(e.get('domain'),e.get('data',{})) for e in entries() if e.get('domain') in FIELDS}

def state(k,known,receipts):
    if k in known: return 'Existuje – přeskočit'
    if k in receipts and receipts[k].get('state') != 'rejected': return 'Dřívější pokus – ověřte v HA (blokováno)'
    return 'Připraveno'

def preview(doc,loc):
    known=existing(); receipts=read_receipts()
    return {'sender':doc['sender'],'target':loc,'rows':[{'index':i,'domain':r['domain'],'address':address(r['domain'],r['data']),'source':r['source'],'status':state(key(r['domain'],r['data']),known,receipts)} for i,r in enumerate(doc['rows'])]}

def create(r):
    dom=r['domain']; d=r['data']; k=key(dom,d)
    if state(k,existing(),read_receipts())!='Připraveno': return 'Přeskočeno – existuje nebo dřívější pokus'
    fid=None; submitted=False; completed=False
    try:
        f=mr.flow_request('POST',mr.FLOW_PATH,{'handler':dom})
        fid=f.get('flow_id')
        if f.get('type')!='form' or f.get('step_id')!='user' or not isinstance(fid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',fid): return 'Nepodporovaný počáteční krok HA'
        schema=f.get('data_schema'); fields={x['name']:x for x in schema if isinstance(x,dict) and 'name' in x}
        if set(d)-set(fields) or any(x.get('required') and name not in d for name,x in fields.items()): return 'Schéma HA se liší – nezaloženo'
        save_receipt(k,{'source':r['source'],'state':'pending'})
        submitted=True
        result=mr.flow_request('POST',mr.FLOW_PATH+'/'+fid,d,timeout=45)
        if result.get('type')=='create_entry':
            entry=result.get('result',{}); eid=entry.get('entry_id') if isinstance(entry,dict) else None
            save_receipt(k,{'source':r['source'],'state':'created','entry_id':eid}); completed=True
            return 'Založeno – ověřte funkčnost v HA'
        # Definite non-creation: permit retry after verified flow cancellation.
        mr.flow_request('DELETE',mr.FLOW_PATH+'/'+fid); fid=None
        save_receipt(k,{'source':r['source'],'state':'rejected'})
        return 'HA konfiguraci nepřijal nebo vyžaduje další krok; ověřte v HA'
    except HTTPError as e:
        return 'HTTP '+str(e.code)+(' – výsledek ověřte v HA' if submitted else ' – zahájení odmítnuto')
    except Exception:
        return 'Výsledek neověřen – zkontrolujte integrace HA' if submitted else 'Zahájení selhalo'
    finally:
        if isinstance(fid,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}',fid) and not completed:
            try: mr.flow_request('DELETE',mr.FLOW_PATH+'/'+fid)
            except Exception: pass

def execute(identity,action,data):
    if not LOCK.acquire(blocking=False): raise ValueError('Probíhá jiný přenos.')
    try:
        p=data.get('passphrase'); loc=local(identity)
        if action=='secure_export':
            if p!=data.get('confirmation'): raise ValueError('Přenosová hesla se neshodují.')
            doc=collect(identity,data.get('selection')); return {'blob':encrypt(doc,p),'count':len(doc['rows'])}
        doc=decrypt(data.get('blob'),p)
        if action=='secure_preview': return preview(doc,loc)
        if action!='secure_apply' or data.get('confirm') is not True or data.get('target')!=loc['id']: raise ValueError('Chybí potvrzení místní lokality.')
        i=data.get('index')
        if type(i) is not int or not 0<=i<len(doc['rows']): raise ValueError('Neplatný výběr.')
        r=doc['rows'][i]; return {'status':create(r)}
    finally: LOCK.release()
