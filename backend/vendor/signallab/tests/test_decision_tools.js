'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const context={window:{}};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../static/decision-tools.js'),'utf8'),context);
const {tick,update,presets}=context.window.DecisionTools._test;
test('minimum green blocks switching without charging a switch cost',()=>{
 const r=tick(presets.blocked);
 assert.equal(r.blocked,true);assert.equal(r.phase,0);assert.equal(r.timer,3);
 assert.equal(r.ns,4);assert.equal(r.ew,4);assert.equal(r.reward,-8);
});
test('accepted switch discharges the new green then adds arrivals',()=>{
 const r=tick(presets.accepted);
 assert.equal(r.switched,true);assert.equal(r.phase,1);assert.equal(r.timer,1);
 assert.equal(r.ns,6);assert.equal(r.ew,2);assert.equal(r.reward,-9);
});
test('empty queues cannot discharge vehicles that arrive later in the tick',()=>{
 const r=tick(presets.empty);assert.equal(r.departures,0);assert.equal(r.ns,1);assert.equal(r.reward,-5);
});
test('Bellman arithmetic and zero learning rate remain exact',()=>{
 const r=update({q:-4,reward:-9,next:-3,alpha:.1,gamma:.95});
 assert.ok(Math.abs(r.updated-(-4.785))<1e-12);
 assert.equal(update({q:-4,reward:9,next:3,alpha:0,gamma:1}).updated,-4);
});
test('invalid and overflowing numerical inputs are rejected',()=>{
 for(const ns of [-1,1.5,'',Infinity,Number.MAX_SAFE_INTEGER]) assert.throws(()=>tick({...presets.blocked,ns}));
 assert.throws(()=>update({q:0,reward:1,next:1,alpha:1.1,gamma:.9}));
 assert.throws(()=>update({q:-1e308,reward:1e308,next:1e308,alpha:1,gamma:1}));
});
