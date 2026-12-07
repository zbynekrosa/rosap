"""Private ROSAP HA operational SQLite store. No network, no mail data."""
from pathlib import Path
from contextlib import contextmanager, closing
from threading import RLock
from datetime import datetime, timezone
from html import escape
import json, os, sqlite3, tempfile

STORAGE=Path('/data/evidence')
LOCK=RLock()
NAME='rosap_ha.sqlite3'
LEGACY='rosap_unified.sqlite3'
# Each record retains its original fields; typed index columns for lookup.
SOURCES={
 'transfer_history':('file-transfer-history.json',10000),
 'api_history':('remote-api-history.json',200),
 'startup_history':('startup_history.json',30),
 'peer_inventory':('peer_inventory.json',32),
 'resource_history':(None,1000),
}

def stamp(): return datetime.now(timezone.utc).isoformat()

def checked_file(p):
    if p.is_symlink() or (p.exists() and not p.is_file()): raise ValueError('Neplatná cesta databáze nebo migračního souboru.')

def integrity(db):
    if db.execute('PRAGMA quick_check').fetchall()!=[('ok',)]: raise ValueError('Kontrola integrity SQLite selhala.')
    if db.execute('PRAGMA foreign_key_check').fetchone() is not None: raise ValueError('Neplatné vazby SQLite.')

def database_path(storage=STORAGE):
    storage=Path(storage)
    with LOCK:
        if storage.is_symlink(): raise ValueError('Neplatné úložiště.')
        storage.mkdir(parents=True,exist_ok=True,mode=0o700)
        target=storage/NAME; old=storage/LEGACY
        checked_file(target); checked_file(old)
        if not target.exists() and old.exists():
            fd,tmp=tempfile.mkstemp(prefix='.rosap-ha-',dir=storage); os.close(fd)
            try:
                with closing(sqlite3.connect(old.resolve().as_uri()+'?mode=ro',uri=True,timeout=10)) as src, closing(sqlite3.connect(tmp,timeout=10)) as dst:
                    integrity(src); src.backup(dst); integrity(dst)
                os.chmod(tmp,0o600)
                os.replace(tmp,target)
            finally:
                if os.path.exists(tmp): os.unlink(tmp)
        return target

def validate(table, rows):
    if not isinstance(rows,list) or not all(isinstance(r,dict) for r in rows): raise ValueError('Neplatný formát migrované evidence: '+table)
    if table=='peer_inventory':
        prefixes=[r.get('prefix') for r in rows]
        if not all(isinstance(p,str) and p for p in prefixes) or len(set(prefixes))!=len(prefixes): raise ValueError('Neplatné identifikátory serverů.')
    return rows

def encode(row): return json.dumps(row,ensure_ascii=False,allow_nan=False,separators=(',',':'))

def fields(row):
    package=row.get('package') or {}
    if not isinstance(package,dict): package={}
    return (row.get('time') or row.get('checked') or row.get('first_seen'),row.get('connection_id') or row.get('id'),row.get('prefix'),row.get('action'),row.get('path'),row.get('sha256'),package.get('project') or row.get('project'),package.get('version') or row.get('version'),encode(row))

