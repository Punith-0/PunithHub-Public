'use strict';
// Dependency-free DOM contract tests. Run: node --test tests/test_portal.js
// Browser layout and real backend authorization are verified separately.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '..', 'static', 'portal.js'), 'utf8');
const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const deferred = () => { let resolve, reject; const promise = new Promise((yes, no) => { resolve = yes; reject = no; }); return { promise, resolve, reject }; };
const flush = async () => { await new Promise(resolve => setImmediate(resolve)); };
class Node {
  constructor() { this.innerHTML = ''; this.listeners = {}; this.isConnected = true; this.disabled = false; this.dataset = {}; this.value = ''; this.hidden = true; this.classList = { add() {} }; }
  addEventListener(type, fn) { (this.listeners[type] ||= new Set()).add(fn); }
  async emit(type, event) { await Promise.all([...(this.listeners[type] || [])].map(fn => fn(event))); }
  scrollIntoView() {}
}
class Form extends Node {
  constructor(id, values = {}, dataset = {}) { super(); this.id = id; this.values = values; this.dataset = dataset; this.inputs = []; this.elements = Object.fromEntries(Object.entries(values).map(([key, value]) => [key, { value, checked: value === true }])); }
  querySelector() { return new Node(); }
  querySelectorAll(selector) { return selector.includes(':checked') ? this.inputs.filter(input => input.checked) : this.inputs; }
}
function setup({ role = 'admin', permissions, status = 'active', userFields = {}, responder } = {}) {
  const user = { id: 1, name: 'Punith <Test>', email: role === 'admin' ? 'info.punith@gmail.com' : 'learner@example.test', role, status, institution: '', department: '', identifier: '', semester: '', phone: '', permissions: permissions || ['run_experiments', 'join_classes', 'manage_classes', 'review_submissions'], ...userFields };
  const S = { page: 'profile', auth: { authenticated: true, user, verified_with: 'email', mode: 'demo', settings: { app_name: 'SignalLab', default_theme: 'garden' } } };
  const nodes = new Map([['#portal-root', new Node()], ['#portal-user-list', new Node()], ['#portal-user-editor', new Node()], ['#portal-admin-content', new Node()], ['#portal-review-panel', new Node()], ['#portal-message', new Node()]]);
  const calls = [], notices = [], navigations = [];
  let identityRefreshes = 0, settingsRefreshes = 0;
  const defaultClass = { id: 2, name: 'Class <A>', owner_name: 'Faculty', owner_id: role === 'admin' ? 1 : 9, is_manager: role === 'admin', code: role === 'admin' ? 'ABC123' : null, member_count: 3, archived: false };
  const replies = {
    '/projects/signallab/app/api/me': { user },
    '/projects/signallab/app/api/classes': { classes: [defaultClass] },
    '/projects/signallab/app/api/classes/2': { class: defaultClass, members: [], assignments: [{ id: 3, title: 'Compare <signals>', instructions: 'Observe & explain.', due_at: null, submission: null }], announcements: [] },
    '/projects/signallab/app/api/runs': { runs: [{ id: 7, seed: 42, p_ns: .4, p_ew: .2 }] },
    '/projects/signallab/app/api/admin/overview': { stats: { users: 2, pending_faculty: 1, classes: 1, runs: 2 } },
    '/projects/signallab/app/api/admin/users': { users: [user, { id: 2, name: 'New Faculty', email: 'faculty@example.test', role: 'faculty', status: 'pending', permissions: ['join_classes'] }], permissions: ['join_classes', 'manage_classes'], role_defaults: { student: ['join_classes'], faculty: ['join_classes', 'manage_classes'] } },
    '/projects/signallab/app/api/admin/settings': { settings: S.auth.settings },
    '/projects/signallab/app/api/admin/audit': { events: [] },
    '/projects/signallab/app/api/assignments/3/submissions': { submissions: [] }
  };
  const context = {
    window: { refreshIdentity() { identityRefreshes++; }, applySiteSettings() { settingsRefreshes++; }, logoLoader: label => `<div class="signal-loader">${escape(label)}</div>`, Appearance: { themes: ['garden', 'midnight', 'indigo', 'sunset', 'terminal'] } },
    S, $: selector => nodes.get(selector) || null, $$: selector => selector === '[data-run-picker]' ? [...nodes.values()].filter(n => n.isRunPicker) : [], esc: escape,
    api: async (url, options = {}) => { calls.push({ url, options, body: options.body ? JSON.parse(options.body) : null }); const result = responder ? await responder(url, options, { replies, user, S }) : undefined; if (result !== undefined) return result; if (url in replies) return replies[url]; throw new Error('Unexpected request: ' + url); },
    toast: (text, error) => notices.push({ text, error }), navigate: target => { S.page = target; navigations.push(target); },
    innerWidth: 1400, navigator: { clipboard: { writeText: async () => {} } }, HTMLFormElement: Form,
    FormData: class { constructor(form) { this.form = form; } [Symbol.iterator]() { return Object.entries(this.form.values)[Symbol.iterator](); } },
    Date, WeakSet, Promise, console, encodeURIComponent
  };
  vm.createContext(context); vm.runInContext(source, context);
  const root = nodes.get('#portal-root');
  return {
    context, S, user, nodes, root, calls, notices, navigations, replies,
    identityRefreshes: () => identityRefreshes, settingsRefreshes: () => settingsRefreshes,
    async open(page) { S.page = page; root.innerHTML = context.window.Portal.render(page); await context.window.Portal.bind(page); },
    async click(dataset) { const button = new Node(); button.dataset = dataset; await root.emit('click', { target: { closest: () => button } }); return button; },
    async submit(form) { nodes.set('#' + form.id, form); const button = new Node(); await root.emit('submit', { target: form, submitter: button, preventDefault() {} }); return button; },
    async change(target) { await root.emit('change', { target }); }
  };
}

