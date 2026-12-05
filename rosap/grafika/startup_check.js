'use strict';
(()=>{

function bind(){const root=document.getElementById('startup-check');if(!root||root.dataset.bound)return;root.dataset.bound='1';
const el=k=>root.querySelector('#sc-'+k);let busy=false;
async function api(action,extra={}){const r=await fetch('api/startup-check',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-ROSAP-Page':document.querySelector('meta[name="rosap-page-token"]').content},body:JSON.stringify({view:'prehled',action,...extra})});const d=await r.json();if(!r.ok)throw Error(d.error||'Operace selhala.');return d;}
async function status(initial=false){if(!root.isConnected)return;const d=await api('status');if(!root.isConnected)return;el('version').textContent='Verze '+d.version+' · '+(d.result||'Čeká na kontrolu')+(d.checked?' · '+new Date(d.checked).toLocaleString('cs-CZ'):'');const h=document.createElement('table');for(const r of [...d.history].reverse()){const tr=h.insertRow();for(const v of [r.version,r.previous||'Předchozí verze nezjištěna',new Date(r.first_seen).toLocaleString('cs-CZ'),r.result])tr.insertCell().textContent=v;}el('history').replaceChildren(h);if(d.history_error)el('history').append('Historii nelze načíst nebo uložit.');const t=document.createElement('table');const head=t.insertRow();for(const v of ['Kontrola','Stav','Podrobnosti']){const th=document.createElement('th');th.textContent=v;head.append(th);}for(const row of d.rows){const tr=t.insertRow();for(const k of ['name','state','detail'])tr.insertCell().textContent=row[k];}el('rows').replaceChildren(t);if(d.running){const p=document.createElement('p');p.textContent='Kontrola probíhá…';el('rows').append(p);setTimeout(()=>status().catch(e=>{if(root.isConnected)el('msg').textContent=e.message;}),1500);}}
root.addEventListener('click',async e=>{if(!e.target.closest('[data-sc="refresh"]')||busy)return;busy=true;try{await api('refresh');await status();}catch(e){el('msg').textContent=e.message;}finally{busy=false;}});status(true).catch(e=>{el('msg').textContent=e.message;});}
document.addEventListener("rosap:page-changed", bind);
bind();
})();
