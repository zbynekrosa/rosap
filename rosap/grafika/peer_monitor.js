'use strict';
(() => {
const el=id=>document.getElementById(id);
async function api(action,text){const r=await fetch('api/peers',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-ROSAP-Page':document.querySelector('meta[name="rosap-page-token"]').content},body:JSON.stringify({view:'lokality_a_servery',action,text})});if(!r.ok)throw Error('Požadavek odmítnut. Zkontrolujte konfiguraci.');return r.json();}
async function read(){el('peer-text').value=(await api('read')).yaml;}
function show(mode){for(const x of ['discover','manual','yaml'])el('peer-'+x).hidden=x!==mode;}
document.addEventListener('click',async e=>{const b=e.target.closest('[data-peer]');if(!b)return;const a=b.dataset.peer;try{if(['discover','manual','yaml'].includes(a)){show(a);if(a==='yaml'&&!el('peer-text').value)await read();}else if(a==='measure'){await api('measure');el('peer-status').textContent='Měření vyžádáno.';await refresh();}else if(a==='read'){await read();}else if(a==='append'){if(!el('peer-text').value)await read();let p=el('peer-text').value.trim();if(p==='servery: []')p='servery:';el('peer-text').value=p+'\n- nazev: '+JSON.stringify(el('peer-name').value)+'\n  prefix: '+JSON.stringify(el('peer-prefix').value)+'\n  adresa: '+JSON.stringify(el('peer-ip').value)+'\n  sit: '+JSON.stringify(el('peer-net').value)+'\n  ha_port: 8123\n';show('yaml');}else if(a==='save'){await api('save',el('peer-text').value);location.reload();}}catch(err){const msg=(a==='measure'?el('peer-status'):el('peer-msg'));if(msg)msg.textContent=err.message;}});
let busy=false;
async function refresh(){
 if(!el('peer-live')||busy)return;
 busy=true;
 try { const data=await api('status'); if(!el('peer-live'))return;
 if(el('peer-stamp'))el('peer-stamp').textContent=data.stamp?'Poslední měření: '+new Date(data.stamp).toLocaleString('cs-CZ'):'Čeká na první měření';
 for(const row of document.querySelectorAll('[data-peer-latency]')){const r=data.rows[row.dataset.peerLatency];row.textContent=r&&r[1]!==null?r[1]+' ms':'—';}
 for(const row of document.querySelectorAll('[data-peer-result]')){const r=data.rows[row.dataset.peerResult];row.textContent=r?(r[1]===null?r[0]:'HTTP '+r[0]):'Čeká na měření';row.style.color=r?(r[1]===null?'#ef4444':r[0]==='200'?'#22c55e':'') : '';}
 if(el('peer-status'))el('peer-status').textContent='';
 } catch(err){if(el('peer-status'))el('peer-status').textContent='Nelze načíst měření: '+err.message;}
 finally{busy=false;}
}
refresh();setInterval(refresh,3000);
})();
