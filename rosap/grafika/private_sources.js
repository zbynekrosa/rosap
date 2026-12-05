'use strict';
(()=>{

function bind(){const root=document.getElementById('private-sources');if(!root||root.dataset.bound)return;root.dataset.bound='1';const el=id=>root.querySelector('#ps-'+id);
const fields=['name','url','authentication','filename','sha256'];let sources=[],busy=false,mode='manual';
const config=()=>Object.fromEntries(fields.map(k=>[k,el(k).value]));
function fill(c){for(const k of fields)el(k).value=c[k]|| (k==='authentication'?'none':'');el('secret').value='';}
async function api(action,extra={}){const r=await fetch('api/private-sources',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-ROSAP-Page':document.querySelector('meta[name="rosap-page-token"]').content},body:JSON.stringify({view:'aplikace',action,...extra})});const d=await r.json();if(!r.ok)throw Error(d.error||'Požadavek odmítnut.');return d;}
async function refresh(){sources=(await api('list')).sources;el('list').replaceChildren(new Option('Nový zdroj',''),...sources.map(c=>new Option(c.name,c.name)));}
function show(m){mode=m;el('manual').hidden=m!=='manual';el('code').hidden=m==='manual';}
el('list').addEventListener('change',()=>{fill(sources.find(c=>c.name===el('list').value)||{});show('manual');});
root.addEventListener('click',async e=>{const b=e.target.closest('[data-ps]');if(!b||busy)return;busy=true;try{const a=b.dataset.ps;if(a==='manual'){show(a);}else if(a==='yaml'||a==='json'){if(mode==='manual'){try{el('text').value=(await api('code',{config:config(),format:a})).text;}catch{el('text').value=a==='json'?JSON.stringify(config(),null,2):fields.map(k=>k+': '+JSON.stringify(config()[k])).join('\n');}}show(a);}else if(a==='parse'){fill((await api('parse',{text:el('text').value})).config);show('manual');el('status').textContent='Konfigurace načtena.';}else if(a==='delete'){if(!confirm('Odstranit uložený zdroj?'))return;await api(a,{name:el('name').value});await refresh();fill({});show('manual');el('status').textContent='Zdroj odstraněn.';}else{if(mode!=='manual')throw Error('Nejprve použijte kód.');const d=await api(a,{config:config(),secret:el('secret').value});el('status').textContent=d.message;if(a==='save'){const name=el('name').value;await refresh();el('list').value=name;el('secret').value='';}}}catch(err){el('status').textContent=err.message;}finally{busy=false;}});
refresh().catch(()=>{el('status').textContent='Nelze načíst uložené zdroje.';});}
document.addEventListener("rosap:page-changed", bind);
bind();
})();
