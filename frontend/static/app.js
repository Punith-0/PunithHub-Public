/* Appearance changes colours only; project workspaces retain their own layouts. */
(() => {
  const css=document.createElement('link');css.rel='stylesheet';css.href='/static/workspace-themes.css';document.head.append(css);
  const label=document.createElement('label');label.className='theme-picker';label.innerHTML='Theme <select aria-label="Colour theme"><option value="noir">Noir</option><option value="arcade">Arcade</option><option value="classic">Classic light</option><option value="indigo">Indigo</option><option value="midnight">Midnight blue</option><option value="ember">Ember</option><option value="paper">Warm paper</option></select>';
  document.querySelector('.topbar').append(label);
  const select=label.querySelector('select');
  let saved='arcade';try{saved=localStorage.getItem('hub.theme')||saved;}catch{}
  function apply(value){const theme=['noir','arcade','classic','indigo','midnight','ember','paper'].includes(value)?value:'arcade';document.documentElement.dataset.hubTheme=theme;document.documentElement.style.colorScheme=['classic','paper'].includes(theme)?'light':'dark';select.value=theme;const game=document.querySelector('link[href="/static/game-theme.css"]');if(game)game.disabled=['classic','paper'].includes(theme);try{localStorage.setItem('hub.theme',theme);}catch{}}
  try{if(['home','hub'].includes(document.body.dataset.page)&&!localStorage.getItem('hub.arcade-default-v2')){saved='arcade';localStorage.setItem('hub.arcade-default-v2','1');}}catch{}apply(saved);select.addEventListener('change',()=>apply(select.value));
})();
/* Shared UI: all identity and permission decisions are made by the server. */
const $ = (s, root=document) => root.querySelector(s);
const esc = value => String(value ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let session, catalog, auth = {}, captchaWidget, captchaReady, refreshFlight;
function toast(message){const node=$('#toast');node.textContent=message;node.hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>node.hidden=true,5000);}
async function api(path, options={}){
  const headers={...(options.headers||{})};
  if(options.body && !(options.body instanceof FormData)){headers['Content-Type']='application/json';options.body=JSON.stringify(options.body);}
  if(options.method && options.method!=='GET')headers['X-CSRF-Token']=session?.csrf||'';
  const response=await fetch(path,{...options,headers,credentials:'same-origin'});
  let data;try{data=await response.json();}catch{throw new Error('The server could not complete this request. Please try again.');}
  if(!response.ok)throw new Error(data.error||'Request failed.');
  return data;
}
window.Hub={api,escape:esc,toast,session:null};
function art(slug){
  const identity=window.ProjectIdentity;
  return `<div class="card-art game-art logo-${esc(slug)}" aria-hidden="true"><span class="art-coordinate">PROJECT / ${esc(identity.labels[slug]||'NEXT')}</span><div class="art-orbit"></div>${identity.logo(slug)}<span class="art-caption">${esc(identity.subtitles[slug]||'A NEW CHAPTER')}</span><span class="art-cross">+</span></div>`;
}
function collaboratorBadges(project){return window.Collaborators.badges(project);}
function renderCards(){
  // Keep the future-project placeholder after every real project.
  catalog.projects = [...catalog.projects].sort((a,b)=>Number(a.slug==='next')-Number(b.slug==='next'));
  $('#project-grid').innerHTML=catalog.projects.map((p,i)=>`<article class="project-card">${art(p.slug)}<div class="card-body"><div class="card-meta"><span>${esc(p.category)}</span><span class="badge ${p.state==='coming_soon'?'pending':''}">${p.state==='coming_soon'?'Coming soon':'Explore'}</span></div><h3>${esc(p.title)}</h3><p class="project-card-owner">By Punith Dewangan</p><p>${esc(p.description)}</p><div class="collaborator-list">${collaboratorBadges(p)}</div><div class="card-bottom"><span class="card-number">0${i+1} / COLLECTION</span>${p.state==='active'?`<button class="card-open" data-open="${esc(p.slug)}">Open project <span>↗</span></button>`:'<span class="muted">In the making</span>'}</div></div></article>`).join('');
  document.querySelectorAll('[data-open]').forEach(b=>b.addEventListener('click',()=>openProject(b.dataset.open)));
}
function renderSession(){
  const user=session.user;
  $('#preview-banner').hidden=!session.demo;
  const manages=user && (user.is_admin || user.assignments.length);
  $('#admin-link').hidden=!manages;
  $('#admin-link').textContent=user?.is_admin?'Hub Admin':'Project Admin';
  $('#account-button').textContent=user?'Sign out ↗':'Sign in ↗';
  if($('#welcome') && user){$('#welcome').hidden=false;$('#welcome').innerHTML=`<div class="avatar">${esc((user.name||user.email)[0].toUpperCase())}</div><div><h2>Welcome${user.name?', '+esc(user.name):' back'}.</h2><p>Your projects, ready to explore.</p></div><span class="badge">${user.is_owner?'Owner':user.is_admin?'Administrator':user.assignments.length?'Project Admin':'Member'}</span>`;}
}
async function completeFirstProfile(){
  if(!session.user?.needs_profile)return;
  const dialog=document.createElement('dialog');dialog.className='first-profile';
  dialog.setAttribute('aria-labelledby','first-profile-title');
  dialog.innerHTML='<p class="eyebrow">MAKE YOURSELF AT HOME</p><h2 id="first-profile-title">What should we call you?</h2><p>Add your name to finish setting up your account.</p><form><label class="field">Name<input name="name" autocomplete="name" maxlength="100" required></label><label class="field">Phone <small>(optional)</small><input name="phone" type="tel" autocomplete="tel" maxlength="30"></label><p class="error" role="alert"></p><button class="button wide" type="submit">Save & continue →</button></form><p class="muted">Your phone number stays private. It is not displayed on project cards.</p>';
  document.body.append(dialog);dialog.querySelector('[name=name]').value=session.user.name||'';
  dialog.querySelector('[name=phone]').value=session.user.phone||'';
  dialog.addEventListener('cancel',event=>event.preventDefault());dialog.showModal();
  await new Promise(resolve=>{dialog.querySelector('form').onsubmit=async event=>{
    event.preventDefault();const button=dialog.querySelector('button');button.disabled=true;
    try{const data=await api('/api/me/profile',{method:'PATCH',body:{name:dialog.querySelector('[name=name]').value,phone:dialog.querySelector('[name=phone]').value}});Object.assign(session.user,{name:data.name,phone:data.phone,needs_profile:false});window.Hub.session=session;renderSession();dialog.close();dialog.remove();resolve()}
    catch(error){dialog.querySelector('.error').textContent=error.message}
    finally{button.disabled=false}
  }});
}
async function recaptcha(){
  if(session.demo)return;
  if(!session.recaptcha.site_key)throw new Error('Project verification is not configured yet. Please contact the owner.');
  if(!captchaReady){captchaReady=new Promise((resolve,reject)=>{window.onHubCaptchaReady=resolve;const s=document.createElement('script');s.src=`https://www.google.com/recaptcha/${session.recaptcha.mode==='enterprise'?'enterprise.js':'api.js'}?onload=onHubCaptchaReady&render=explicit`;s.async=true;s.defer=true;s.onerror=()=>reject(new Error('Could not load reCAPTCHA. Please retry.'));document.head.append(s);});}
  await captchaReady;
  const client=session.recaptcha.mode==='enterprise'?window.grecaptcha.enterprise:window.grecaptcha;
  if(captchaWidget===undefined)captchaWidget=client.render('captcha-widget',{sitekey:session.recaptcha.site_key});else client.reset(captchaWidget);
}
function resetAuthFields(){
  $('#auth-error').textContent='';$('#auth-code').value='';$('#code-field').hidden=true;$('#auth-code').required=false;$('#preview-code').hidden=true;$('#resend').hidden=true;$('#preview-check').checked=false;$('#auth-submit').disabled=false;
}
async function openAuth(slug=null){
  auth={slug,stage:'request'};resetAuthFields();window.OrbitOTP.setState($('#auth-code'),'entry');
  const project=slug?catalog?.projects.find(p=>p.slug===slug):null;
  $('#auth-title').textContent=slug?`Open ${project?.title||slug}.`:'Welcome in.';
  $('#auth-kicker').textContent=slug?'ONE MORE CHECK':'YOUR PROJECT SPACE';
  $('#auth-description').textContent=slug?'Complete the robot check to open this project.':'Enter your email to receive a one-time sign-in code.';
  $('#email-field').hidden=!!slug;$('#auth-email').required=!slug;$('#captcha-field').hidden=false;$('#preview-check-wrap').hidden=!session.demo;$('#auth-submit').textContent=slug?'Verify & open →':'Send code →';
  const providers=slug?[]:(session.login_providers||[]);
  $('#social-signin').hidden=!providers.length;$('#email-backup').hidden=!providers.length;
  $('#social-signin').innerHTML=providers.map(p=>`<button type="button" class="button wide secondary" data-social="${esc(p)}">Continue with ${p==='google'?'Google':'GitHub'} <span>↗</span></button>`).join('');
  $('#auth-form').hidden=!!providers.length;
  if(providers.length)$('#auth-description').textContent='Sign in to explore Punith’s portfolio and projects.';
  $('#auth-dialog').showModal();
  if(providers.length)return;
  try{await recaptcha();}catch(e){$('#auth-error').textContent=e.message;}
}
async function openProject(slug){if(!session.user){sessionStorage.setItem('hub-open-after-login',slug);await openAuth();}else await openAuth(slug);}
$('#auth-form').addEventListener('submit',async event=>{
  event.preventDefault();const button=$('#auth-submit');if(button.disabled)return;button.disabled=true;$('#auth-error').textContent='';
  try{
    if(refreshFlight)await refreshFlight;
    const base=auth.slug?`/api/projects/${auth.slug}`:'/api/auth';
    if(auth.stage==='request'){
      let token;
      {if(session.demo)token=$('#preview-check').checked?'local-preview':'';else{const c=session.recaptcha.mode==='enterprise'?grecaptcha.enterprise:grecaptcha;token=c.getResponse(captchaWidget);}}
      if(!token)throw new Error(session.demo?'Tick the local preview checkbox to continue.':'Complete the robot check to continue.');
      const result=await api(`${base}/request`,{method:'POST',body:auth.slug?{captcha_token:token}:{email:$('#auth-email').value,captcha_token:token}});
      if(auth.slug){location.assign(result.redirect);return;}
      auth.challenge=result.challenge_id;auth.stage='verify';$('#email-field').hidden=true;$('#auth-email').required=false;$('#captcha-field').hidden=true;$('#code-field').hidden=false;$('#auth-code').required=true;$('#auth-submit').textContent=auth.slug?'Verify & open →':'Verify & sign in →';$('#resend').hidden=false;
      $('#auth-description').textContent=session.demo?'Use the test code below. No email was sent.':'Check your inbox. Your code expires in 5 minutes.';
      if(result.preview_code){$('#preview-code').hidden=false;$('#preview-code').textContent=`Local preview code: ${result.preview_code}`;}
      $('#auth-code').focus();
    }else{
      window.OrbitOTP.setState($('#auth-code'),'checking');
      const [result]=await Promise.all([api(`${base}/verify`,{method:'POST',body:{challenge_id:auth.challenge,code:$('#auth-code').value}}),new Promise(r=>setTimeout(r,900))]);
      window.OrbitOTP.setState($('#auth-code'),'success');await new Promise(r=>setTimeout(r,1100));
      location.assign(result.redirect);
    }
  }catch(e){if(auth.stage==='verify')window.OrbitOTP.setState($('#auth-code'),'error');$('#auth-error').textContent=e.message;if(auth.stage==='request'&&!session.demo)try{await recaptcha();}catch{}}
  finally{button.disabled=false;}
});
window.OrbitOTP.attach($('#auth-code'));
$('#auth-code').addEventListener('input',()=>{if(auth.stage==='verify'&&/^\d{6}$/.test($('#auth-code').value)&&!$('#auth-submit').disabled)$('#auth-form').requestSubmit();});
$('#resend').addEventListener('click',()=>openAuth(auth.slug).catch(e=>toast(e.message)));
$('.dialog-close').addEventListener('click',()=>$('#auth-dialog').close());
$('#auth-dialog').addEventListener('cancel',event=>{if(document.body.dataset.page==='signin')event.preventDefault();});
$('#email-backup').addEventListener('click',async()=>{ $('#auth-form').hidden=false;$('#email-backup').hidden=true;try{await recaptcha()}catch(e){$('#auth-error').textContent=e.message} });
$('#social-signin').addEventListener('click',async event=>{
  const button=event.target.closest('[data-social]');if(!button||button.disabled)return;
  $('#social-signin').querySelectorAll('button').forEach(b=>b.disabled=true);
  try{if(refreshFlight)await refreshFlight;const result=await api('/api/auth/social/'+button.dataset.social+'/start',{method:'POST',body:{}});location.assign(result.url)}
  catch(e){toast(e.message);$('#social-signin').querySelectorAll('button').forEach(b=>b.disabled=false)}
});
$('#account-button').addEventListener('click',async()=>{try{if(session.user){await api('/api/auth/logout',{method:'POST',body:{}});location.assign('/');}else await openAuth();}catch(e){toast(e.message);}});

