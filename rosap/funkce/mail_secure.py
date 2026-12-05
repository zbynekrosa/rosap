"""Local administrator-only encrypted mail transfer. No plaintext export or HA storage writes."""
import base64, json, os, re, stat, threading
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from urllib.error import HTTPError
import mail_inventory as mi
import mail_readiness as mr

MAGIC=b'ROSAPMAIL\x03'
OLD_MAGIC=b'ROSAPMAIL\x02'
SUBFLOW='/core/api/config/config_entries/subentries/flow'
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
    if not isinstance(r,dict) or set(r) not in ({'domain','data','source'},{'domain','data','source','recipients'}) or not mi.location_valid(r['source']): raise ValueError('Neplatný záznam přenosu.')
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
    if 'recipients' in r:
        if dom!='smtp': raise ValueError('Příjemci pouze pro SMTP.')
        validate_recipients(r['recipients'])
    return r

def validate_recipients(rows):
    if not isinstance(rows,list) or len(rows)>100: raise ValueError('Neplatný seznam příjemců.')
    seen=set()
    for x in rows:
        if not isinstance(x,dict) or set(x)!={'recipient','name'} or not isinstance(x['recipient'],str) or not mi.EMAIL.fullmatch(x['recipient']) or not isinstance(x['name'],str) or not 1<=len(x['name'])<=255 or x['recipient'].casefold() in seen: raise ValueError('Neplatný nebo duplicitní příjemce.')
        seen.add(x['recipient'].casefold())
    return rows

def recipients(entry):
    rows=entry.get('subentries',[])
    if not isinstance(rows,list): raise ValueError('Nepodporované podintegrace HA.')
    out=[]
    for x in rows:
        if x.get('subentry_type')!='recipient' or x.get('data',{}) not in ({},None) and set(x['data'])-{'old_recipient'}: raise ValueError('Nepodporovaná konfigurace příjemce.')
        out.append({'recipient':x.get('unique_id'),'name':x.get('title')})
    return validate_recipients(out)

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
    if selection!='all':
        if isinstance(selection,str): selection=[selection]
        if not isinstance(selection,list) or not 1<=len(selection)<=200 or any(not isinstance(a,str) or not mi.EMAIL.fullmatch(a) for a in selection): raise ValueError('Vyberte účty nebo všechny účty.')
        selection={a.casefold() for a in selection}
    for e in entries():
        dom=e.get('domain'); d=e.get('data',{})
        if dom not in FIELDS or e.get('disabled_by') is not None: continue
        a=address(dom,d)
        if selection!='all' and (not isinstance(a,str) or a.casefold() not in selection): continue
        if not isinstance(d,dict) or set(d)-FIELDS[dom] or e.get('version')!=1 or e.get('minor_version',1)!=1: raise ValueError('Účet používá nepodporované schéma HA; export zastaven.')
        data=dict(d); opts=e.get('options') or {}
        if dom=='smtp': data['options']=opts
        elif opts: raise ValueError('Nepodporované volby IMAP.')
        k=key(dom,d); receipt=receipts.get(k,{})
        source=receipt.get('source') if receipt.get('entry_id')==e.get('entry_id') and mi.location_valid(receipt.get('source')) else loc
        r=validate({'domain':dom,'data':data,'source':source,**({'recipients':recipients(e)} if dom=='smtp' else {})})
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
        if not raw.startswith((MAGIC,OLD_MAGIC)) or not n+44<=len(raw)<=LIMIT: raise ValueError()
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

def matching(r):
    k=key(r['domain'],r['data'])
    return [e for e in entries() if e.get('domain')==r['domain'] and key(r['domain'],e.get('data',{}))==k]

def recipient_plan(r):
    matches=matching(r)
    if len(matches)!=1: return None,[], 'Nejednoznačný nebo chybějící SMTP účet'
    e=matches[0]; d=e['data']; src=r['data']
    if e.get('disabled_by') is not None or any(d.get(k)!=src.get(k) for k in ('server','port','username','sender','encryption','verify_ssl')): return None,[], 'SMTP konfigurace se liší nebo je vypnutá'
    have={x['recipient'].casefold() for x in recipients(e)}
    return e,[x for x in r.get('recipients',[]) if x['recipient'].casefold() not in have],None

