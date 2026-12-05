'use strict';
(() => {
 async function post(url,data,page=false){
  const headers={'Content-Type':'application/json'};
  if(page)headers['X-ROSAP-Page']=document.querySelector('meta[name="rosap-page-token"]').content;
  const r=await fetch(url,{method:'POST',headers,body:JSON.stringify(data),credentials:'same-origin'});
  const j=await r.json(); if(!r.ok)throw Error(j.error||'Operace se nezdařila.'); return j;
 }
 document.addEventListener('submit',async e=>{
  const form=e.target;if(!form.matches('[data-rosap-admin], [data-rosap-login]'))return;
  e.preventDefault(); const msg=form.querySelector('[role=status]');const data=Object.fromEntries(new FormData(form));
  try {if(form.matches('[data-rosap-login]')){await post('api/login',data);location.replace('./');}
   else {await post('api/admins',{...data,view:'spravci',action:'save'},true);location.reload();}}
  catch(err){msg.textContent=err.message;}finally{if(form.elements.password)form.elements.password.value='';}
 });
 document.addEventListener('click',async e=>{
  const b=e.target.closest('[data-admin-delete], [data-rosap-logout]');if(!b)return;
  try {if(b.hasAttribute('data-rosap-logout')){await post('api/logout',{});location.replace('./');}
   else if(confirm('Odebrat účet '+b.dataset.adminDelete+'?')){await post('api/admins',{view:'spravci',action:'delete',name:b.dataset.adminDelete},true);location.reload();}}
  catch(err){alert(err.message);}
 });
})();
