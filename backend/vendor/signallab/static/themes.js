/* SignalLab appearance: local preferences, accessible motion and a little Bengaluru wit. */
(() => {
  'use strict';
  const STORAGE = 'signallab.appearance.v2';
  const THEMES = {
    arcade: {name:'Arcade', note:'Project Hub default', dark:true, color:'#72f2cc', second:'#101b2c', palette:{background:'#101b2c',grass:'#173b39',walk:'#294453',road:'#304052',roadCenter:'#37495d',curb:'#547084',marking:'#c7dae6',label:'#b6d7df',queueBadge:'#0b1727',queueText:'#edf5ff',accent:'#72f2cc'}},
    garden: {name:'Garden', note:'Botanical daylight', dark:false, color:'#397459', second:'#e7edda', palette:{background:'#e6eddb',grass:'#d7e3c8',walk:'#c5d4b9',road:'#748477',roadCenter:'#78877b',curb:'#aabda0',marking:'#f2f3dc',label:'#46603c',queueBadge:'#f6f7ed',queueText:'#375338',accent:'#397459'}},
    midnight: {name:'Midnight', note:'Quiet teal after hours', dark:true, color:'#72d5b5', second:'#142922', palette:{background:'#152820',grass:'#213c30',walk:'#314b3c',road:'#344b43',roadCenter:'#395047',curb:'#587262',marking:'#b9cfc0',label:'#c0ddce',queueBadge:'#10271f',queueText:'#d4f2e4',accent:'#72d5b5'}},
    indigo: {name:'Indigo', note:'A little cosmic energy', dark:true, color:'#b6a2fc', second:'#282441', palette:{background:'#25233b',grass:'#30314b',walk:'#484760',road:'#45465e',roadCenter:'#4a4b63',curb:'#6d6b88',marking:'#ddd7f4',label:'#dad4ef',queueBadge:'#26213e',queueText:'#e4dbff',accent:'#b6a2fc'}},
    sunset: {name:'Sunset', note:'Warm city evening', dark:false, color:'#ad613b', second:'#f3debf', palette:{background:'#f0e0c9',grass:'#e4d6b4',walk:'#d3c4a9',road:'#948b7c',roadCenter:'#9b9181',curb:'#bbaa90',marking:'#fff3d6',label:'#755842',queueBadge:'#fff6e8',queueText:'#714c37',accent:'#ad613b'}},
    terminal: {name:'Terminal', note:'Code, clarity, green', dark:true, color:'#a8e673', second:'#1d271d', palette:{background:'#1b241c',grass:'#243325',walk:'#3a4736',road:'#354436',roadCenter:'#3b493b',curb:'#5f7559',marking:'#c8d7bd',label:'#c6ddba',queueBadge:'#162119',queueText:'#d0edbc',accent:'#a8e673'}}
  };
  const JOKES = [
    {spot:'SILK BOARD',line:'Silk Board and my situationship have the same policy: keep me waiting, occasionally give me a green signal.',insight:'A green light means little if its timing ignores the queue. The agent observes demand before choosing.'},
    {spot:'OUTER RING ROAD',line:'My ORR stand-up update: “Still blocked. No movement since yesterday. Same dependency.”',insight:'When arrivals outpace discharge, changing the signal alone cannot create road capacity.'},
    {spot:'BENGALURU DATING',line:'I asked the signal for commitment. It said, “Three steps minimum, then we’ll see.”',insight:'The minimum-green rule blocks a requested switch until the current phase has lasted three steps.'},
    {spot:'MARATHAHALLI MOOD',line:'We planned a spontaneous Marathahalli meetup. The traffic asked us to submit a sprint estimate first.',insight:'Travel time is uncertain. Compare controllers across many random seeds instead of one lucky run.'},
    {spot:'AGENT WITH STANDARDS',line:'This Q-learning agent has healthier boundaries than me: it actually charges a penalty for unnecessary switching.',insight:'The reward subtracts one point for an accepted switch, as well as the total queued vehicles.'},
    {spot:'ELECTRONIC CITY ENERGY',line:'My playlist reached its emotional breakthrough before I reached the next signal.',insight:'Cumulative queue counts waiting across steps; a single snapshot misses how long congestion lasts.'},
    {spot:'THE GREEN FLAG',line:'Bengaluru’s most attractive green flag? The one facing my lane. Sorry, emotional availability.',insight:'Serving one direction keeps the other waiting. Signal control is a trade-off between competing queues.'},
    {spot:'WHITEFIELD PLANS',line:'“I’m five minutes away” in Whitefield is less a distance and more a reinforcement-learning hypothesis.',insight:'Predictions and measurements are different. These results come from the seeded simulation, not live city data.'},
    {spot:'THE FIXED-TIMER EX',line:'My fixed-timer ex checked the clock, ignored my needs, and changed the subject every ten steps.',insight:'A fixed controller follows its schedule. An adaptive policy uses the current state to choose an action.'},
    {spot:'BENGALURU PRODUCTIVITY',line:'At this signal I’ve answered emails, reconsidered my career, and still haven’t updated my location.',insight:'Reducing waiting is the goal. An animation looking smooth is not evidence that the policy performs better.'},
    {spot:'QUEUE THEORY, PERSONALLY',line:'The next lane is like someone else’s Instagram: always looks like it’s moving faster.',insight:'Judge both controllers with the same arrival stream. Otherwise the comparison is unfair.'},
    {spot:'EXPLORATION ERA',line:'The agent calls it epsilon-greedy exploration. I call it taking a “shortcut” and meeting the same jam again.',insight:'Training sometimes explores a random action. Evaluation uses the learned Q-table without updating it.'}
  ];
  const media = typeof window.matchMedia === 'function' ? window.matchMedia('(prefers-reduced-motion: reduce)') : {matches:false};
  let preferences = {};
  try {const raw=JSON.parse(localStorage.getItem(STORAGE)||'{}');if(raw&&typeof raw==='object'&&!Array.isArray(raw))preferences=raw;} catch { /* Private browsing can make storage unavailable. */ }
  const hasTheme = name => typeof name === 'string' && Object.prototype.hasOwnProperty.call(THEMES,name);
  let siteSettings = {}, currentTheme = hasTheme(preferences.theme) ? preferences.theme : 'arcade', initialized = false, jokeIndex = Math.floor(Math.random()*JOKES.length);
  const escape = value => String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  // CSS and canvas must agree: the operating-system accessibility setting wins.
  const motionEnabled = () => !media.matches && preferences.motion !== false;
  const effectsEnabled = () => preferences.effects !== false;
  const jokesEnabled = () => siteSettings.jokes_enabled !== false && preferences.jokes !== false;
  function save() {try{localStorage.setItem(STORAGE,JSON.stringify(preferences));}catch{ /* Preferences still work for this visit. */ }}
  function notify() {window.dispatchEvent(new CustomEvent('appearancechange',{detail:{theme:currentTheme,motion:motionEnabled(),effects:effectsEnabled(),jokes:jokesEnabled()}}));}
  function sync() {
    const root=document.documentElement;
    root.dataset.theme=currentTheme;root.dataset.mode=THEMES[currentTheme].dark?'dark':'light';root.dataset.motion=motionEnabled()?'on':'off';root.dataset.effects=effectsEnabled()?'on':'off';
    root.style.colorScheme=THEMES[currentTheme].dark?'dark':'light';
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content',THEMES[currentTheme].palette.background);
    document.querySelectorAll('[data-theme-choice]').forEach(el=>{const selected=el.dataset.themeChoice===currentTheme;el.classList.toggle('selected',selected);el.setAttribute('aria-pressed',String(selected));});
    const toggle=document.getElementById('theme-toggle');
    if(toggle){const dark=THEMES[currentTheme].dark;toggle.innerHTML=dark?'☀':'☾';toggle.setAttribute('aria-label',`Switch to ${dark?'light':'dark'} theme`);toggle.title=`${THEMES[currentTheme].name} · switch to ${dark?'light':'dark'} mode`;}
    const motion=document.getElementById('appearance-motion');if(motion){motion.checked=!motionEnabled();motion.disabled=media.matches;}
    const motionPolicy=document.getElementById('appearance-motion-policy');if(motionPolicy)motionPolicy.hidden=!media.matches;
    const effects=document.getElementById('appearance-effects');if(effects)effects.checked=effectsEnabled();
    const jokes=document.getElementById('appearance-jokes');if(jokes){jokes.checked=jokesEnabled();jokes.disabled=siteSettings.jokes_enabled===false;}
    const policy=document.getElementById('appearance-jokes-policy');if(policy)policy.hidden=siteSettings.jokes_enabled!==false;
    document.querySelectorAll('[data-joke-card]').forEach(el=>{el.hidden=!jokesEnabled();});
    const name=document.getElementById('appearance-current');if(name)name.textContent=THEMES[currentTheme].name;
  }
  function apply(name, persist=true) {
    if(!hasTheme(name))return false;
    currentTheme=name;
    if(persist){preferences.theme=name;preferences[THEMES[name].dark?'lastDark':'lastLight']=name;save();}
    sync();notify();return true;
  }
  function setSiteSettings(settings={}) {
    siteSettings=settings&&typeof settings==='object'?settings:{};
    if(!hasTheme(preferences.theme))currentTheme='arcade';
    sync();notify();
  }
  function panelMarkup() {
    return `<div class="appearance-head"><div><span class="eyebrow">MAKE IT YOURS</span><h3>Set the atmosphere.</h3></div><button class="icon-btn" type="button" data-close-appearance aria-label="Close appearance settings">×</button></div><p class="appearance-description">Six moods. One smart intersection.</p><div class="theme-options" role="group" aria-label="Visual theme">${Object.entries(THEMES).map(([id,t])=>`<button type="button" class="theme-swatch" data-theme-choice="${id}" aria-pressed="${id===currentTheme}" style="--swatch-main:${t.color};--swatch-ground:${t.second}"><span class="theme-preview" aria-hidden="true"><i></i><i></i><i></i></span><span><strong>${t.name}</strong><small>${t.note}</small></span><span class="theme-check" aria-hidden="true">✓</span></button>`).join('')}</div><div class="appearance-switches"><label class="appearance-setting" for="appearance-motion"><span><strong>Reduce motion</strong><small>A calmer view for reading and presenting</small></span><input type="checkbox" id="appearance-motion" role="switch" aria-describedby="appearance-motion-policy"></label><p id="appearance-motion-policy" class="appearance-policy" hidden>Reduced motion is enabled in your device settings.</p><label class="appearance-setting" for="appearance-effects"><span><strong>Scene effects</strong><small>Decorative glow and weather effects</small></span><input type="checkbox" id="appearance-effects" role="switch"></label><label class="appearance-setting" for="appearance-jokes"><span><strong>Bengaluru intermissions</strong><small>A cheeky line, a useful learning point</small></span><input type="checkbox" id="appearance-jokes" role="switch"></label><p id="appearance-jokes-policy" class="appearance-policy" hidden>Intermissions are turned off by your administrator.</p></div><div class="appearance-foot"><span class="status-dot"></span><span>Saved in this browser · <b id="appearance-current">${THEMES[currentTheme].name}</b></span></div>`;
  }
  function setPanel(open, returnFocus=false) {
    const panel=document.getElementById('appearance-panel'), trigger=document.getElementById('appearance-toggle');
    if(!panel)return;
    panel.hidden=!open;trigger?.setAttribute('aria-expanded',String(open));
    if(open)panel.querySelector('[data-theme-choice].selected')?.focus();
    if(!open&&returnFocus)trigger?.focus();
  }
  function jokeBody(joke) {
    return `<div class="joke-marker" aria-hidden="true"><span>BLR</span><i></i><i></i><i></i></div><div class="joke-copy"><span class="joke-kicker">A BENGALURU INTERMISSION <i>·</i> ${escape(joke.spot)}</span><p class="joke-line">${escape(joke.line)}</p><p class="joke-insight"><span>Under the joke</span>${escape(joke.insight)}</p></div><button type="button" class="btn small joke-next" data-next-joke aria-label="Read another Bengaluru traffic joke"><span aria-hidden="true">↻</span> Another one</button>`;
  }
  function renderJoke() {
    return `<aside class="traffic-joke" data-joke-card aria-label="Bengaluru traffic humour and learning insight"${jokesEnabled()?'':' hidden'}><div class="joke-inner" aria-live="polite" aria-atomic="true">${jokeBody(JOKES[jokeIndex])}</div><small class="joke-disclaimer">Fictional humour. Real learning point. No live Bengaluru traffic data.</small></aside>`;
  }
  function nextJoke(container) {
    jokeIndex=(jokeIndex+1+Math.floor(Math.random()*(JOKES.length-1)))%JOKES.length;
    const chosen=typeof container==='string'?document.querySelector(container):container;
    const cards=chosen?[chosen.matches?.('[data-joke-card]')?chosen:chosen.closest?.('[data-joke-card]')||chosen]:[...document.querySelectorAll('[data-joke-card]')];
    cards.forEach(card=>{const inner=card.querySelector('.joke-inner');if(inner)inner.innerHTML=jokeBody(JOKES[jokeIndex]);card.hidden=!jokesEnabled();});
    return JOKES[jokeIndex];
  }
  function init(options={}) {
    if(options.settings)setSiteSettings(options.settings);
    const panel=document.getElementById('appearance-panel');
    if(panel&&!panel.dataset.appearanceReady){panel.innerHTML=panelMarkup();panel.dataset.appearanceReady='true';panel.setAttribute('role','region');panel.setAttribute('aria-label','Appearance preferences');}
    const trigger=document.getElementById('appearance-toggle');if(trigger){trigger.setAttribute('aria-controls','appearance-panel');trigger.setAttribute('aria-expanded',String(panel?!panel.hidden:false));}
    sync();
    if(initialized)return;initialized=true;
    document.addEventListener('click',event=>{
      const target=event.target instanceof Element?event.target:null;if(!target)return;
      const theme=target.closest('[data-theme-choice]');if(theme){apply(theme.dataset.themeChoice);return;}
      if(target.closest('#theme-toggle')){const dark=THEMES[currentTheme].dark;const last=preferences[dark?'lastLight':'lastDark'];apply(hasTheme(last)&&THEMES[last].dark!==dark?last:dark?'garden':'midnight');return;}
      if(target.closest('#appearance-toggle')){const p=document.getElementById('appearance-panel');setPanel(!!p?.hidden);return;}
      if(target.closest('[data-close-appearance]')){setPanel(false,true);return;}
      const joke=target.closest('[data-next-joke]');if(joke){const card=joke.closest('[data-joke-card]');nextJoke(card);card?.querySelector('[data-next-joke]')?.focus({preventScroll:true});return;}
      if(!target.closest('#appearance-panel'))setPanel(false);
    });
    document.addEventListener('change',event=>{
      if(event.target.id==='appearance-motion')preferences.motion=!event.target.checked;
      else if(event.target.id==='appearance-effects')preferences.effects=event.target.checked;
      else if(event.target.id==='appearance-jokes')preferences.jokes=event.target.checked;
      else return;
      save();sync();notify();
    });
    document.addEventListener('keydown',event=>{const panel=document.getElementById('appearance-panel');if(event.key==='Escape'&&panel&&!panel.hidden){event.preventDefault();event.stopImmediatePropagation();setPanel(false,true);}},true);
    document.addEventListener('focusin',event=>{const panel=document.getElementById('appearance-panel');if(panel&&!panel.hidden&&!panel.contains(event.target)&&!event.target.closest?.('#appearance-toggle'))setPanel(false);});
    document.addEventListener('pointerdown',event=>{
      if(!motionEnabled()||event.button!==0)return;
      const button=event.target instanceof Element?event.target.closest('.btn,.journey-card,.theme-swatch'):null;
      if(!button||button.disabled)return;
      const rect=button.getBoundingClientRect(), ripple=document.createElement('span');ripple.className='touch-ripple';ripple.setAttribute('aria-hidden','true');ripple.style.left=`${event.clientX-rect.left}px`;ripple.style.top=`${event.clientY-rect.top}px`;button.append(ripple);setTimeout(()=>ripple.remove(),650);
    });
    if(typeof media.addEventListener==='function')media.addEventListener('change',()=>{sync();notify();});
  }
  window.Appearance={init,apply,current:()=>currentTheme,isDark:()=>THEMES[currentTheme].dark,palette:()=>({...THEMES[currentTheme].palette}),motionEnabled,effectsEnabled,jokesEnabled,setSiteSettings,renderJoke,nextJoke,themes:Object.keys(THEMES)};
  sync();
  // The controls are usable independently of authentication or model loading.
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',()=>init(),{once:true});else init();
})();
