/* Deterministic teaching examples; no model mutation, database writes or random arrivals. */
(() => {
  'use strict';
  const TICK_DEFAULT={ns:5,ew:4,phase:0,timer:2,action:1,arrival_ns:1,arrival_ew:0};
  const Q_DEFAULT={q:-4,reward:-2,next:-3,alpha:0.1,gamma:0.95};
  const PRESETS={blocked:{...TICK_DEFAULT},accepted:{...TICK_DEFAULT,timer:3},empty:{ns:0,ew:4,phase:0,timer:3,action:0,arrival_ns:1,arrival_ew:0}};
  const state={tickInputs:{...TICK_DEFAULT},qInputs:{...Q_DEFAULT},tick:null,q:null,tickError:'',qError:''};
  const safe = value => typeof esc==='function'?esc(value):String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const number = (raw,name) => {if(raw===null||raw===undefined||typeof raw==='boolean'||String(raw).trim()==='')throw new Error(`${name} needs a number.`);const n=Number(raw);if(!Number.isFinite(n))throw new Error(`${name} must be a finite number.`);return n;};
  const integer=(raw,name)=>{const n=number(raw,name);if(!Number.isSafeInteger(n)||n<0||n>=Number.MAX_SAFE_INTEGER)throw new Error(`${name} must be a non-negative whole number within the safe numeric range.`);return n;};
  const binary=(raw,name)=>{const n=number(raw,name);if(n!==0&&n!==1)throw new Error(`${name} must be 0 or 1.`);return n;};
  const unit=(raw,name)=>{const n=number(raw,name);if(n<0||n>1)throw new Error(`${name} must be between 0 and 1.`);return n;};
  const fmt=n=>Number(n.toPrecision(7)).toString();
  const phaseName=phase=>phase===0?'North–South':'East–West';
  const bin=q=>q===0?0:q<=2?1:q<=5?2:q<=9?3:4;
  function tick(raw) {
    const input={ns:integer(raw.ns,'NS queue'),ew:integer(raw.ew,'EW queue'),phase:binary(raw.phase,'Green phase'),timer:integer(raw.timer,'Phase timer'),action:binary(raw.action,'Action'),arrival_ns:binary(raw.arrival_ns,'NS arrival'),arrival_ew:binary(raw.arrival_ew,'EW arrival')};
    if(!Number.isSafeInteger(input.ns+input.ew+2))throw new Error('The combined queue is too large for exact integer arithmetic. Use smaller counts.');
    const switched=input.action===1&&input.timer>=3,blocked=input.action===1&&!switched;
    const phase=switched?1-input.phase:input.phase,timer=switched?1:input.timer+1;
    const queues=[input.ns,input.ew],departures=Math.min(2,queues[phase]);
    queues[phase]=Math.max(0,queues[phase]-2);
    const afterDischarge=[...queues];
    queues[0]+=input.arrival_ns;queues[1]+=input.arrival_ew;
    const total=queues[0]+queues[1],switchCost=switched?1:0,reward=-total-switchCost;
    return{input,switched,blocked,phase,timer,departures,afterDischarge,ns:queues[0],ew:queues[1],total,switchCost,reward:reward===0?0:reward,beforeState:[bin(input.ns),bin(input.ew),input.phase],afterState:[bin(queues[0]),bin(queues[1]),phase]};
  }
  function update(raw) {
    const input={q:number(raw.q,'Current Q-value'),reward:number(raw.reward,'Reward'),next:number(raw.next,'Best next Q-value'),alpha:unit(raw.alpha,'Alpha'),gamma:unit(raw.gamma,'Gamma')};
    const future=input.gamma*input.next,target=input.reward+future,error=target-input.q,change=input.alpha*error,updated=input.q+change;
    if(![future,target,error,change,updated].every(Number.isFinite))throw new Error('These values overflow the calculation. Use smaller magnitudes.');
    return{input,future,target,error,change,updated};
  }
  state.tick=tick(state.tickInputs);state.q=update(state.qInputs);
  function field(name,label,value,extra='') {return `<label class="dt-field"><span>${label}</span><input name="${name}" type="number" value="${safe(value)}" ${extra} required></label>`;}
  function select(name,label,value,options){return `<label class="dt-field"><span>${label}</span><select name="${name}">${options.map(([v,text])=>`<option value="${v}" ${String(value)===String(v)?'selected':''}>${text}</option>`).join('')}</select></label>`;}
  function tickForm() {
    const s=state.tickInputs;
    return `<section class="dt-panel"><div class="dt-section-top"><div><span class="eyebrow">01 / THE ENVIRONMENT</span><h2>Walk through one tick.</h2></div><span class="dt-code-label">Intersection.step()</span></div><p class="dt-section-copy">Choose the exact arrivals yourself. Change only the timer between the first two presets to see why a switch is accepted or blocked.</p><div class="dt-preset-group" role="group" aria-label="Single-tick examples"><button class="dt-preset" data-dt-preset="blocked" type="button">Timer 2 · blocked</button><button class="dt-preset" data-dt-preset="accepted" type="button">Timer 3 · accepted</button><button class="dt-preset" data-dt-preset="empty" type="button">Empty green queue</button></div><form id="dt-tick-form"><div class="dt-field-grid">${field('ns','NS queue · vehicles',s.ns,'min="0" step="1"')}${field('ew','EW queue · vehicles',s.ew,'min="0" step="1"')}${select('phase','Current green',s.phase,[[0,'North–South · phase 0'],[1,'East–West · phase 1']])}${field('timer','Elapsed green · ticks',s.timer,'min="0" step="1"')}${select('action','Requested action',s.action,[[0,'Keep the current green'],[1,'Request a switch']])}<div class="dt-field dt-fixed-field"><span>Model constants</span><div><code>MIN_GREEN = 3</code><code>DISCHARGE = 2</code></div></div></div><div class="dt-arrivals"><div><strong>Chosen arrivals this tick</strong><small>Explicit outcomes, not arrival probabilities.</small></div>${select('arrival_ns','NS arrival',s.arrival_ns,[[0,'0 · no arrival'],[1,'1 · one vehicle']])}${select('arrival_ew','EW arrival',s.arrival_ew,[[0,'0 · no arrival'],[1,'1 · one vehicle']])}</div><div class="dt-form-bottom"><span>Switch check → discharge → arrivals → reward</span><button class="btn primary" type="submit">Calculate this tick <span aria-hidden="true">→</span></button></div></form><div id="dt-tick-results" class="dt-results" aria-live="polite">${tickResult()}</div></section>`;
  }
  function queueState(title,ns,ew,phase,timer,observed) {
    return `<div class="dt-state-card"><span class="dt-small-label">${title}</span><div class="dt-state-queues"><div><span>NS</span><strong>${ns}</strong><i class="${phase===0?'green':'red'}" aria-label="${phase===0?'Green':'Red'} signal"></i></div><div><span>EW</span><strong>${ew}</strong><i class="${phase===1?'green':'red'}" aria-label="${phase===1?'Green':'Red'} signal"></i></div></div><div class="dt-state-caption"><span>${phase===0?'NS':'EW'} green · timer ${timer}</span><code>state (${observed.join(', ')})</code></div></div>`;
  }
  function tickResult() {
    if(!state.tick)return `<div class="dt-error" role="alert"><strong>Let’s check those inputs.</strong><p>${safe(state.tickError)}</p></div>`;
    const r=state.tick,s=r.input;
    return `<div class="dt-result-title"><span class="pill ${r.blocked?'dt-warning-pill':''}">${r.blocked?'SWITCH BLOCKED':r.switched?'SWITCH ACCEPTED':'GREEN KEPT'}</span><span>Calculated example · independent of the live run</span></div><div class="dt-state-transition">${queueState('BEFORE',s.ns,s.ew,s.phase,s.timer,r.beforeState)}<span class="dt-transition-arrow" aria-hidden="true">→</span>${queueState('AFTER',r.ns,r.ew,r.phase,r.timer,r.afterState)}</div><div class="dt-timeline"><article><span class="dt-step-number">1</span><div><h3>${r.blocked?'The timer blocks the request.':r.switched?'The green phase switches.':'The current green stays.'}</h3><p>${r.blocked?`The test is ${s.timer} ≥ 3, which is false. No switch penalty applies. The timer then advances to ${r.timer}.`:r.switched?`${s.timer} ≥ 3, so the request is accepted. Phase ${s.phase} becomes ${r.phase}; the timer resets to 0, then increments to 1. A one-point switch cost is recorded.`:`Action 0 keeps ${phaseName(r.phase)} green. The phase timer advances from ${s.timer} to ${r.timer}. No switch cost is recorded.`}</p></div></article><article><span class="dt-step-number">2</span><div><h3>${r.departures} ${r.departures===1?'vehicle leaves':'vehicles leave'} ${r.phase===0?'NS':'EW'}.</h3><p>The active green discharges min(queue, 2) vehicles. Queues after discharge: NS ${r.afterDischarge[0]}, EW ${r.afterDischarge[1]}.</p></div></article><article><span class="dt-step-number">3</span><div><h3>Add the chosen arrivals.</h3><p>NS +${s.arrival_ns}, EW +${s.arrival_ew}. Queues become NS ${r.ns}, EW ${r.ew}. Arrivals happen after discharge, so a newly arriving vehicle cannot leave during this tick.</p></div></article><article><span class="dt-step-number">4</span><div><h3>Measure the resulting penalty.</h3><p>Reward = −(${r.ns} + ${r.ew}) − ${r.switchCost} = <strong>${r.reward}</strong>. The new binned state is (${r.afterState.join(', ')}).</p></div></article></div><div class="dt-tick-total"><div><span>THIS TICK’S REWARD</span><strong>${r.reward}</strong></div><div><small>${r.total} queued vehicles</small><small>${r.switchCost} accepted-switch penalty</small></div><button class="btn small" type="button" data-dt-action="use-reward">Use this reward below <span aria-hidden="true">↓</span></button></div><p class="dt-detail-note">The timer affects switching eligibility but is absent from the agent’s observed state. This example follows one transition; it does not advance an episode or evaluate its termination.</p>`;
  }
  function qForm() {
    const s=state.qInputs;
    return `<section class="dt-panel"><div class="dt-section-top"><div><span class="eyebrow">02 / THE LEARNING UPDATE</span><h2>Make the equation tangible.</h2></div><span class="dt-code-label">QAgent.update()</span></div><p class="dt-section-copy">Put numbers into the original Q-learning update. Alpha controls how far the estimate moves; gamma weights the next-state value.</p><div class="dt-preset-group" role="group" aria-label="Q-update examples"><button class="dt-preset" data-dt-q-preset="standard" type="button">Original α = 0.10</button><button class="dt-preset" data-dt-q-preset="freeze" type="button">α = 0 · no learning</button><button class="dt-preset" data-dt-q-preset="jump" type="button">α = 1 · reach target</button></div><form id="dt-q-form"><div class="dt-q-fields">${field('q','Current Q-value',s.q,'step="any"')}${field('reward','Immediate reward',s.reward,'step="any"')}${field('next','Best next-state Q',s.next,'step="any"')}${field('alpha','Alpha · learning rate',s.alpha,'min="0" max="1" step="any"')}${field('gamma','Gamma · discount',s.gamma,'min="0" max="1" step="any"')}</div><div class="dt-form-bottom"><span>The original uses α = 0.10 and γ = 0.95.</span><button class="btn primary" type="submit">Calculate the update <span aria-hidden="true">→</span></button></div></form><div id="dt-q-results" class="dt-results" aria-live="polite">${qResult()}</div></section>`;
  }
  function qResult() {
    if(!state.q)return `<div class="dt-error" role="alert"><strong>Let’s check those inputs.</strong><p>${safe(state.qError)}</p></div>`;
    const r=state.q,s=r.input;
    const low=Math.min(s.q,r.target,r.updated),high=Math.max(s.q,r.target,r.updated),span=high-low||1;
    const position=value=>10+((value-low)/span)*80;
    return `<div class="dt-equation"><span>Q ← Q + α [ r + γ max Q(s′, a′) − Q ]</span><small>Numbers below are displayed to 7 significant digits.</small></div><div class="dt-calculation"><div><span>01</span><div><strong>Build the target</strong><code>${fmt(s.reward)} + ${fmt(s.gamma)} × (${fmt(s.next)})</code></div><b>${fmt(r.target)}</b></div><div><span>02</span><div><strong>Find the prediction error</strong><code>${fmt(r.target)} − (${fmt(s.q)})</code></div><b>${fmt(r.error)}</b></div><div><span>03</span><div><strong>Scale by the learning rate</strong><code>${fmt(s.alpha)} × (${fmt(r.error)})</code></div><b>${fmt(r.change)}</b></div><div class="dt-final-calculation"><span>04</span><div><strong>Update the estimate</strong><code>${fmt(s.q)} + (${fmt(r.change)})</code></div><b>${fmt(r.updated)}</b></div></div><div class="dt-q-visual"><div class="dt-q-visual-head"><span class="dt-small-label">A STEP TOWARD THE TARGET</span><span>${fmt(s.alpha*100)}% of the current error</span></div>${[['Old Q',s.q,'old'],['Target',r.target,'target'],['Updated Q',r.updated,'updated']].map(([label,value,cls])=>`<div class="dt-value-row"><span>${label}</span><div class="dt-value-track"><i class="${cls}" style="left:${position(value)}%"></i></div><strong>${fmt(value)}</strong></div>`).join('')}<p>${s.alpha===0?'With alpha zero, the table does not change.':s.alpha===1?'With alpha one, the new estimate equals the current target.':r.error===0?'The old estimate already equals the target, so the update is zero.':`The estimate moves ${fmt(s.alpha*100)}% of the way from the old Q-value to this target.`} A single update is not a guarantee that a policy will improve.</p></div><div class="dt-terminal-note"><strong>Original-code detail</strong><p>The supplied update always bootstraps from the next-state value, even on the final episode step, because it does not receive <code>done</code>. For a standard episodic terminal transition, the target would be the immediate reward alone.</p><button class="btn small" type="button" data-dt-action="open-code">Inspect the original code ↗</button></div>`;
  }
  function reproducibleText() {
    const lines=['SignalLab — Decision sandbox','Independent teaching example. No trained Q-values changed; no experiment saved.'];
    if(state.tick){const r=state.tick,s=r.input;lines.push('','INTERSECTION STEP',`Inputs: NS=${s.ns}, EW=${s.ew}, phase=${s.phase}, timer=${s.timer}, action=${s.action}, arrivals=[${s.arrival_ns}, ${s.arrival_ew}]`,'Constants: MIN_GREEN=3, DISCHARGE=2',`Switch accepted=${r.switched}; blocked=${r.blocked}; departures=${r.departures}`,`After: NS=${r.ns}, EW=${r.ew}, phase=${r.phase}, timer=${r.timer}, state=[${r.afterState.join(', ')}], reward=${r.reward}`);}
    if(state.q){const r=state.q,s=r.input;lines.push('','Q UPDATE',`Inputs: Q=${s.q}, reward=${s.reward}, best_next_Q=${s.next}, alpha=${s.alpha}, gamma=${s.gamma}`,`target=${r.target}; error=${r.error}; change=${r.change}; updated_Q=${r.updated}`,'Original formula: target = reward + gamma * best_next_Q; Q += alpha * (target - Q).');}
    return lines.join('\n');
  }
  function render() {
    return `<div class="decision-tools" id="decision-tools"><div class="dt-intro"><div><span class="eyebrow">THE WHY BEHIND THE NEXT MOVE</span><h1>One decision. Every detail.</h1><p>Pause the big picture. Change a number, follow a tick, and work through the learning update by hand.</p></div><span class="dt-intro-icon" aria-hidden="true">ƒ</span></div><div class="dt-sandbox-note"><span aria-hidden="true">⌁</span><p><strong>Your independent scratchpad.</strong> These examples do not change the trained model, move the live simulation, or create a saved experiment. Selected arrivals are deterministic teaching inputs.</p></div>${tickForm()}${qForm()}<section class="dt-copy-card"><div><span class="eyebrow">MAKE YOUR EXPLANATION REPRODUCIBLE</span><h3>Take these numbers with you.</h3><p>Copy the most recently calculated valid inputs, decisions and arithmetic from both tools.</p></div><button class="btn" type="button" data-dt-action="copy">Copy the worked example ↗</button><p id="dt-copy-status" role="status"></p><div id="dt-copy-fallback" hidden><label for="dt-reproduction">Select and copy this text:</label><textarea id="dt-reproduction" readonly rows="10"></textarea></div></section></div>`;
  }
  function readForm(form,names){return Object.fromEntries(names.map(name=>[name,form.elements.namedItem(name).value]));}
  function calculate(which,inputs,root) {
    state[which+'Inputs']={...inputs};
    try{state[which]=which==='tick'?tick(inputs):update(inputs);state[which+'Error']='';}
    catch(error){state[which]=null;state[which+'Error']=error.message;}
    root.querySelector(`#dt-${which}-results`).innerHTML=which==='tick'?tickResult():qResult();
    root.querySelector('#dt-copy-fallback').hidden=true;
    root.querySelector('#dt-copy-status').textContent='';
  }
  function setInputs(root,which,values) {const form=root.querySelector(`#dt-${which}-form`);Object.entries(values).forEach(([name,value])=>{form.elements.namedItem(name).value=String(value);});calculate(which,values,root);}
  function bind() {
    const root=document.getElementById('decision-tools');if(!root)return;
    root.onsubmit=event=>{const form=event.target;if(!['dt-tick-form','dt-q-form'].includes(form.id))return;event.preventDefault();const which=form.id==='dt-tick-form'?'tick':'q';calculate(which,readForm(form,Object.keys(which==='tick'?TICK_DEFAULT:Q_DEFAULT)),root);};
    root.onclick=async event=>{
      const target=event.target instanceof Element?event.target:null;if(!target)return;
      const preset=target.closest('[data-dt-preset]');if(preset&&Object.hasOwn(PRESETS,preset.dataset.dtPreset)){setInputs(root,'tick',PRESETS[preset.dataset.dtPreset]);return;}
      const qPreset=target.closest('[data-dt-q-preset]');if(qPreset){const key=qPreset.dataset.dtQPreset;if(['standard','freeze','jump'].includes(key))setInputs(root,'q',{...Q_DEFAULT,alpha:key==='freeze'?0:key==='jump'?1:Q_DEFAULT.alpha});return;}
      const action=target.closest('[data-dt-action]')?.dataset.dtAction;
      if(action==='open-code'){navigate('code');return;}
      if(action==='use-reward'&&state.tick){const form=root.querySelector('#dt-q-form'),values=readForm(form,Object.keys(Q_DEFAULT));values.reward=state.tick.reward;setInputs(root,'q',values);root.querySelector('#dt-q-results').scrollIntoView({block:'nearest'});return;}
      if(action==='copy'){
        if(!state.tick&&!state.q){root.querySelector('#dt-copy-status').textContent='Calculate at least one valid example before copying.';return;}
        const text=reproducibleText(),status=root.querySelector('#dt-copy-status');
        try{if(!navigator.clipboard?.writeText)throw new Error('Clipboard unavailable');await navigator.clipboard.writeText(text);status.textContent='Worked example copied. You can paste it into your notes.';}
        catch{const fallback=root.querySelector('#dt-copy-fallback'),area=root.querySelector('#dt-reproduction');fallback.hidden=false;area.value=text;area.focus();area.select();status.textContent='Automatic copy is unavailable here. The reproducible text is selected below for manual copying.';}
      }
    };
  }
  window.DecisionTools={render,bind,_test:{tick,update,bin,reproducibleText,presets:PRESETS}};
})();