test('profile uses the logged-in name, verified delivery and escaped text', async () => {
  const h = setup(); await h.open('profile');
  assert.match(h.root.innerHTML, /Punith &lt;Test&gt;/);
  assert.doesNotMatch(h.root.innerHTML, /Punith <Test>/);
  assert.match(h.root.innerHTML, /signed in with an email one-time code/);
  assert.match(h.root.innerHTML, /maxlength="80" autocomplete="name"/);
  assert.equal(h.identityRefreshes(), 1);
});

test('profile PATCH only changes edited fields, preserving empty migrated details', async () => {
  const h = setup({ responder: (url, options, { user }) => url === '/projects/signallab/app/api/me' && options.method === 'PATCH' ? { user: { ...user, ...JSON.parse(options.body) } } : undefined });
  await h.open('profile');
  await h.submit(new Form('portal-profile-form', { name: 'Punith New', institution: '', department: '', identifier: '', semester: '', phone: '' }));
  const patch = h.calls.find(call => call.options.method === 'PATCH');
  assert.deepEqual(patch.body, { name: 'Punith New' });
  assert.equal(h.S.auth.user.name, 'Punith New');
  assert.equal(h.identityRefreshes(), 2);
  assert.match(h.root.innerHTML, /Punith New/);
});

test('rebinding a portal root does not double-submit event handlers', async () => {
  const h = setup(); await h.open('profile'); await h.context.window.Portal.bind('profile');
  assert.equal(h.root.listeners.submit.size, 1);
  assert.equal(h.root.listeners.click.size, 1);
});

test('student sees server member count without fake roster and reviewed work is locked', async () => {
  const h = setup({ role: 'student', permissions: ['join_classes'] });
  h.replies['/projects/signallab/app/api/classes/2'].assignments[0].submission = { text: '<script>bad()</script>', score: 92, feedback: 'Useful evidence.', submitted_at: '2026-10-12T10:00:00Z', reviewed_at: '2026-10-12T11:00:00Z', run_id: 7 };
  await h.open('classroom');
  assert.match(h.root.innerHTML, /3 members/);
  assert.match(h.root.innerHTML, /roster is visible to classroom faculty/);
  assert.match(h.root.innerHTML, /reviewed and is locked/);
  assert.doesNotMatch(h.root.innerHTML, /data-submit-assignment=/);
  assert.match(h.root.innerHTML, /&lt;script&gt;bad\(\)&lt;\/script&gt;/);
  assert.doesNotMatch(h.root.innerHTML, /INVITE CODE/);
});

test('permission-revoked faculty retains class view without publishing controls', async () => {
  const h = setup({ role: 'faculty', permissions: ['review_submissions'] });
  h.replies['/projects/signallab/app/api/classes/2'].class.is_manager = true;
  await h.open('classroom');
  assert.doesNotMatch(h.root.innerHTML, /id="portal-assignment-form"/);
  assert.doesNotMatch(h.root.innerHTML, /id="portal-announcement-form"/);
  assert.match(h.root.innerHTML, /data-review-assignment="3"/);
});

test('admin can approve faculty and save explicit permission overrides', async () => {
  const h = setup({ responder: (url, options) => options.method === 'PATCH' && url === '/projects/signallab/app/api/admin/users/2' ? { user: {} } : undefined });
  await h.open('admin'); await h.click({ userId: '2' });
  assert.doesNotMatch(h.nodes.get('#portal-user-editor').innerHTML, /<option value="admin"/);
  const form = new Form('portal-user-form', { role: 'faculty', status: 'active' }, { user: '2' });
  form.inputs = [{ value: 'join_classes', checked: true }, { value: 'manage_classes', checked: false }];
  await h.submit(form);
  const patch = h.calls.find(call => call.url === '/projects/signallab/app/api/admin/users/2');
  assert.deepEqual(patch.body, { role: 'faculty', status: 'active', permissions: ['join_classes'] });
  assert.ok(h.calls.filter(call => call.url === '/projects/signallab/app/api/admin/users').length >= 2);
});