class Store:
    def __init__(self,storage=STORAGE): self.storage=Path(storage); self.ready=False
    @contextmanager
    def connect(self):
        path=database_path(self.storage)
        with closing(sqlite3.connect(path,timeout=10)) as db:
            os.chmod(path,0o600); db.execute('PRAGMA foreign_keys=ON')
            with db: yield db
    def prepare(self):
        with LOCK:
            if self.ready: return
            # Existing registry creates/validates core schema first, including fresh installs.
            from evidence import UnifiedRegistry
            UnifiedRegistry(self.storage).prepare()
            with self.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                db.execute('CREATE TABLE IF NOT EXISTS operational_migrations (name TEXT PRIMARY KEY, migrated_at TEXT NOT NULL, records INTEGER NOT NULL)')
                for table,(filename,limit) in SOURCES.items():
                    db.execute(f'CREATE TABLE IF NOT EXISTS {table} (seq INTEGER PRIMARY KEY, event_time TEXT, connection_id TEXT, prefix TEXT, action TEXT, path TEXT, sha256 TEXT, project TEXT, version TEXT, payload TEXT NOT NULL)')
                    if table=='transfer_history': db.execute('CREATE INDEX IF NOT EXISTS transfer_lookup ON transfer_history(connection_id,path,sha256)')
                    if table=='peer_inventory': db.execute('CREATE UNIQUE INDEX IF NOT EXISTS peer_prefix ON peer_inventory(prefix)')
                    if db.execute('SELECT 1 FROM operational_migrations WHERE name=?',(table,)).fetchone(): continue
                    p=self.storage.parent/filename if filename else None
                    rows=[]
                    if p is not None:
                        checked_file(p)
                        if p.exists():
                            if p.stat().st_size>64*1024*1024: raise ValueError('Migrační soubor je příliš velký: '+filename)
                            raw=json.loads(p.read_text(encoding='utf-8'))
                            rows=validate(table,raw.get('servery') if table=='peer_inventory' and isinstance(raw,dict) else raw)
                    if len(rows)>limit: raise ValueError('Překročen limit migrace: '+table)
                    if db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]: raise ValueError('Existující evidence bez migrační značky: '+table)
                    self.insert(db,table,rows)
                    if db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]!=len(rows): raise ValueError('Nesouhlasí počet migrovaných záznamů.')
                    db.execute('INSERT INTO operational_migrations VALUES (?,?,?)',(table,stamp(),len(rows)))
                # Preserve UUID and foreign key assignments. Conflicting aliases require explicit review.
                if not db.execute("SELECT 1 FROM operational_migrations WHERE name='product_names'").fetchone():
                    aliases={'rosap':('rosap_ha','ROSAP HA'),'guest_dashboard_rosap':('rosap_guest','ROSAP Guest'),'limited_access_dashboard':('rosap_guest','ROSAP Guest'),'rosap_aukce_b2b':('rosap_aukce','ROSAP Aukce')}
                    canonical={'rosap_ha':'ROSAP HA','rosap_guest':'ROSAP Guest','rosap_web':'ROSAP Web','rosap_crm':'ROSAP CRM','rosap_re2shop':'ROSAP Re2Shop','rosap_aukce':'ROSAP Aukce'}
                    for old,(new,name) in aliases.items():
                        # "rosap" can be the ecosystem rather than the HA app. Rename only confirmed HA app.
                        row=db.execute('SELECT id,name,item_type FROM items WHERE technical_key=?',(old,)).fetchone()
                        if not row or (old=='rosap' and (row[2]!='ha_app' or row[1].casefold() not in ('rosap','rosap ha'))): continue
                        if db.execute('SELECT 1 FROM items WHERE technical_key=?',(new,)).fetchone(): continue
                        db.execute('UPDATE items SET technical_key=?,name=?,updated_at=? WHERE id=?',(new,name,stamp(),row[0]))
                    for key,name in canonical.items(): db.execute('UPDATE items SET name=?,updated_at=? WHERE technical_key=? AND name<>?',(name,stamp(),key,name))
                    db.execute('INSERT INTO operational_migrations VALUES (?,?,?)',('product_names',stamp(),0))
                integrity(db)
            self.ready=True
    @staticmethod
    def insert(db,table,rows):
        db.executemany(f'INSERT INTO {table}(event_time,connection_id,prefix,action,path,sha256,project,version,payload) VALUES (?,?,?,?,?,?,?,?,?)',(fields(r) for r in rows))
    def read(self,table):
        if table not in SOURCES: raise ValueError('Neznámá evidence.')
        self.prepare()
        with self.connect() as db: return [json.loads(r[0]) for r in db.execute(f'SELECT payload FROM {table} ORDER BY seq')]
    def transfer_receipts(self,connection_id):
        self.prepare()
        with self.connect() as db:
            return [json.loads(r[0]) for r in db.execute('SELECT payload FROM transfer_history WHERE connection_id=? AND path IS NOT NULL ORDER BY seq',(connection_id,))]
    def replace(self,table,rows):
        if table not in SOURCES: raise ValueError('Neznámá evidence.')
        self.prepare(); validate(table,rows)
        if len(rows)>SOURCES[table][1]: raise ValueError('Překročen limit evidence.')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE'); db.execute(f'DELETE FROM {table}'); self.insert(db,table,rows)
    def append(self,table,row,trim=False):
        if table not in SOURCES or table=='peer_inventory': raise ValueError('Neznámá evidence.')
        self.prepare(); validate(table,[row]); limit=SOURCES[table][1]
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            count=db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
            if count>=limit and not trim: raise ValueError('Historie dosáhla limitu.')
            self.insert(db,table,[row])
            if count>=limit: db.execute(f'DELETE FROM {table} WHERE seq IN (SELECT seq FROM {table} ORDER BY seq LIMIT ?)',(count+1-limit,))
    def diagnostics(self):
        self.prepare()
        with self.connect() as db:
            integrity(db)
            tables=['items','servers','assignments',*SOURCES,'operational_migrations']
            rows=[(t,db.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]) for t in tables]
            try:
                sizes=dict(db.execute('SELECT name,SUM(pgsize) FROM dbstat GROUP BY name'))
            except sqlite3.Error: sizes={}
            migration=list(db.execute('SELECT name,migrated_at,records FROM operational_migrations ORDER BY name'))
            aliases=('guest_dashboard_rosap','limited_access_dashboard','rosap_aukce_b2b')
            unresolved=db.execute('SELECT COUNT(*) FROM items WHERE technical_key IN (?,?,?) OR (technical_key=? AND item_type=? AND lower(name) IN (?,?))',(*aliases,'rosap','ha_app','rosap','rosap ha')).fetchone()[0]
            return {'bytes':(self.storage/NAME).stat().st_size,'tables':[(t,n,sizes.get(t)) for t,n in rows],'migration':migration,'legacy':(self.storage/LEGACY).exists(),'unresolved':unresolved}

    def backup(self):
        self.prepare()
        directory=self.storage/'backups'
        if directory.is_symlink(): raise ValueError('Neplatný adresář záloh.')
        directory.mkdir(mode=0o700,exist_ok=True)
        if len(list(directory.glob('rosap_ha_*.sqlite3')))>=30: raise ValueError('Limit 30 ručních záloh; spravujte zálohy místně.')
        fd,tmp=tempfile.mkstemp(prefix='.backup-',dir=directory); os.close(fd)
        final=directory/('rosap_ha_'+datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')+'.sqlite3')
        try:
            with closing(sqlite3.connect(database_path(self.storage).resolve().as_uri()+'?mode=ro',uri=True)) as src, closing(sqlite3.connect(tmp)) as dst:
                src.backup(dst); integrity(dst)
            os.chmod(tmp,0o600); os.replace(tmp,final)
            return final.name
        finally:
            if os.path.exists(tmp): os.unlink(tmp)

STORE=Store()

def render():
    try:
        d=STORE.diagnostics()
        rows=''.join('<tr><td>'+escape(t)+'</td><td>'+str(n)+'</td><td>'+('—' if b is None else str(b)+' B')+'</td></tr>' for t,n,b in d['tables'])
        migrations=''.join('<tr><td>'+escape(name)+'</td><td>'+str(n)+'</td><td>'+escape(when)+'</td></tr>' for name,when,n in d['migration'])
        warning='<p>Starší konfliktní názvy: '+str(d['unresolved'])+'. Vyžadují ruční kontrolu; UUID nebyla sloučena.</p>' if d['unresolved'] else ''
        return '<details class="rosap-local-banner"><summary>Databáze ROSAP HA (SQLite)</summary><p>rosap_ha.sqlite3 · '+str(d['bytes'])+' B · rychlá kontrola integrity a vazeb OK</p><p>Původní evidence je pouze migrační záloha. Pošta a systémová databáze HA nejsou součástí migrace.</p>'+warning+'<div class="mi-table-wrap"><table><thead><tr><th>Tabulka</th><th>Záznamy</th><th>Velikost tabulky</th></tr></thead><tbody>'+rows+'</tbody></table></div><p>— = velikost není dostupná v této sestavě SQLite; indexy nejsou započtené.</p><details><summary>Historie migrace</summary><table><thead><tr><th>Evidence</th><th>Importované záznamy</th><th>UTC</th></tr></thead><tbody>'+migrations+'</tbody></table></details><p><button type="button" data-ov="db-backup">Vytvořit místní zálohu SQLite</button></p><p data-ov-db-msg role="status">Soukromá záloha v /data/evidence/backups; nejde o distribuční archiv.</p></details>'
    except (OSError,ValueError,sqlite3.Error):
        return '<details class="rosap-local-banner"><summary>Databáze ROSAP HA (SQLite)</summary><p>Databáze nedostupná nebo migrace selhala. Původní soubory nebyly odstraněny.</p></details>'
