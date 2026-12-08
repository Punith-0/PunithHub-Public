/* Practice is local and personal. Nothing here creates an assignment grade. */
(() => {
  'use strict';
  const VERSION = 1;
  const QUESTIONS = [
    {id:'states',topic:'Represent the problem',question:'How many states can the original agent observe?',choices:['10 states','25 states','50 states','100 states'],answer:2,explanation:'There are five North–South queue bins, five East–West bins, and two green phases: 5 × 5 × 2 = 50 states. Two actions per state give 100 Q-values, not 100 states.',page:'learning'},
    {id:'timer',topic:'Know the model’s limits',question:'Two intersections have the same queue bins and green phase, but different elapsed green times. Can the agent distinguish them?',choices:['Yes, the phase timer is part of its state','No, the phase timer is tracked only by the environment','Yes, the Q-table stores each vehicle’s age','Only when epsilon is zero'],answer:1,explanation:'The state contains only two queue bins and the current phase. The environment separately tracks t_in_phase, which affects whether switching is allowed. Omitting it is a limitation of this state representation.',page:'code'},
    {id:'minimum',topic:'Follow an action',question:'The agent requests a switch when t_in_phase = 2. MIN_GREEN = 3. What does this tick do?',choices:['Switch immediately and subtract one extra reward point','Keep the phase; the switch request is blocked','Pause all movement until the next tick','Reset both queues to zero'],answer:1,explanation:'The switch condition checks t_in_phase ≥ 3 before incrementing the timer. At 2 it fails, so the phase stays the same. This blocked request does not receive the extra switching penalty.',page:'lab'},
    {id:'sequence',topic:'Read the environment',question:'Which order matches Intersection.step()?',choices:['Arrivals → reward → switch → discharge','Reward → arrivals → discharge → switch','Eligible switch → discharge → arrivals → queue penalty','Discharge → queue reset → arrivals → switch'],answer:2,explanation:'The environment first applies an eligible switch and its penalty, increments the phase timer, discharges up to two vehicles from the green queue, adds arrivals, then subtracts the combined resulting queue.',page:'code'},
    {id:'reward',topic:'Calculate the reward',question:'After a tick, NS has 3 vehicles and EW has 2. The signal actually switched this tick. What is the reward?',choices:['−5','+5','−6','−2'],answer:2,explanation:'Reward = −(3 + 2) − 1 = −6. The extra one-point penalty applies to an accepted switch. It does not apply merely because a switch was requested.',page:'learning'},
    {id:'greedy',topic:'Read the Q-table',question:'Q(keep) = −8 and Q(switch) = −3. During greedy evaluation, what does the policy request?',choices:['Keep, because 8 is a larger magnitude','Switch, because −3 is greater than −8','A random action, because both values are negative','No action until a Q-value becomes positive'],answer:1,explanation:'The greedy policy takes argmax: the larger value wins even when both are negative. It therefore requests a switch. The minimum-green rule can still block that request.',page:'learning'},
    {id:'update',topic:'Work one learning step',question:'Q = −4, reward = −2, best next Q = −3, alpha = 0.10, gamma = 0.95. What is the updated Q-value?',choices:['−4.085','−4.85','−3.8','−2.3'],answer:0,explanation:'The target is −2 + 0.95 × (−3) = −4.85. The update is −4 + 0.10 × (−4.85 − (−4)) = −4.085. Alpha moves the old estimate only partway toward the target.',page:'learning'},
    {id:'seeds',topic:'Compare fairly',question:'Why are the fixed and learned policies evaluated with matching random seeds?',choices:['To guarantee the learned policy wins','To give both policies the same arrival sequences','To disable all random arrivals','To make every episode start with the same learned Q-values'],answer:1,explanation:'With this simulator’s fixed random-draw pattern, matched seeds produce matched arrival sequences. Differences then reflect controller decisions rather than one controller receiving luckier traffic.',page:'results'},
    {id:'metric',topic:'Report the measured outcome',question:'The average queue is lower in an experiment. Which claim is supported directly by this model?',choices:['Average vehicle journey time fell by the same percentage','The real Bengaluru junction is ready for deployment','Fewer vehicles were queued on average across simulation steps','Every individual vehicle waited less time'],answer:2,explanation:'The model measures aggregate queue length in vehicles. It does not track individual travel times or waiting seconds. Lower average queue is useful evidence about this simulation, with that scope.',page:'results'},
    {id:'terminal',topic:'Spot a code limitation',question:'What does the supplied original QAgent.update() do on the final step of an episode?',choices:['Uses only the final reward automatically','Skips learning on that step','Bootstraps from the next-state value because it is not passed done','Clears the whole Q-table'],answer:2,explanation:'The original update always uses reward + gamma × max Q(next_state); it receives no done flag. A standard episodic terminal target would omit that future-value term. The source is preserved so this limitation can be discussed.',page:'code'}
  ];
  const TOPICS = ['All terms','The model','Learning','Evidence','Workspace'];
  const META = {
    'state':{topic:'The model',page:'learning',example:'NS has 4 vehicles, EW has 1, NS is green → state (2, 1, 0).',keywords:'observation representation tuple'},
    'queue bin':{topic:'The model',page:'code',example:'Four vehicles belong to bin 2, whose range is 3–5 vehicles.',keywords:'discretization bucket category'},
    'action':{topic:'The model',page:'lab',example:'Action 1 requests a switch; it does not guarantee that the phase changes.',keywords:'keep switch decision'},
    'reward':{topic:'Learning',page:'learning',example:'A combined queue of 5 after an accepted switch gives a reward of −6.',keywords:'penalty cost objective'},
    'q-value':{topic:'Learning',page:'learning',example:'−3 is preferable to −8. Higher value does not have to mean positive value.',keywords:'value utility estimate'},
    'epsilon-greedy':{topic:'Learning',page:'code',example:'Epsilon 0.05 means a 5% chance of choosing a random action; that random action may still match the greedy choice.',keywords:'exploration exploitation random epsilon'},
    'alpha / learning rate':{topic:'Learning',page:'learning',example:'Alpha 0.10 moves the estimate 10% of the way toward the current target.',keywords:'alpha rate update'},
    'gamma / discount':{topic:'Learning',page:'learning',example:'Gamma 0.95 multiplies the best next-state value when forming the target.',keywords:'gamma future discount factor'},
    'episode':{topic:'The model',page:'lab',example:'One complete Live lab replay contains 200 simulation steps.',keywords:'reset horizon tick simulation'},
    'matched seed':{topic:'Evidence',page:'results',example:'The original evaluation uses seeds 50000 through 50049 for each policy.',keywords:'random reproducibility fairness comparison'},
    'return':{topic:'Evidence',page:'results',example:'A return of −100 is better than −160 because it represents a smaller total penalty.',keywords:'score cumulative reward episode'},
    'distribution shift':{topic:'Evidence',page:'lab',example:'Training at arrivals (0.40, 0.20) then evaluating at (0.80, 0.70) changes the traffic distribution.',keywords:'generalization training test rush hour'}
  };
  const EXTRAS = [
    {term:'Minimum green',definition:'The environment rejects a switch when fewer than three steps have elapsed in the current phase.',topic:'The model',page:'lab',example:'At timer 2, a switch is blocked. At timer 3, it can be accepted.',keywords:'MIN_GREEN constraint safety timer'},
    {term:'Discharge',definition:'Up to two queued vehicles leave the currently green direction pair in each step, before new arrivals are added.',topic:'The model',page:'code',example:'A green queue containing one vehicle discharges one, not two. Queue counts cannot become negative.',keywords:'DISCHARGE service capacity departures'},
    {term:'Bernoulli arrival',definition:'Each direction pair independently receives either zero or one new vehicle per step, using its configured arrival probability.',topic:'The model',page:'lab',example:'p_NS = 0.40 is a 40% chance of one NS arrival per tick, not exactly 40 arrivals in every 100 ticks.',keywords:'probability randomness p_ns p_ew'},
    {term:'Green phase',definition:'Phase 0 serves North–South; phase 1 serves East–West. Only the active phase discharges vehicles.',topic:'The model',page:'lab',example:'Switching uses 1 − phase, which exchanges 0 and 1.',keywords:'signal direction north south east west'},
    {term:'Greedy policy',definition:'A policy that selects the action with the largest stored Q-value, without random exploration.',topic:'Learning',page:'learning',example:'When both action values tie, numpy.argmax returns action 0: keep.',keywords:'argmax evaluation exploitation tie'},
    {term:'Q-table',definition:'The original table has shape (5, 5, 2, 2): two queue-bin axes, green phase, then action.',topic:'Learning',page:'learning',example:'50 observed states × 2 actions = 100 stored values.',keywords:'numpy tabular matrix dimensions'},
    {term:'Bellman target',definition:'The target used by the original update is the immediate reward plus gamma times the maximum next-state Q-value.',topic:'Learning',page:'code',example:'Reward −2 and best next Q −3 with gamma 0.95 produce a target of −4.85.',keywords:'equation update bootstrap TD temporal difference'},
    {term:'Terminal transition',definition:'The final step when an episode ends. A standard episodic update should stop bootstrapping at this point.',topic:'Learning',page:'code',example:'The original update does not receive done and still uses the next-state term on tick 200.',keywords:'done termination bootstrap limitation'},
    {term:'Training versus evaluation',definition:'Training explores actions and updates Q-values. Evaluation measures a fixed learned policy without changing its Q-table.',topic:'Learning',page:'results',example:'Moving the replay slider shows recorded decisions; it does not train the agent.',keywords:'replay learning exploration test'},
    {term:'Average queue',definition:'The mean combined NS and EW queue over simulation steps. It is measured in vehicles, not seconds.',topic:'Evidence',page:'results',example:'Combined queues 2, 4 and 3 over three steps have an average of 3 vehicles.',keywords:'congestion measurement metric wait travel time'},
    {term:'Mean episode maximum',definition:'The original evaluation finds the largest combined queue within each episode, then averages those maxima across episodes.',topic:'Evidence',page:'results',example:'Episode maxima 5 and 9 give a mean episode maximum of 7; the worst observed value was 9.',keywords:'max_queue maximum worst peak statistic'},
    {term:'Fixed-timer baseline',definition:'A comparison policy that requests a switch when the current phase timer reaches ten steps, regardless of queue size.',topic:'Evidence',page:'lab',example:'The baseline follows a schedule; the learned policy chooses from its observed queue bins and phase.',keywords:'fixed cycle controller baseline comparison'},
    {term:'SQLite journal',definition:'The local database stores experiment settings, outcomes and saved replays, alongside account and classroom records.',topic:'Workspace',page:'journal',example:'Replaying a saved experiment reads its recorded run instead of creating a duplicate experiment.',keywords:'database persistence experiment history saved'},
    {term:'Practice score',definition:'A personal quiz result saved in this browser for the signed-in account. It is not submitted to a faculty member or used as an assignment grade.',topic:'Workspace',page:'quiz',example:'You can retry this practice without changing any classroom assessment.',keywords:'quiz marks local storage privacy student'}
  ];
  const LABELS = {lab:'Live lab',learning:'How it learns',code:'Code explorer',results:'Results',journal:'Experiment journal',quiz:'Practice quiz'};
  const safe = value => typeof esc === 'function' ? esc(value) : String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const memory = new Map();
  let glossaryQuery='', glossaryTopic='All terms', persistenceAvailable=true, glossaryShortcutBound=false;
  const identity = () => typeof S !== 'undefined' && S.auth?.user?.id != null ? String(S.auth.user.id) : null;
  const storageKey = id => id===null ? null : `signallab.practice.v${VERSION}.user.${encodeURIComponent(id)}`;
  const fresh = () => ({version:VERSION,answers:{},current:0,finished:false,history:[]});
  function normalize(raw) {
    const clean=fresh();
    if(!raw||typeof raw!=='object'||raw.version!==VERSION)return clean;
    if(Number.isInteger(raw.current)&&raw.current>=0&&raw.current<QUESTIONS.length)clean.current=raw.current;
    if(raw.answers&&typeof raw.answers==='object')QUESTIONS.forEach(q=>{const answer=raw.answers[q.id];if(Number.isInteger(answer)&&answer>=0&&answer<q.choices.length)clean.answers[q.id]=answer;});
    clean.finished=raw.finished===true&&Object.keys(clean.answers).length===QUESTIONS.length;
    if(Array.isArray(raw.history))clean.history=raw.history.filter(h=>h&&Number.isInteger(h.score)&&h.score>=0&&h.score<=QUESTIONS.length&&h.total===QUESTIONS.length&&typeof h.completedAt==='string'&&Number.isFinite(Date.parse(h.completedAt))).slice(-12).map(h=>({score:h.score,total:QUESTIONS.length,completedAt:h.completedAt}));
    return clean;
  }
  function readPractice(id=identity()) {
    const key=storageKey(id)||'anonymous';
    if(memory.has(key))return memory.get(key);
    let raw=null;
    if(id!==null)try{raw=JSON.parse(localStorage.getItem(key)||'null');}catch{persistenceAvailable=false;}
    const state=normalize(raw);memory.set(key,state);return state;
  }
  function savePractice(state,id=identity()) {
    const key=storageKey(id);memory.set(key||'anonymous',state);
    if(key)try{localStorage.setItem(key,JSON.stringify(state));}catch{persistenceAvailable=false;}
  }
  function grade(answers) {
    const answered=QUESTIONS.filter(q=>Number.isInteger(answers[q.id]));
    const correct=answered.filter(q=>answers[q.id]===q.answer).length;
    return {answered:answered.length,correct,total:QUESTIONS.length,percent:Math.round(correct/QUESTIONS.length*100),complete:answered.length===QUESTIONS.length};
  }
  function submit(state,index,choice) {
    const question=QUESTIONS[index];
    if(!question||!Number.isInteger(choice)||choice<0||choice>=question.choices.length||Object.hasOwn(state.answers,question.id))return false;
    state.answers[question.id]=choice;return true;
  }
  function finish(state,date=new Date().toISOString()) {
    const score=grade(state.answers);if(!score.complete||state.finished)return false;
    state.finished=true;state.history.push({score:score.correct,total:score.total,completedAt:date});state.history=state.history.slice(-12);return true;
  }
  function glossaryEntries() {
    const base=Array.isArray(window.STORY?.glossary)?window.STORY.glossary:[];
    const entries=base.filter(x=>x&&typeof x.term==='string'&&typeof x.definition==='string').map(x=>({...x,...(META[x.term.toLowerCase()]||{topic:'Learning',page:'learning',example:'Explore this concept alongside the source and recorded simulation.',keywords:''})}));
    EXTRAS.forEach(extra=>{if(!entries.some(x=>x.term.toLowerCase()===extra.term.toLowerCase()))entries.push({...extra});});
    return entries.sort((a,b)=>a.term.localeCompare(b.term));
  }
  function filterEntries(entries,query,topic) {
    const words=String(query).trim().toLowerCase().split(/\s+/).filter(Boolean);
    return entries.filter(e=>(topic==='All terms'||e.topic===topic)&&words.every(word=>`${e.term} ${e.definition} ${e.example||''} ${e.keywords||''}`.toLowerCase().includes(word)));
  }
  function highlight(value,query) {
    const words=[...new Set(String(query).trim().split(/\s+/).filter(Boolean))].sort((a,b)=>b.length-a.length);
    if(!words.length)return safe(value);
    const pattern=new RegExp(`(${words.map(w=>w.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|')})`,'gi');
    return String(value).split(pattern).map((part,i)=>i%2?`<mark>${safe(part)}</mark>`:safe(part)).join('');
  }
  function intro(kicker,title,copy,icon) {
    return `<div class="lt-intro"><div><span class="eyebrow">${kicker}</span><h1>${title}</h1><p>${copy}</p></div><span class="lt-intro-icon" aria-hidden="true">${icon}</span></div>`;
  }
  function storageNote() {return `<p class="lt-storage-note"><span aria-hidden="true">⌁</span> ${persistenceAvailable&&identity()!==null?'Progress stays in this browser, scoped to your account.':'Progress is available for this visit; browser storage is unavailable.'} This is practice, not a faculty grade.</p>`;}
  function related(page,text) {return `<button class="btn small lt-related" type="button" data-lt-jump="${page}">${text||`Open ${LABELS[page]||page}`} <span aria-hidden="true">↗</span></button>`;}
  function quizView() {
    const state=readPractice(),score=grade(state.answers);
    return intro('TEST THE UNDERSTANDING','Your next green light.','A little recall, a little reasoning. Check what the model actually does, with explanations after every answer.','?')+`<div class="lt-quiz-status"><span class="pill"><span class="status-dot"></span> PERSONAL PRACTICE</span><span>${state.history.length?`${state.history.length} completed attempt${state.history.length===1?'':'s'} · best ${Math.max(...state.history.map(h=>h.score))}/${QUESTIONS.length}`:'No pressure. Learn at your own pace.'}</span></div>${state.finished?quizSummary(state,score):quizQuestion(state,score)}${storageNote()}`;
  }
  function quizQuestion(state,score) {
    const q=QUESTIONS[state.current],checked=Object.hasOwn(state.answers,q.id),choice=state.answers[q.id],correct=choice===q.answer;
    return `<div class="lt-quiz-layout"><section class="lt-question-card"><div class="lt-question-top"><span class="eyebrow">${safe(q.topic)}</span><span>${String(state.current+1).padStart(2,'0')} <i>/ ${QUESTIONS.length}</i></span></div><form id="lt-answer-form"><fieldset class="lt-answer-fieldset"><legend>${safe(q.question)}</legend><div class="lt-choices">${q.choices.map((option,i)=>`<label class="lt-choice${checked&&i===q.answer?' correct':''}${checked&&i===choice&&!correct?' incorrect':''}"><input type="radio" name="lt-choice" value="${i}" ${checked&&i===choice?'checked ':''}${checked?'disabled':''}><span class="lt-choice-letter">${String.fromCharCode(65+i)}</span><span class="lt-choice-text">${safe(option)}</span>${checked&&i===q.answer?'<span class="lt-choice-result" aria-label="Correct answer">✓</span>':checked&&i===choice?'<span class="lt-choice-result" aria-label="Your answer was incorrect">×</span>':''}</label>`).join('')}</div></fieldset>${checked?`<div class="lt-answer-feedback ${correct?'correct':'incorrect'}" role="status"><strong>${correct?'Exactly. Here’s why.':'A useful one to revisit.'}</strong><p>${safe(q.explanation)}</p>${related(q.page,'See the concept in action')}</div>`:'<p class="lt-answer-hint" id="lt-answer-hint" role="status">Choose an answer, then check your reasoning.</p>'}<div class="lt-question-actions"><button class="btn" type="button" data-lt-action="previous" ${state.current===0?'disabled':''}>← Previous</button>${checked?`<button class="btn primary" type="button" data-lt-action="${score.complete?'finish':'next'}">${score.complete?'See my practice results':state.current===QUESTIONS.length-1?'Continue unanswered':'Next question'} <span aria-hidden="true">→</span></button>`:'<button class="btn primary" type="submit">Check my answer <span aria-hidden="true">→</span></button>'}</div></form></section><aside class="lt-progress-card"><span class="eyebrow">YOUR ROUTE</span><h3>One concept at a time.</h3><div class="lt-progress-number">${score.answered}<span> / ${QUESTIONS.length} checked</span></div><div class="lt-progress-track" role="progressbar" aria-label="Questions checked" aria-valuenow="${score.answered}" aria-valuemin="0" aria-valuemax="${QUESTIONS.length}"><span style="width:${score.answered/QUESTIONS.length*100}%"></span></div><div class="lt-question-map" aria-label="Jump to a question">${QUESTIONS.map((item,i)=>{const answered=Object.hasOwn(state.answers,item.id),right=answered&&state.answers[item.id]===item.answer;return `<button class="lt-question-dot${answered?right?' correct':' incorrect':''}${state.current===i?' current':''}" type="button" data-lt-question="${i}" ${state.current===i?'aria-current="step"':''} aria-label="Question ${i+1}, ${answered?right?'correct':'review recommended':'unanswered'}">${i+1}</button>`;}).join('')}</div><div class="lt-map-key"><span>✓ Correct: ${score.correct}</span><span>↺ Review: ${score.answered-score.correct}</span></div><p>Jump between questions whenever you like. Checked answers stay locked for this attempt so your score stays meaningful.</p><div class="lt-study-link">${related('learning','Refresh the learning loop')}</div></aside></div>`;
  }
  function quizSummary(state,score) {
    const full=score.correct===score.total;
    return `<section class="lt-result-hero"><div class="lt-score-orbit" style="--score-progress:${score.percent}%"><div><strong>${score.correct}<span>/${score.total}</span></strong><small>PRACTICE SCORE</small></div></div><div class="lt-result-copy"><span class="eyebrow">${full?'ALL SIGNALS GREEN':'A GOOD PLACE TO KEEP LEARNING'}</span><h2>${full?'You know this intersection.':'Understanding grows with a second look.'}</h2><p>${full?'You connected the state, controller, evidence and limitations. Try explaining one of these answers aloud to make it stick.':`${score.total-score.correct} concept${score.total-score.correct===1?' deserves':'s deserve'} another look. Review the explanations below, visit the relevant tab, then try again.`}</p><div class="lt-result-actions"><button class="btn primary" type="button" data-lt-action="retry">Try a fresh attempt ↻</button>${related('lab','Take it to the lab')}</div></div></section><div class="section-head"><h3>Your answer review</h3><span>Explanation included for all ${score.total} questions</span></div><div class="lt-review-list">${QUESTIONS.map((q,i)=>{const correct=state.answers[q.id]===q.answer;return `<details class="lt-review-item${correct?' correct':' incorrect'}" ${correct?'':'open'}><summary><span class="lt-review-status" aria-label="${correct?'Correct':'Incorrect'}">${correct?'✓':'↺'}</span><span><small>${String(i+1).padStart(2,'0')} / ${safe(q.topic)}</small><strong>${safe(q.question)}</strong></span><span class="lt-review-expand" aria-hidden="true">+</span></summary><div class="lt-review-body"><p><strong>Your answer:</strong> ${safe(q.choices[state.answers[q.id]])}</p>${correct?'':`<p class="lt-right-answer"><strong>Correct answer:</strong> ${safe(q.choices[q.answer])}</p>`}<p>${safe(q.explanation)}</p>${related(q.page,'Revisit this concept')}</div></details>`;}).join('')}</div>${state.history.length>1?`<section class="lt-history-card"><div><span class="eyebrow">YOUR RECENT PRACTICE</span><h3>A record of the learning.</h3><p>Only your last 12 completed attempts are kept in this browser.</p></div><div class="lt-attempts">${state.history.slice(-5).reverse().map((h,i)=>`<div><strong>${h.score}<span>/${h.total}</span></strong><small>${i===0?'LATEST':safe(new Date(h.completedAt).toLocaleDateString('en-IN',{day:'numeric',month:'short',timeZone:'Asia/Kolkata'}))}</small></div>`).join('')}</div></section>`:''}`;
  }
  function glossaryView() {
    const entries=glossaryEntries();
    return intro('A SMALL DICTIONARY FOR A BIG IDEA','Find the word. Get the idea.','Plain-language definitions, concrete examples and a direct route back to the part of the lab where each concept appears.','Aa')+`<div class="lt-glossary-toolbar"><label class="lt-search"><span aria-hidden="true">⌕</span><input type="search" id="lt-glossary-search" maxlength="100" placeholder="Try “reward”, “same seeds” or “queue”…" value="${safe(glossaryQuery)}" aria-label="Search glossary terms, definitions and examples"><kbd>/</kbd></label><button class="btn" type="button" data-lt-action="clear-search">Clear filters</button></div><div class="lt-topic-filters" role="group" aria-label="Filter glossary by topic">${TOPICS.map(topic=>`<button type="button" data-lt-topic="${safe(topic)}" class="${glossaryTopic===topic?'active':''}" aria-pressed="${glossaryTopic===topic}">${safe(topic)}</button>`).join('')}</div><div class="lt-glossary-meta"><span id="lt-glossary-count" role="status" aria-live="polite"></span><span>${entries.length} useful concepts · source-aligned examples</span></div><div id="lt-glossary-results">${glossaryResults(entries)}</div><div class="lt-glossary-foot"><span>Knowing a definition is a start. Recognising it in the code is the next step.</span>${related('quiz','Check your understanding')}</div>`;
  }
  function glossaryResults(entries=glossaryEntries()) {
    const filtered=filterEntries(entries,glossaryQuery,glossaryTopic);
    if(!filtered.length)return `<div class="lt-no-results"><span aria-hidden="true">⌕</span><h3>No matching concepts yet.</h3><p>Try a shorter phrase, another topic, or clear the filters.</p><button class="btn" type="button" data-lt-action="clear-search">Show all terms</button></div>`;
    return `<div class="lt-glossary-grid">${filtered.map(e=>`<article class="lt-term-card"><div class="lt-term-top"><span>${safe(e.topic)}</span><span aria-hidden="true">${safe(e.term.slice(0,1).toUpperCase())}</span></div><h2>${highlight(e.term,glossaryQuery)}</h2><p>${highlight(e.definition,glossaryQuery)}</p><div class="lt-term-example"><span>IN THIS PROJECT</span><p>${highlight(e.example,glossaryQuery)}</p></div>${related(e.page,`See in ${LABELS[e.page]||e.page}`)}</article>`).join('')}</div>`;
  }
  function updateGlossary(root) {
    const entries=glossaryEntries(),count=filterEntries(entries,glossaryQuery,glossaryTopic).length;
    root.querySelector('#lt-glossary-results').innerHTML=glossaryResults(entries);
    root.querySelector('#lt-glossary-count').textContent=`${count} ${count===1?'term':'terms'}${glossaryQuery?` matching “${glossaryQuery}”`:''}`;
    root.querySelectorAll('[data-lt-topic]').forEach(button=>{const selected=button.dataset.ltTopic===glossaryTopic;button.classList.toggle('active',selected);button.setAttribute('aria-pressed',String(selected));});
  }
  function render(page) {return `<div class="learning-tools" id="learning-tools" data-tool="${page==='quiz'?'quiz':'glossary'}">${page==='quiz'?quizView():glossaryView()}</div>`;}
  function bind(page) {
    const root=document.getElementById('learning-tools');if(!root)return;
    const owner=identity();
    const refresh=()=>{root.innerHTML=page==='quiz'?quizView():glossaryView();if(page==='glossary')updateGlossary(root);};
    root.onclick=event=>{
      const target=event.target instanceof Element?event.target:null;if(!target)return;
      if(owner!==identity())return;
      const jump=target.closest('[data-lt-jump]');if(jump){navigate(jump.dataset.ltJump);return;}
      const topic=target.closest('[data-lt-topic]');if(topic){glossaryTopic=topic.dataset.ltTopic;updateGlossary(root);return;}
      const question=target.closest('[data-lt-question]');if(question){const state=readPractice();state.current=Number(question.dataset.ltQuestion);savePractice(state);refresh();root.querySelector('legend')?.scrollIntoView({block:'nearest'});return;}
      const action=target.closest('[data-lt-action]')?.dataset.ltAction;if(!action)return;
      if(action==='clear-search'){glossaryQuery='';glossaryTopic='All terms';root.querySelector('#lt-glossary-search').value='';updateGlossary(root);root.querySelector('#lt-glossary-search').focus();return;}
      const state=readPractice();
      if(action==='previous')state.current=Math.max(0,state.current-1);
      else if(action==='next'){const unanswered=QUESTIONS.findIndex((q,i)=>i>state.current&&!Object.hasOwn(state.answers,q.id));state.current=unanswered>=0?unanswered:QUESTIONS.findIndex(q=>!Object.hasOwn(state.answers,q.id));if(state.current<0)state.current=QUESTIONS.length-1;}
      else if(action==='finish')finish(state);
      else if(action==='retry'){state.answers={};state.current=0;state.finished=false;}
      else return;
      savePractice(state);refresh();root.querySelector('legend,.lt-result-copy h2')?.scrollIntoView({block:'nearest'});
    };
    root.onsubmit=event=>{
      if(event.target.id!=='lt-answer-form')return;event.preventDefault();if(owner!==identity())return;
      const selected=root.querySelector('input[name="lt-choice"]:checked');
      if(!selected){const hint=root.querySelector('#lt-answer-hint');if(hint){hint.textContent='Choose one answer before checking.';hint.classList.add('needs-answer');}root.querySelector('input[name="lt-choice"]')?.focus();return;}
      const state=readPractice();if(submit(state,state.current,Number(selected.value))){savePractice(state);refresh();root.querySelector('.lt-answer-feedback')?.scrollIntoView({block:'nearest'});}
    };
    root.oninput=event=>{if(event.target.id==='lt-glossary-search'){glossaryQuery=event.target.value.slice(0,100);updateGlossary(root);}};
    if(!glossaryShortcutBound&&typeof document.addEventListener==='function'){
      glossaryShortcutBound=true;
      document.addEventListener('keydown',event=>{
        const visibleRoot=document.getElementById('learning-tools');
        if(event.key!=='/'||event.ctrlKey||event.metaKey||event.altKey||/INPUT|TEXTAREA|SELECT/.test(event.target.tagName)||event.target.isContentEditable||visibleRoot?.dataset.tool!=='glossary'||visibleRoot.closest('[hidden]'))return;
        event.preventDefault();visibleRoot.querySelector('#lt-glossary-search')?.focus();
      });
    }
    if(page==='glossary')updateGlossary(root);
  }
  window.LearningTools={render,bind,_test:{questions:QUESTIONS,normalize,grade,submit,finish,fresh,storageKey,filterEntries,glossaryEntries,highlight,readPractice}};
})();
