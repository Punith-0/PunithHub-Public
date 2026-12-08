// Browserless contract regressions. Run: node tests/test_frontend.js
// DOM/canvas doubles verify data rendering, not visual appearance or browser layout.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const elements = new Map();
const paintedText = [];
const requests = [], portalCalls = [];
const listeners = new Map();
const addListener = (type, callback) => {
  if (!listeners.has(type)) listeners.set(type, []);
  listeners.get(type).push(callback);
};
const drawing = new Proxy({
  fillText(text, x, y) { paintedText.push({ text: String(text), x, y }); },
  measureText() { return { width: 20 }; }
}, {
  get(target, key) { return target[key] || (() => {}); },
  set(target, key, value) { target[key] = value; return true; }
});
function element(key) {
  if (!elements.has(key)) elements.set(key, {
    textContent: '', innerHTML: '', hidden: false, disabled: false, style: {}, dataset: {}, value: '',
    firstChild: { textContent: '' },
    classList: { toggle() {}, add() {}, remove() {} },
    addEventListener() {}, setAttribute(name, value) { this[name] = value; }, append() {}, focus() {}, remove() {},
    replaceWith() {}, scrollIntoView() {},
    click() { if (!this.disabled && this.onclick) return this.onclick({ currentTarget: this }); },
    querySelector(selector) { return element(`${key} ${selector}`); },
    get selectedOptions() { return [this.querySelector(`[value="${this.value}"]`)]; },
    getBoundingClientRect() { return { width: 800, height: 300 }; },
    getContext() { return drawing; }
  });
  return elements.get(key);
}
const sandbox = {
  console, performance: { now: () => 0 }, devicePixelRatio: 1,
  document: { querySelector: element, querySelectorAll: () => [], getElementById: id => element('#' + id),
    addEventListener: addListener, createElement: element, documentElement: element('html'),
    body: element('body'), readyState: 'loading' },
  addEventListener: addListener, dispatchEvent(event) { for (const callback of listeners.get(event.type) || []) callback(event); }, scrollTo() {},
  history: { replaceState() {} }, location: { hash: '' },
  setTimeout() {}, clearTimeout() {}, requestAnimationFrame() {},
  matchMedia: () => ({ matches: false, addEventListener() {} }),
  getComputedStyle: () => ({ getPropertyValue: () => '#edf0e7' }),
  localStorage: { getItem: () => null, setItem() {} },
  CustomEvent: class { constructor(type, options) { this.type = type; this.detail = options?.detail; } },
  FormData: class { constructor(form) { this.form = form; } [Symbol.iterator]() { return Object.entries(this.form.fields)[Symbol.iterator](); } },
  Portal: { render: page => `<section>${page}</section>`, bind: page => portalCalls.push(page) },
  LearningTools: { render: page => `<section>${page}</section>`, bind() {} },
  responder: async path => path === '/projects/signallab/app/api/auth/status' ? {
    authenticated: false, mode: 'demo', demo_available: true, mail_configured: false,
    settings: { app_name: 'SignalLab', default_theme: 'garden', jokes_enabled: true, registration_enabled: true }
  } : {},
  fetch: async (path, options = {}) => {
    requests.push({ path, options, body: options.body ? JSON.parse(options.body) : null });
    const data = await sandbox.responder(path, options);
    return { ok: true, status: 200, json: async () => data };
  }
};
sandbox.window = sandbox;
element('#otp-delivery').value = 'demo';
vm.createContext(sandbox);
for (const name of ['story.js', 'themes.js', 'app.js']) {
  vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'static', name), 'utf8'), sandbox);
}
const evaluate = code => vm.runInContext(code, sandbox);

