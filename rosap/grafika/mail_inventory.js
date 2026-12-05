'use strict';
(()=>{
function bind(){
 const root=document.getElementById('mail-inventory');if(!root||root.dataset.bound)return;root.dataset.bound='1';
 const read=root.querySelector('[data-mail="read"]'), download=root.querySelector('[data-mail="download"]'), status=root.querySelector('#mi-status'), rows=root.querySelector('#mi-rows');let snapshot=null;
 read.addEventListener('click',async()=>{
  snapshot=null;download.disabled=true;read.disabled=true;rows.replaceChildren();status.textContent='Načítám místní evidenci…';
  try{
   const r=await fetch('api/mail-inventory',{method:'POST',credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','X-ROSAP-Page':document.querySelector('meta[name="rosap-page-token"]').content},body:JSON.stringify({view:'aplikace',action:'read'})});
   const d=await r.json();if(!r.ok)throw Error(d.error||'Načtení selhalo.');
   snapshot=d.inventory;
   for(const a of snapshot.accounts){const row=rows.insertRow();for(const v of [a.address,a.type.toUpperCase(),a.name,a.server,a.port,a.security,a.verify_ssl?'Ano':'Ne'])row.insertCell().textContent=v;}
   const n=t=>snapshot.accounts.filter(a=>a.type===t).length;
   status.textContent=`${snapshot.location_name} | IMAP: ${n('imap')} | SMTP: ${n('smtp')} | Zakázané konfigurace (mimo export): ${d.disabled} | ${snapshot.captured_at}`;
   download.disabled=false;
  }catch(e){status.textContent=e.message;}finally{read.disabled=false;}
 });
 download.addEventListener('click',()=>{
  if(!snapshot)return;const url=URL.createObjectURL(new Blob([JSON.stringify(snapshot,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='rosap_mail_inventory_'+snapshot.location_id+'_'+snapshot.captured_at.replace(/[^0-9]/g,'')+'.json';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000);
 });
}
document.addEventListener('rosap:page-changed',bind);bind();
})();