def row_status(r,known,receipts):
    k=key(r['domain'],r['data']); base=state(k,known,receipts)
    if r['domain']=='smtp' and k in known and r.get('recipients'):
        e,missing,error=recipient_plan(r)
        if error: return error
        if missing: return 'Doplnit příjemce: '+str(len(missing))
    return base

def preview(doc,loc):
    known=existing(); receipts=read_receipts()
    return {'sender':doc['sender'],'target':loc,'rows':[{'index':i,'domain':r['domain'],'address':address(r['domain'],r['data']),'source':r['source'],'status':row_status(r,known,receipts),'recipients':[x['recipient'] for x in r.get('recipients',[])]} for i,r in enumerate(doc['rows'])]}

def create(r, created=None):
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
            if created is not None and valid_id(eid): created['entry_id']=eid
            nextflow=result.get('next_flow')
            if dom=='smtp' and isinstance(nextflow,(list,tuple)) and len(nextflow)==2 and nextflow[0]=='config_subentries_flow' and valid_id(nextflow[1]):
                try: mr.flow_request('DELETE',SUBFLOW+'/'+nextflow[1])
                except Exception: pass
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

def valid_id(v):
    return isinstance(v,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}',v)

def add_recipient(e,x):
    fid=None; complete=False
    try:
        eid=e.get('entry_id')
        if not valid_id(eid): return False
        f=mr.flow_request('POST',SUBFLOW,{'handler':[eid,'recipient']})
        fid=f.get('flow_id')
        if not valid_id(fid) or f.get('type')!='form' or f.get('step_id')!='user': return False
        fields={v['name']:v for v in f.get('data_schema',[]) if isinstance(v,dict) and 'name' in v}
        if set(fields)!={'name','recipient'}: return False
        result=mr.flow_request('POST',SUBFLOW+'/'+fid,x,timeout=30)
        complete=result.get('type')=='create_entry' or (result.get('type')=='abort' and result.get('reason')=='already_configured')
        return complete
    except Exception: return False
    finally:
        if valid_id(fid) and not complete:
            try: mr.flow_request('DELETE',SUBFLOW+'/'+fid)
            except Exception: pass

def apply_row(r):
    if r['domain']!='smtp' or not r.get('recipients'): return create(r)
    if not matching(r):
        created={}
        result=create(r,created)
        if not result.startswith('Založeno'): return result
        if not created.get('entry_id'): return result+'; příjemce doplňte novým porovnáním po uložení HA'
        e=created; missing=r['recipients']; error=None
    else:
        e,missing,error=recipient_plan(r)
    if error: return error
    if not missing: return 'Existuje – příjemci již přítomni'
    done=0
    for x in missing:
        if not add_recipient(e,x): return f'Příjemci: {done}/{len(missing)} potvrzeno; další výsledek neověřen – zkontrolujte HA'
        done+=1
    return f'Příjemci potvrzeni: {done}; ověřte entity v HA'

def verify_local(r):
    """Check only the local integration registry, not actual delivery of mail."""
    try:
        matches=matching(r)
        if len(matches)!=1: return 'Místní evidence zatím nepotvrzena'
        e=matches[0]; eid=e.get('entry_id')
        if not valid_id(eid): return 'Identita integrace neověřena'
        result=mr.flow_request('GET','/core/api/config/config_entries/entry',timeout=5)
        if not isinstance(result,list): return 'Stav načtení HA nedostupný'
        found=[x for x in result if isinstance(x,dict) and x.get('entry_id')==eid]
        if len(found)!=1: return 'Stav načtení HA zatím nepotvrzen'
        state=found[0].get('state')
        status={'loaded':'Integrace načtena','setup_error':'Chyba načtení integrace','setup_retry':'HA opakuje načtení','not_loaded':'Integrace zatím nenačtena','migration_error':'Chyba migrace','failed_unload':'Chyba uvolnění integrace'}.get(state,'Stav načtení HA neověřen')
        if r['domain']=='smtp' and r.get('recipients'):
            have={x['recipient'].casefold() for x in recipients(e)}
            count=sum(x['recipient'].casefold() in have for x in r['recipients'])
            status+=f'; příjemci v evidenci: {count}/{len(r["recipients"])}'
        return status
    except Exception:
        return 'Stav načtení HA nedostupný'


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
        r=doc['rows'][i]; status=apply_row(r); return {'status':status,'verification':verify_local(r)}
    finally: LOCK.release()