function projectEditor(p){return `<form class="panel project-editor" data-slug="${esc(p.slug)}"><div class="card-meta"><span>${esc(p.slug)}</span><span class="badge">${esc(p.state.replace('_',' '))}</span></div><h3>${esc(p.title)}</h3><label class="field">Project title<input name="title" value="${esc(p.title)}" required maxlength="80"></label><label class="field">Description<textarea name="description" maxlength="3000" required>${esc(p.description)}</textarea></label><div class="grid"><label class="field">Actual completion date<input type="date" name="completion_date" value="${esc(p.completion_date)}"><small>Leave blank until confirmed.</small></label><label class="field">Contributors<input name="contributors" value="${esc(p.contributors.join(', '))}"><small>Comma-separated: Name | https://github.com/username. URL optional; this does not grant access.</small></label></div>${session.user.is_admin?`<div class="grid"><label class="field">Category<input name="category" value="${esc(p.category)}" required maxlength="80"></label><label class="field">Visibility<select name="state">${['active','coming_soon','hidden'].filter(s=>(['terralens','callscope','signallab','skillswap'].includes(p.slug)||p.category==='GitHub project')||s!=='active').map(s=>`<option value="${s}" ${s===p.state?'selected':''}>${s.replace('_',' ')}</option>`).join('')}</select></label></div><label class="field">Public GitHub source<input type="url" name="source_url" value="${esc(p.source_url)}" placeholder="https://github.com/owner/repository"></label><label class="check"><input type="checkbox" name="source_public" ${p.source_public?'checked':''}>I have verified this repository is public</label>`:''}<button class="button" type="submit">Save project →</button><span class="form-status muted" role="status"></span></form>`;}
async function renderManagement(){
  const root=$('#management-content');root.innerHTML='<p class="muted">Loading management tools…</p>';
  const data=await api('/api/manage');
  const full=session.user.is_admin;
  const scope=document.body.dataset.project||new URLSearchParams(location.search).get('project');
  if(scope)data.projects=data.projects.filter(p=>p.slug===scope);
  $('#manage-title').textContent=scope?(data.projects[0]?.title||'Project')+' administration.':full?'Master administration.':'Your assigned projects.';
  root.innerHTML=`<div class="management-tabs"><button class="active" data-tab="projects">Projects</button>${full?'<button data-tab="people">Access control</button><button data-tab="profile">Public profile</button><button data-tab="audit">Activity</button>':''}</div><div data-panel="projects"><div class="notice">Project dates and contributor names are published only when you supply them. New executable modules need a code integration; the Coming soon card can be edited here.</div><div class="grid">${data.projects.map(projectEditor).join('')}</div></div>${full?`<div data-panel="people" hidden><div class="notice">Administrators have full control of all projects and access settings. Contributors manage only their assigned projects. The owner account is protected from removal.</div><form id="add-person" class="panel"><h3>Add a person</h3><div class="grid"><label class="field">Email<input name="email" type="email" required placeholder="person@example.com"></label><label class="field">Display name <small>Optional</small><input name="name" maxlength="100"></label></div><button class="button" type="submit">Add person →</button><p class="muted"><small>No invitation email is sent. They can sign in with their email after being added.</small></p></form><div class="panel">${data.people.map(p=>`<div class="person-row"><div class="person-summary"><div><strong>${esc(p.name||p.email)}</strong><p class="muted">${esc(p.email)}</p></div><span class="badge">${p.is_owner?'Owner':p.disabled?'Disabled':p.is_admin?'Administrator':p.assignments.length?'Project Admin':'Member'}</span></div><form class="person-form" data-uid="${p.id}"><label class="field">Display name<input name="name" value="${esc(p.name)}" maxlength="100"></label><label class="check"><input type="checkbox" name="is_admin" ${p.is_admin?'checked':''} ${p.is_owner?'disabled':''}>Hub Admin · manage all apps and hub settings</label><label class="check"><input type="checkbox" name="disabled" ${p.disabled?'checked':''} ${p.is_owner?'disabled':''}>Disable account</label><p class="muted"><small>Project Admin · manage only the selected apps</small></p><div class="assignment-checks">${data.projects.map(project=>`<label class="check"><input name="assignment" value="${esc(project.slug)}" type="checkbox" ${p.assignments.includes(project.slug)?'checked':''}>${esc(project.title)}</label>`).join('')}</div><button class="button small secondary" type="submit">Save permissions</button><span class="form-status muted" role="status"></span></form></div>`).join('')}</div></div><div data-panel="profile" hidden><form id="edit-profile" class="panel"><h3>Your public profile</h3><label class="field">Name<input name="name" value="${esc(catalog.profile.name)}" required maxlength="100"></label><label class="field">Bio<textarea name="bio" maxlength="1500">${esc(catalog.profile.bio)}</textarea></label><label class="field">GitHub profile<input type="url" name="github" value="${esc(catalog.profile.github)}"></label><button class="button" type="submit">Save profile →</button></form></div><div data-panel="audit" hidden><div class="panel audit-list"><h3>Recent activity</h3>${data.audit.length?data.audit.map(a=>`<div class="audit-row"><strong>${esc(a.action)}</strong> · ${esc(a.email)} · ${esc(new Date(a.at*1000).toLocaleString())}<code>${esc(a.details)}</code></div>`).join(''):'<p class="muted">Changes to projects and permissions will appear here.</p>'}</div></div>`:''}`;
  if(full){
    root.querySelector('[data-panel="projects"]').insertAdjacentHTML('afterbegin','<details class="panel"><summary>Add an upcoming project</summary><form id="add-project"><div class="grid"><label class="field">Title<input name="title" required maxlength="80"></label><label class="field">URL name<input name="slug" required pattern="[a-z][a-z0-9-]{1,39}" placeholder="my-new-project"><small>Lowercase letters, numbers, and hyphens.</small></label></div><label class="field">Description<textarea name="description" required maxlength="3000"></textarea></label><p class="muted"><small>New cards begin as Coming soon. Integrate the project module before enabling live functionality.</small></p><button class="button" type="submit">Add project →</button></form></details>');
    root.querySelector('#add-project').addEventListener('submit',async e=>{e.preventDefault();try{await api('/api/manage/projects',{method:'POST',body:Object.fromEntries(new FormData(e.target))});toast('Upcoming project added.');await renderManagement();}catch(err){toast(err.message);}});
    root.querySelectorAll('.person-form').forEach(form=>{const b=document.createElement('button');b.type='button';b.className='text-button';b.textContent='Sign out all sessions';b.style.marginLeft='18px';b.addEventListener('click',async()=>{try{await api('/api/manage/people/'+form.dataset.uid+'/revoke',{method:'POST',body:{}});if(Number(form.dataset.uid)===session.user.id)location.assign('/');else toast('All sessions revoked.');}catch(e){toast(e.message);}});form.append(b);});
  }
  await window.CollaboratorLibrary.mount(root,api);
  window.Collaborators.editors(root,data.projects,api);
  root.querySelectorAll('[data-tab]').forEach(b=>b.addEventListener('click',()=>{root.querySelectorAll('[data-panel]').forEach(p=>p.hidden=p.dataset.panel!==b.dataset.tab);root.querySelectorAll('[data-tab]').forEach(t=>t.classList.toggle('active',t===b));}));
  root.querySelectorAll('.project-editor').forEach(form=>form.addEventListener('submit',async e=>{e.preventDefault();const f=new FormData(form);const body={title:f.get('title'),description:f.get('description'),completion_date:f.get('completion_date')||null,contributors:window.Collaborators.collect(form)};if(full)Object.assign(body,{category:f.get('category'),state:f.get('state'),source_url:f.get('source_url')||null,source_public:f.get('source_public')==='on'});try{await api('/api/manage/projects/'+form.dataset.slug,{method:'PATCH',body});toast('Project saved.');}catch(err){toast(err.message);}}));
  root.querySelectorAll('.person-form').forEach(form=>form.addEventListener('submit',async e=>{e.preventDefault();const f=new FormData(form),person=data.people.find(p=>p.id===Number(form.dataset.uid));const body={name:f.get('name'),is_admin:person.is_owner||f.get('is_admin')==='on',disabled:!person.is_owner&&f.get('disabled')==='on',assignments:f.getAll('assignment')};try{await api('/api/manage/people/'+form.dataset.uid,{method:'PATCH',body});toast('Permissions saved.');await renderManagement();}catch(err){toast(err.message);}}));
  $('#add-person')?.addEventListener('submit',async e=>{e.preventDefault();try{await api('/api/manage/people',{method:'POST',body:Object.fromEntries(new FormData(e.target))});toast('Person added. Assign their access below.');await renderManagement();root.querySelector('[data-tab="people"]').click();}catch(err){toast(err.message);}});
  $('#edit-profile')?.addEventListener('submit',async e=>{e.preventDefault();try{await api('/api/manage/profile',{method:'PATCH',body:Object.fromEntries(new FormData(e.target))});catalog=await api('/api/catalog');toast('Public profile saved.');}catch(err){toast(err.message);}});
  await window.renderHubControls(root,data.projects,full,scope);
}
async function boot(){
  session=await api('/api/session');window.Hub.session=session;renderSession();
  if(document.body.dataset.page==='signin'){
    if(session.user){location.replace('/');return}
    await openAuth();if(new URLSearchParams(location.search).has('error'))toast('Social sign-in could not finish. Please try again or use an email code.');return;
  }
  if(!session.user){location.replace('/signin');return}
  catalog=await api('/api/catalog');
  await completeFirstProfile();
  const page=document.body.dataset.page;
  if(page==='imported')return;
  document.querySelector(`[data-nav="${page==='project'?'hub':page}"]`)?.classList.add('active');
  if(page==='project'){
    const slug=document.body.dataset.project;const p=await api(`/api/projects/${slug}`);if($('#focus-project-title'))$('#focus-project-title').textContent=p.title;const badges=collaboratorBadges(p);if(badges)document.querySelector('.focus-context').insertAdjacentHTML('afterend',`<div class="collaborator-list">${badges}</div>`);
    $('#project-heading').innerHTML=`${window.ProjectIdentity.logo(p.slug)}<p class="eyebrow">${esc(p.category)}</p><h1>${esc(p.title)}<span class="accent">.</span></h1><p>${esc(p.description)}</p><div class="project-facts"><span>Completed <strong>${p.completion_date?esc(p.completion_date):'Not yet recorded'}</strong></span><span>Contributors <strong>${p.contributors.length?esc(p.contributors.join(', ')):'Not yet recorded'}</strong></span>${p.source_url?`<a class="text-link" href="${esc(p.source_url)}">Public source ↗</a>`:''}</div>`;
    $('#back-hub').addEventListener('click',async()=>{try{await api(`/api/projects/${slug}/close`,{method:'POST',body:{}});location.assign('/hub');}catch(e){toast(e.message);}});
    if(session.user&&(session.user.is_admin||session.user.assignments.includes(slug)))$('#project-heading').insertAdjacentHTML('beforeend',`<p><a class="text-link" href="/projects/${esc(slug)}/admin">App admin portal ↗</a></p>`);
    window.dispatchEvent(new CustomEvent('hub:project-ready',{detail:{slug,project:p}}));
    return;
  }
  $('#profile-brand-name').textContent=catalog.profile.name.toUpperCase()+"'S PROJECT HUB";
  if($('#public-bio'))$('#public-bio').textContent=catalog.profile.bio;
  if($('#public-github')){$('#public-github').href=catalog.profile.github||'#';$('#public-github').hidden=!catalog.profile.github;}
  if(page==='admin'){$('#landing').hidden=true;$('#workspace').hidden=true;$('#management').hidden=false;await renderManagement();}
  else{renderCards();if(page==='hub')$('#landing').hidden=true;}
  const pending=sessionStorage.getItem('hub-open-after-login');
  if(pending&&session.user){sessionStorage.removeItem('hub-open-after-login');await openAuth(pending);}
}
boot().catch(e=>{toast(e.message);if($('#project-grid'))$('#project-grid').innerHTML='<div class="notice" role="alert">Projects could not load. <a class="button" href="/hub">Try again</a></div>';if($('#project-content'))$('#project-content').innerHTML='<div class="notice">This workspace is unavailable. Return to the hub and verify your access again.</div>';});



// Refresh visible admin entry points after permission changes in another session.
let lastAccessRefresh=0;
async function refreshAccess(){
  if(document.hidden||!session?.user||Date.now()-lastAccessRefresh<60000||$('#auth-dialog')?.open||document.querySelector('.first-profile[open]')||refreshFlight)return;
  lastAccessRefresh=Date.now();
  refreshFlight=(async()=>{try{const fresh=await api('/api/session',{headers:{'X-Hub-Session-Refresh':'1'}});if(!$('#auth-dialog')?.open){session=fresh;window.Hub.session=session;renderSession()}}catch{}})();
  try{await refreshFlight}finally{refreshFlight=null}
}
window.addEventListener('focus',refreshAccess);document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshAccess()});setInterval(refreshAccess,120000+Math.floor(Math.random()*30000));