test('owner controls are protected and role defaults serialize as null', async () => {
  const h = setup({ responder: (url, options) => options.method === 'PATCH' ? { user: {} } : undefined });
  await h.open('admin'); await h.click({ userId: '1' });
  assert.match(h.nodes.get('#portal-user-editor').innerHTML, /owner’s administrator access is protected/);
  assert.doesNotMatch(h.nodes.get('#portal-user-editor').innerHTML, /name="role"|data-revoke-user=/);
  const form = new Form('portal-user-form', { role: 'student', status: 'active' }, { user: '2', useDefaults: 'true' });
  await h.submit(form);
  assert.equal(h.calls.find(call => call.url === '/projects/signallab/app/api/admin/users/2').body.permissions, null);
});

test('settings submit actual booleans and Appearance theme IDs', async () => {
  const h = setup({ responder: (url, options) => options.method === 'PATCH' ? { settings: JSON.parse(options.body) } : undefined });
  await h.open('admin'); await h.click({ adminTab: 'settings' });
  assert.match(h.root.innerHTML, /value="midnight"/);
  assert.doesNotMatch(h.root.innerHTML, /value="dark"/);
  const form = new Form('portal-settings-form', { app_name: 'Our lab', institution: 'College', default_theme: 'midnight', registration_enabled: true, faculty_approval: false, jokes_enabled: false });
  await h.submit(form);
  const payload = h.calls.find(call => call.options.method === 'PATCH').body;
  assert.equal(payload.registration_enabled, true); assert.equal(payload.faculty_approval, false); assert.equal(payload.jokes_enabled, false);
  assert.equal(h.settingsRefreshes(), 1);
});

test('late class detail response cannot overwrite a newer selected classroom', async () => {
  const pending = deferred();
  const h = setup({ responder: (url) => url === '/projects/signallab/app/api/classes/2' ? pending.promise : undefined });
  const classB = { ...h.replies['/projects/signallab/app/api/classes/2'].class, id: 4, name: 'Latest class B' };
  h.replies['/projects/signallab/app/api/classes'].classes.push(classB);
  h.replies['/projects/signallab/app/api/classes/4'] = { class: classB, assignments: [], members: [], announcements: [] };
  const first = h.open('classroom'); await flush();
  await h.click({ class: '4' });
  pending.resolve(h.replies['/projects/signallab/app/api/classes/2']); await first;
  assert.match(h.root.innerHTML, /<h2>Latest class B<\/h2>/);
  assert.doesNotMatch(h.root.innerHTML, /<h2>Class &lt;A&gt;<\/h2>/);
});

test('late profile response and stale error cannot repaint a different page', async () => {
  const pending = deferred();
  const h = setup({ responder: url => url === '/projects/signallab/app/api/me' ? pending.promise : undefined });
  const opening = h.open('profile'); await flush();
  await h.open('admin'); const html = h.root.innerHTML;
  pending.reject(new Error('Old request failed')); await opening;
  assert.equal(h.root.innerHTML, html);
  assert.equal(h.notices.length, 0);
});

test('submission serializes selected run as number and null when removed', async () => {
  const h = setup({ role: 'student', permissions: ['join_classes'], responder: (url, options) => url.endsWith('/submit') ? { submission: {} } : undefined });
  await h.open('classroom');
  await h.submit(new Form('', { text: 'Queues improved.', run_id: '7' }, { submitAssignment: '3' }));
  await h.submit(new Form('', { text: 'No attachment.', run_id: '' }, { submitAssignment: '3' }));
  const posts = h.calls.filter(call => call.url.endsWith('/submit'));
  assert.equal(posts[0].body.run_id, 7); assert.equal(posts[1].body.run_id, null);
});

test('closing review cancels an in-flight review render', async () => {
  const pending = deferred();
  const h = setup({ responder: url => url.endsWith('/submissions') ? pending.promise : undefined });
  await h.open('classroom'); const opening = h.click({ reviewAssignment: '3' }); await flush();
  await h.click({ portal: 'close-reviews' }); pending.resolve({ submissions: [] }); await opening;
  assert.equal(h.nodes.get('#portal-review-panel').innerHTML, '');
});

test('pending profiles never show tools as allowed', async () => {
  const h = setup({ role: 'faculty', status: 'pending' }); await h.open('profile');
  assert.match(h.root.innerHTML, />pending</);
  assert.doesNotMatch(h.root.innerHTML, /portal-permission granted/);
});

test('classroom settings archive reversibly with a boolean and retain old work', async () => {
  const h = setup({ responder: (url, options) => url === '/projects/signallab/app/api/classes/2' && options.method === 'PATCH' ? { class: {} } : undefined });
  await h.open('classroom');
  assert.match(h.root.innerHTML, /id="portal-class-settings"/);
  const form = new Form('portal-class-settings', { name: 'Signals 101', description: 'Our experiments.', archived: true }, { classId: '2' });
  await h.submit(form);
  assert.deepEqual(h.calls.find(c => c.options.method === 'PATCH').body, { name: 'Signals 101', description: 'Our experiments.', archived: true });
  h.replies['/projects/signallab/app/api/classes/2'].class.archived = true;
  await h.open('classroom');
  assert.doesNotMatch(h.root.innerHTML, /id="portal-assignment-form"|id="portal-announcement-form"|data-portal="copy-code"/);
  assert.match(h.root.innerHTML, /Compare &lt;signals&gt;/);
  assert.match(h.root.innerHTML, /name="archived" checked/);
});
