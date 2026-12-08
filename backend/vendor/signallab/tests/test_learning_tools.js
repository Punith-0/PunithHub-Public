// Practice and glossary regressions. Run: node tests/test_learning_tools.js
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const saved=new Map();
let choice=null;
const hint={textContent:'',classList:{add(){}},focus(){}};
const root={innerHTML:'',querySelector(selector){
  if(selector==='input[name="lt-choice"]:checked')return choice===null?null:{value:String(choice)};
  if(selector==='#lt-answer-hint'||selector==='input[name="lt-choice"]')return hint;
  return null;
}};
class Element{constructor(action){this.dataset={ltAction:action};}closest(selector){return selector==='[data-lt-action]'?this:null;}}
const sandbox={window:{},S:{auth:{authenticated:true,user:{id:11}}},Element,document:{getElementById:()=>root},
  localStorage:{getItem:key=>saved.get(key)||null,setItem:(key,value)=>saved.set(key,value)},
  navigate(){},toast(){},console};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(__dirname,'..','static','story.js'),'utf8'),sandbox);
vm.runInContext(fs.readFileSync(path.join(__dirname,'..','static','learning-tools.js'),'utf8'),sandbox);
const app=sandbox.window.LearningTools,t=app._test;

// Submission requires a choice, writes the signed-in user's local progress and locks it.
app.render('quiz');app.bind('quiz');
root.onsubmit({target:{id:'lt-answer-form'},preventDefault(){}});
assert.equal(t.grade(t.readPractice().answers).answered,0);
assert.match(hint.textContent,/Choose one answer/);
choice=t.questions[0].answer;
root.onsubmit({target:{id:'lt-answer-form'},preventDefault(){}});
assert.equal(t.grade(t.readPractice().answers).correct,1);
assert.equal(JSON.parse(saved.get(t.storageKey('11'))).answers.states,choice);
assert.equal(t.submit(t.readPractice(),0,(choice+1)%4),false,'checked answers cannot be replaced');
assert.equal(t.submit(t.readPractice(),1,-1),false,'invalid answer cannot be recorded');
assert.equal(t.finish(t.readPractice()),false,'incomplete attempt cannot be finalized');

// Changing accounts must not reveal or change another user's practice.
sandbox.S.auth.user.id=22;
assert.equal(t.grade(t.readPractice().answers).answered,0);
root.onclick({target:new Element('retry')});
assert.equal(t.grade(t.readPractice('11').answers).answered,1,'stale account handler must do nothing');
app.bind('quiz');
choice=0;root.onsubmit({target:{id:'lt-answer-form'},preventDefault(){}});
assert.equal(JSON.parse(saved.get(t.storageKey('22'))).answers.states,0);
assert.equal(JSON.parse(saved.get(t.storageKey('11'))).answers.states,t.questions[0].answer);

// Finishing records one result; retry resets answers while preserving the history.
const state=t.readPractice();
t.questions.forEach((q,index)=>{if(index>0)t.submit(state,index,q.answer);});
assert.equal(t.grade(state.answers).correct,t.questions.length-1);
root.onclick({target:new Element('finish')});
assert.equal(state.finished,true);assert.equal(state.history.length,1);
root.onclick({target:new Element('finish')});
assert.equal(state.history.length,1,'double-click finish must not duplicate the attempt');
root.onclick({target:new Element('retry')});
assert.equal(t.grade(state.answers).answered,0);assert.equal(state.finished,false);assert.equal(state.history.length,1);

// Treat local storage as untrusted input and cap retained attempt history.
const dirty=t.normalize({version:1,current:900,finished:true,answers:{states:99,timer:-1,minimum:'1'},history:[{score:999,total:10,completedAt:'bad'}]});
assert.equal(dirty.current,0);assert.equal(dirty.finished,false);assert.equal(Object.keys(dirty.answers).length,0);assert.equal(dirty.history.length,0);
const history=Array.from({length:20},(_,i)=>({score:i%11,total:10,completedAt:'2026-10-12T12:00:00.000Z'}));
assert.equal(t.normalize({version:1,history}).history.length,12);

// Search matches the definition/example, respects topics and safely handles regex/HTML characters.
const entries=t.glossaryEntries();
assert.equal(entries.length,26);
assert(t.filterEntries(entries,'same seeds','Evidence').some(e=>e.term==='Matched seed'));
assert.equal(t.filterEntries(entries,'same seeds','Workspace').length,0);
assert(t.filterEntries(entries,'0.95','Learning').length>0);
for(const query of ['[','.*','Q(keep)','<script>'])assert.doesNotThrow(()=>t.highlight('Q(keep) [x] .* <script>',query));
assert.equal(t.highlight('<script>','<script>'),'<mark>&lt;script&gt;</mark>');
assert.equal(t.highlight('anything','['),'anything');
const original=sandbox.window.STORY.glossary;
sandbox.window.STORY.glossary=[{term:'<img src=x onerror=alert(1)>',definition:'<script>alert(1)</script>'}];
const markup=app.render('glossary');assert(!markup.includes('<img src=x'));assert(!markup.includes('<script>alert'));assert(markup.includes('&lt;img'));
sandbox.window.STORY.glossary=original;
console.log('Learning tools passed: submission, validation, answer locking, account isolation, attempt finalization/retry/history, glossary search and safe highlighting.');