async function main() {
  // Let the startup authentication promise settle before setting test fixtures.
  await new Promise(resolve => setImmediate(resolve));
  assert.doesNotMatch(element('#login-message').textContent, /Could not load/);
  assert.equal(element('html').dataset.theme, 'arcade', 'real theme module initializes with the app');
  assert.equal(element('#send-code').disabled, false);
  assert.equal(element('#otp-delivery [value="email"]').disabled, true);
  evaluate('const originalApi = api;');
  const metrics = { avg_queue: 0, avg_queue_std: 0, max_queue: 0, max_queue_std: 0,
    return: 0, return_std: 0, switches: 0, switches_std: 0 };
  const summary = { fixed: metrics, adaptive: metrics, improvement_pct: null };
  const frame = { t: 1, q_ns: 0, q_ew: 0, phase: 0, t_in_phase: 1, reward: 0,
    departures: 0, switched: false, switch_blocked: false };
  sandbox.fixture = {
    comparison: { ...summary, summary, p_ns: 0, p_ew: 0, episodes: 50 },
    sim: { summary, seed: 0, p_ns: 0, p_ew: 0, fixed: [frame], adaptive: [frame] },
    runs: { runs: [{ id: 1, created_at: '2026-01-01T00:00:00+00:00', seed: 0,
      p_ns: 0, p_ew: 0, improvement_pct: null, summary }] },
    database: { tables: ['users', 'otp_challenges', 'auth_requests', 'sessions', 'runs']
      .map(name => ({ name, count: 1, description: `${name} records` })) }
  };
  sandbox.fixture.bootstrap = { comparison: sandbox.fixture.comparison, training: { returns: [] },
    qtable: Array.from({ length: 5 }, () => Array.from({ length: 5 }, () => [[0, 0], [0, 0]])), sources: [] };
  evaluate('S.comparison=fixture.comparison;S.sim=fixture.sim;S.step=0;');
  const resultHTML = evaluate('results()');
  assert.match(resultHTML, /N\/A/);
  assert.match(resultHTML, /percentage undefined/);
  assert.doesNotMatch(resultHTML, /0\.0.*?%.*?lower/s);

  evaluate("S.page='lab';updateLab();");
  assert.match(element('#lab-summary').textContent, /N\/A · zero baseline/);
  assert.doesNotMatch(element('#lab-summary').textContent, /0\.0% lower/);

  evaluate("S.page='journal';api=async url=>url==='/projects/signallab/app/api/runs'?fixture.runs:fixture.database;");
  await evaluate('loadJournal()');
  assert.match(element('#journal-content').innerHTML, /N\/A · zero baseline/);
  assert.doesNotMatch(element('#journal-content').innerHTML, /0\.0% lower/);
  assert.match(element('#db-counts').innerHTML, />runs<strong>/);
  assert.doesNotMatch(element('#db-counts').innerHTML, /auth_requests/);
  assert.equal(evaluate('queueChange(25)'), '25.0% lower');
  assert.equal(evaluate('queueChange(-25)'), '25.0% higher');

  paintedText.length = 0;
  evaluate("lineChart(document.querySelector('#queue-chart'),[[0,1,2]],['#000'],200,'step');");
  const axis = paintedText.find(item => item.text === 'step');
  const xTicks = paintedText.filter(item => /^\d+$/.test(item.text) && item.y > 250);
  assert.ok(axis && xTicks.length >= 4, 'chart must have both axis caption and x ticks');
  assert.ok(xTicks.every(tick => Math.abs(tick.y - axis.y) >= 12), 'caption must not overlap x tick row');

  // Exercise the real role-aware page inventory and identity header.
  evaluate("S.auth={authenticated:true,verified_with:'email',user:{id:7,name:'Asha Rao',role:'admin',status:'active',permissions:[]},settings:{}};refreshIdentity();");
  assert.equal(element('#header-name').textContent, 'Asha Rao');
  assert.equal(element('#header-avatar').textContent, 'AR');
  assert.equal(evaluate("pages().some(p=>p.id==='admin')"), true);
  assert.equal(evaluate('pages().length'), 14);
  evaluate("S.auth.user.role='student';S.auth.user.permissions=['view_code'];renderNavigation();");
  assert.doesNotMatch(element('#navigation').innerHTML, /data-page="admin"/);
  assert.match(element('#navigation').innerHTML, /data-page="code"/);
  evaluate("S.auth.user.permissions=[];renderNavigation();enforceControls();");
  assert.doesNotMatch(element('#navigation').innerHTML, /data-page="code"/);
  for (const id of ['run-sim', 'evaluate', 'retrain', 'export-runs']) assert.equal(element('#' + id).disabled, true);
  evaluate("S.auth.user.status='pending';renderNavigation();");
  assert.equal(evaluate("pages().map(p=>p.id).join(',')"), 'profile');

  // Submit the installed signup handler, using names from the actual form markup.
  evaluate("api=originalApi;S.csrf='csrf-test';chooseAuth('signup');");
  const index = fs.readFileSync(path.join(__dirname, '..', 'static', 'index.html'), 'utf8');
  const signupMarkup = index.match(/<form id="signup-form"[\s\S]*?<\/form>/)[0];
  const names = [...signupMarkup.matchAll(/\bname="([^"]+)"/g)].map(match => match[1]);
  const signupFields = { name: 'Riya Rao', email: 'riya@example.test', institution: 'Demo College',
    department: 'CSE', requested_role: 'faculty', identifier: 'FAC-07', semester: '', phone: '' };
  assert.deepEqual([...names].sort(), Object.keys(signupFields).sort());
  assert.doesNotMatch(signupMarkup, /value="admin"/);
  element('#signup-form').fields = Object.fromEntries(names.map(name => [name, signupFields[name]]));
  element('#otp-delivery').value = 'email';
  evaluate('S.auth.mail_configured=true;renderAuthMode();');
  assert.equal(element('#otp-delivery [value="email"]').disabled, false);
  sandbox.responder = async path => path === '/projects/signallab/app/api/auth/signup' ? {
    challenge_id: 'signup-test-challenge', mode: 'smtp', delivery: 'email', message: 'A code was sent.'
  } : {};
  requests.length = 0;
  await element('#signup-form').onsubmit({ preventDefault() {}, currentTarget: element('#signup-form') });
  assert.equal(requests[0].path, '/projects/signallab/app/api/auth/signup');
  assert.deepEqual(requests[0].body, { ...signupFields, delivery: 'email' });
  assert.equal(requests[0].options.headers['X-CSRF-Token'], 'csrf-test');
  assert.equal(element('#otp-form').hidden, false);
  assert.match(element('#otp-destination').textContent, /Check the inbox for riya@example.test/);
  assert.equal(element('#signup-form button[type="submit"]').disabled, false);

  // Verify response enters the approval gate without fetching restricted model data.
  const pendingUser = { ...signupFields, id: 9, role: 'faculty', status: 'pending', permissions: [] };
  sandbox.responder = async path => {
    assert.equal(path, '/projects/signallab/app/api/auth/verify', 'pending users should not trigger bootstrap or experiment requests');
    return { authenticated: true, user: pendingUser, csrf_token: 'verified-csrf', verified_with: 'email', settings: {} };
  };
  element('#otp').value = '123456';
  requests.length = 0;
  await element('#otp-form').onsubmit({ preventDefault() {}, currentTarget: element('#otp-form') });
  assert.deepEqual(requests[0].body, { email: 'riya@example.test', challenge_id: 'signup-test-challenge', code: '123456' });
  assert.equal(evaluate('S.csrf'), 'verified-csrf');
  assert.equal(element('#header-name').textContent, 'Riya Rao');
  assert.match(element('#main').innerHTML, /waiting for approval/);
  assert.equal(portalCalls.at(-1), 'profile');
  assert.equal(element('#presentation-toggle').disabled, true);

  // Fresh accounts receive a read-only preview; opening the app never creates a run.
  evaluate("S.auth.user.status='active';S.auth.user.role='student';S.auth.user.permissions=[];");
  sandbox.responder = async path => {
    if (path === '/projects/signallab/app/api/bootstrap') return sandbox.fixture.bootstrap;
    if (path === '/projects/signallab/app/api/runs') return { runs: [] };
    if (path === '/projects/signallab/app/api/preview') return sandbox.fixture.sim;
    throw new Error('Unexpected initialization request: ' + path);
  };
  requests.length = 0;
  await evaluate('enterApp()');
  assert.deepEqual(requests.map(request => request.path), ['/projects/signallab/app/api/bootstrap', '/projects/signallab/app/api/runs', '/projects/signallab/app/api/preview']);
  assert.equal(evaluate('S.page'), 'overview');
  assert.equal(element('#login').hidden, true);

  // Presenter elapsed time remains open-ended and chapter progress follows position.
  evaluate("S.present=true;S.timerRunning=true;S.elapsed=599.5;S.lastTick=0;S.page='learning';");
  element('#app').hidden = true;
  await evaluate('animate(2000)');
  assert.equal(evaluate('S.elapsed'), 601.5);
  assert.equal(evaluate('S.present'), true);
  assert.equal(element('#presentation-clock').textContent, '10:01');
  evaluate('S.elapsed=3601;updateClock();');
  assert.equal(element('#presentation-clock').textContent, '60:01');
  evaluate('changeChapter(1);');
  assert.equal(evaluate('S.page'), 'results', 'presenter must skip code when view_code permission is absent');
  assert.equal(element('#presentation-progress').style.width, '66.66666666666666%');

  console.log('Frontend regressions passed: real theme startup, role-aware navigation, signup/verification wiring, approval gate, readonly preview, open-ended presenter, null metrics and chart spacing.');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
