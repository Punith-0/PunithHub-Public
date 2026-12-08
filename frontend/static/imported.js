// Imported code has an opaque sandbox origin. Only these user-scoped messages cross the boundary.
(async()=>{
const frame=document.getElementById('import-frame'),status=document.getElementById('import-status'),slug=document.body.dataset.project;
const session=await fetch('/api/session').then(r=>r.json());
const base='/api/projects/'+encodeURIComponent(slug);
let inflight=0;
window.addEventListener('message',async event=>{
 if(event.source!==frame.contentWindow||event.origin!=='null'||!event.data||typeof event.data!=='object')return;
 const {id,type,value}=event.data;if(typeof id!=='string'||id.length>100||!['hub:me','hub:load','hub:save'].includes(type)||inflight>=4)return;
 inflight++;
 try{let result;if(type==='hub:me')result={name:session.user.name,id:session.user.id};else{const r=await fetch(base+'/document',{method:type==='hub:save'?'PUT':'GET',headers:{'Content-Type':'application/json','X-CSRF-Token':session.csrf},...(type==='hub:save'?{body:JSON.stringify(value)}:{})});result=await r.json();if(!r.ok)throw Error(result.error||'Storage request failed');}frame.contentWindow.postMessage({id,result},'*');}catch(e){frame.contentWindow.postMessage({id,error:e.message},'*');}finally{inflight--;}
});
try{const r=await fetch(base+'/frontend');const d=await r.json();if(!r.ok)throw Error(d.error||'Project unavailable');
const policy="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'";
frame.srcdoc='<meta http-equiv="Content-Security-Policy" content="'+policy+'">'+d.html;status.textContent='Protected by PunithHub · private member storage';}catch(e){status.textContent=e.message;}
})();
