'use strict';
/* Classroom, account and administration views. All access is enforced by the API. */
window.Portal = (() => {
  const state = { page: '', epoch: 0, identity: null, classRequest: 0, adminRequest: 0, reviewRequest: 0, auditRequest: 0, classId: null, classData: null, classes: [], runs: [], adminTab: 'people', admin: null, users: [], permissions: [], roleDefaults: {}, userId: null, query: '', roleFilter: '', statusFilter: '', reviews: null };
  const boundRoots = new WeakSet();
  const permissionsCopy = {
    run_experiments: ['Run experiments', 'Create and save traffic simulation comparisons.'],
    evaluate: ['Evaluate policies', 'Run measured comparisons across shared random seeds.'],
    train_model: ['Train the model', 'Retrain the shared Q-table used by the live lab.'],
    export_data: ['Export data', 'Download permitted experiment data as CSV.'],
    view_code: ['Explore code', 'Read the project code and linked workflow.'],
    join_classes: ['Join classrooms', 'Use an invitation code to join a class.'],
    manage_classes: ['Manage classrooms', 'Create classes, assignments and announcements.'],
    review_submissions: ['Review submissions', 'Read classroom work and add scores and feedback.']
  };
  const roleLabel = r => ({ admin: 'Administrator', faculty: 'Faculty', student: 'Student' }[r] || r || 'Member');
  const user = () => S.auth?.user || {};
  const can = permission => user().status === 'active' && (user().role === 'admin' || (user().permissions || []).includes(permission));
  const safeId = value => encodeURIComponent(String(value));
  const date = value => value ? new Date(value).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short' }) + ' IST' : 'No deadline';
  const initials = name => String(name || 'Member').trim().split(/\s+/).slice(0, 2).map(x => x[0]).join('').toUpperCase();
  const badge = (text, kind = '') => `<span class="portal-badge ${esc(kind)}">${esc(text)}</span>`;
  const field = (name, label, value = '', opts = '') => `<label class="portal-field"><span>${esc(label)}</span><input name="${esc(name)}" value="${esc(value)}" ${opts}></label>`;
  const empty = (title, copy) => `<div class="portal-empty"><span class="portal-empty-orbit" aria-hidden="true">↗</span><h3>${esc(title)}</h3><p>${esc(copy)}</p></div>`;
  const loading = copy => window.logoLoader ? window.logoLoader(copy, true) : `<div class="portal-loading" role="status"><span class="loader" aria-hidden="true"></span><span>${esc(copy)}</span></div>`;
  function header(page) {
    const info = {
      classroom: ['A PLACE TO LEARN TOGETHER', 'Your learning lane.', 'Assignments, experiments and feedback — connected in one classroom.'],
      admin: ['THE CONTROL ROOM', 'A little order. A lot of possibility.', 'Manage people, access and the way your learning space works.'],
      profile: ['YOUR SPACE IN SIGNALLAB', 'Hello, ' + (user().name?.split(' ')[0] || 'there') + '.', 'Keep your details up to date. Your name travels with your classroom work.']
    }[page];
    return `<div class="page-intro portal-intro"><div><span class="eyebrow">${info[0]}</span><h1>${esc(info[1])}</h1><p>${info[2]}</p></div><div class="portal-orbit" aria-hidden="true"><i></i><i></i><i></i><span>${page === 'admin' ? '⌘' : page === 'profile' ? '◎' : '↗'}</span></div></div>`;
  }
  function render(page) {
    return header(page) + `<section id="portal-root" class="portal" aria-label="${esc(page)}">${loading('Opening your ' + page + '…')}</section>`;
  }
  function current(epoch) { return epoch === state.epoch && S.page === state.page && !!$('#portal-root'); }
  function paint(html) { const root = $('#portal-root'); if (root) root.innerHTML = html; }
  function inlineError(message) { const box = $('#portal-message'); if (box) { box.textContent = message; box.hidden = false; box.classList.add('error'); } toast(message, true); }
  async function action(button, work, success) {
    const epoch = state.epoch;
    if (button) button.disabled = true;
    try { await work(() => current(epoch)); if (success && current(epoch)) toast(success); } catch (error) { if (current(epoch)) inlineError(error.message); }
    finally { if (button?.isConnected) button.disabled = false; }
  }
  async function bind(page, options = {}) {
    if (state.identity !== user().id) {
      Object.assign(state, { identity: user().id, classId: null, classData: null, classes: [], runs: [], admin: null, users: [], permissions: [], roleDefaults: {}, userId: null, query: '', roleFilter: '', statusFilter: '', reviews: null, adminTab: 'people' });
    }
    if (['people', 'settings', 'audit'].includes(options.section)) state.adminTab = options.section;
    state.page = page;
    const epoch = ++state.epoch;
    const root = $('#portal-root');
    if (!root) return;
    if (!boundRoots.has(root)) {
      root.addEventListener('click', handleClick);
      root.addEventListener('submit', handleSubmit);
      root.addEventListener('input', handleInput);
      root.addEventListener('change', handleChange);
      boundRoots.add(root);
    }
    try {
      if (page === 'profile') { const data = await api('/projects/signallab/app/api/me'); if (!current(epoch)) return; S.auth.user = data.user; window.refreshIdentity?.(); paint(profileView()); }
      if (page === 'classroom') await loadClasses(epoch);
      if (page === 'admin') {
        if (user().role !== 'admin') { paint(empty('This is the administrator’s control room.', 'Your profile shows which tools your account can access.')); return; }
        await loadAdmin(epoch);
      }
    } catch (error) { if (current(epoch)) paint(`<div class="portal-card portal-error"><h3>We could not open this view.</h3><p>${esc(error.message)}</p><button class="btn" data-portal="retry">Try again</button></div>`); }
  }
  const message = () => '<p id="portal-message" class="portal-message" role="alert" hidden></p>';
  function profileView() {
    const u = user();
    return `<div class="portal-grid portal-profile-grid"><aside class="portal-card portal-profile-card"><div class="portal-avatar large">${esc(initials(u.name))}</div><h2>${esc(u.name)}</h2><p class="portal-email">${esc(u.email)}</p><div class="portal-badges">${badge(roleLabel(u.role))}${badge(u.status || 'active', u.status === 'active' ? 'success' : 'warning')}</div><div class="portal-divider"></div><p>Your account is stored in the local SQLite database. Access changes are managed by your administrator.</p><span class="portal-eyebrow">IDENTITY & ACCESS</span><p>${S.auth.verified_with === 'email' ? 'You signed in with an email one-time code.' : 'Local demo sign-in — no email was sent.'}</p></aside><div class="portal-stack"><form id="portal-profile-form" class="portal-card"><div class="portal-section-head"><div><span class="portal-eyebrow">PERSONAL DETAILS</span><h3>Make yourself at home.</h3></div></div>${message()}<div class="portal-form-grid">${field('name', 'Full name', u.name, 'required maxlength="80" autocomplete="name"')}${field('institution', 'Institution / college', u.institution, 'maxlength="120" autocomplete="organization"')}${field('department', 'Department', u.department, 'maxlength="100"')}${field('identifier', 'Student / faculty ID', u.identifier, 'maxlength="60"')}${field('semester', 'Semester / year', u.semester, 'maxlength="40"')}${field('phone', 'Phone · optional', u.phone, 'type="tel" maxlength="30" autocomplete="tel"')}</div><div class="portal-form-footer"><small>Email and role are managed separately from your profile.</small><button class="btn primary" type="submit">Save my details ↗</button></div></form><section class="portal-card"><span class="portal-eyebrow">WHAT YOU CAN DO</span><h3>Your access, explained.</h3><div class="portal-permission-list">${Object.entries(permissionsCopy).map(([key, [label, copy]]) => `<div class="portal-permission ${can(key) ? 'granted' : ''}"><span class="portal-check" aria-hidden="true">${can(key) ? '✓' : '−'}</span><div><strong>${label}</strong><p>${copy}</p></div><small>${can(key) ? 'Allowed' : 'Restricted'}</small></div>`).join('')}</div></section></div></div>`;
  }
  async function loadClasses(epoch = state.epoch) {
    if (state.page !== 'classroom' || S.page !== 'classroom') return;
    const request = ++state.classRequest, selectedId = state.classId;
    state.reviewRequest++;
    const valid = () => current(epoch) && request === state.classRequest;
    const data = await api('/projects/signallab/app/api/classes');
    if (!valid()) return;
    const classes = data.classes || [];
    const classId = classes.find(c => String(c.id) === String(selectedId))?.id ?? classes[0]?.id ?? null;
    const [detail, saved] = await Promise.all([classId != null ? api('/projects/signallab/app/api/classes/' + safeId(classId)) : Promise.resolve(null), api('/projects/signallab/app/api/runs').catch(() => ({ runs: [] }))]);
    if (!valid()) return;
    Object.assign(state, { classes, classId, classData: detail, runs: saved.runs || [] });
    state.reviews = null;
    paint(classroomView());
  }
  function classManager() {
    const c = state.classData?.class || {};
    return user().role === 'admin' || c.is_manager === true || (can('manage_classes') && String(c.owner_id ?? c.faculty_id ?? c.created_by) === String(user().id));
  }
  function classroomView() {
    return `${message()}<div class="portal-grid portal-class-grid"><aside class="portal-stack"><section class="portal-card"><div class="portal-section-head"><h3>Your classrooms</h3>${badge(state.classes.length)}</div><div class="portal-class-list">${state.classes.map((c, i) => `<button class="portal-class-item ${String(c.id) === String(state.classId) ? 'selected' : ''}" data-class="${esc(c.id)}"><span class="portal-class-icon">${String(i + 1).padStart(2, '0')}</span><span><strong>${esc(c.name)}</strong><small>${esc(c.owner_name || c.faculty_name || 'Traffic learning studio')}</small></span><span aria-hidden="true">↗</span></button>`).join('') || '<p class="portal-muted">Your classes will appear here.</p>'}</div></section>${can('join_classes') ? `<form id="portal-join-form" class="portal-card"><span class="portal-eyebrow">HAVE AN INVITATION?</span><h3>Join your classroom.</h3>${field('code', 'Class code', '', 'required maxlength="20" autocomplete="off" placeholder="Enter the shared code"')}<button class="btn primary portal-full" type="submit">Join classroom ↗</button><small class="portal-helper">Ask your faculty member for their class code.</small></form>` : ''}${can('manage_classes') ? `<details class="portal-card portal-disclosure"><summary>Create a classroom <span>＋</span></summary><form id="portal-create-class"><div class="portal-fields">${field('name', 'Class name', '', 'required maxlength="100" placeholder="e.g. Adaptive Systems · CSE 5"')}<label class="portal-field"><span>Description</span><textarea name="description" rows="3" maxlength="1000" placeholder="What will this class explore?"></textarea></label><button class="btn primary" type="submit">Create classroom ↗</button></div></form></details>` : ''}</aside><div class="portal-stack">${state.classData ? classDetailView() : empty('The next green light is yours.', can('manage_classes') ? 'Create your first classroom, share its code and turn a traffic experiment into a conversation.' : 'Join a classroom with the code from your faculty member. Assignments and announcements will appear here.')}<div id="portal-review-panel"></div></div></div>`;
  }
  function classDetailView() {
    const d = state.classData, c = d.class, manager = classManager(), members = d.members || [], assignments = d.assignments || [];
    const emptyRoster = `<p class="portal-muted">${manager ? 'No students have joined yet.' : 'The member roster is visible to classroom faculty and administrators.'}</p>`;
    return `<section class="portal-class-hero"><div><span class="portal-eyebrow">CLASSROOM / ${esc(c.owner_name || c.faculty_name || 'LEARNING STUDIO')}</span><h2>${esc(c.name)}</h2><p>${esc(c.description || 'A shared space to observe, experiment and ask better questions.')}</p></div><div class="portal-class-meta">${badge((c.member_count ?? members.length) + ' members')}${badge(assignments.length + ' assignments')}${manager && !c.archived && (c.code || c.join_code) ? `<button class="portal-code" data-portal="copy-code" data-code="${esc(c.code || c.join_code)}" title="Copy invitation code"><small>INVITE CODE</small><strong>${esc(c.code || c.join_code)}</strong><span>Copy ↗</span></button>` : ''}</div></section>${classSettingsView(c, manager)}${manager && can('manage_classes') && !c.archived ? `<div class="portal-grid portal-compose-grid"><details class="portal-card portal-disclosure"><summary>New assignment <span>＋</span></summary><form id="portal-assignment-form"><div class="portal-fields">${field('title', 'Assignment title', '', 'required maxlength="160" placeholder="Compare rush-hour controllers"')}<label class="portal-field"><span>Instructions</span><textarea name="instructions" rows="4" maxlength="5000" required placeholder="Describe the experiment, observations and evidence to submit."></textarea></label>${field('due_at', 'Due date · optional (your device time)', '', 'type="datetime-local"')}<button class="btn primary" type="submit">Publish assignment ↗</button></div></form></details><details class="portal-card portal-disclosure"><summary>New announcement <span>＋</span></summary><form id="portal-announcement-form"><div class="portal-fields">${field('title', 'Announcement title', '', 'required maxlength="160"')}<label class="portal-field"><span>Message</span><textarea name="body" rows="4" maxlength="4000" required placeholder="Share a reminder or a new idea."></textarea></label><button class="btn primary" type="submit">Post announcement ↗</button></div></form></details></div>` : ''}<section class="portal-card"><div class="portal-section-head"><div><span class="portal-eyebrow">THE WORKSHOP</span><h3>Assignments</h3></div>${badge(assignments.length)}</div>${assignments.length ? `<div class="portal-assignments">${assignments.map(a => assignmentView(a, manager)).join('')}</div>` : empty('Room for your first experiment.', manager ? 'Publish an assignment above. Students can submit their observations and attach a saved run.' : 'Your faculty member has not posted an assignment yet.')}</section><section class="portal-card"><div class="portal-section-head"><h3>Announcements</h3><span class="portal-muted">Class noticeboard</span></div>${(d.announcements || []).length ? `<div class="portal-announcements">${d.announcements.map(a => `<article><div class="portal-inline"><h4>${esc(a.title)}</h4><small>${esc(date(a.created_at))}</small></div><p class="portal-prewrap">${esc(a.body)}</p><small>${esc(a.author_name || a.created_by_name || c.owner_name || 'Class faculty')}</small></article>`).join('')}</div>` : '<p class="portal-muted">All quiet at this signal. Class updates will appear here.</p>'}</section><details class="portal-card portal-disclosure"><summary>People in this classroom <span>${c.member_count ?? members.length}</span></summary><div class="portal-members">${members.map(m => `<div class="portal-member"><span class="portal-avatar">${esc(initials(m.name || m.user_name))}</span><div><strong>${esc(m.name || m.user_name || 'Member')}</strong><small>${esc(m.department || m.identifier || '')}</small></div>${badge(roleLabel(m.role))}</div>`).join('') || emptyRoster}</div></details>`;
  }
  function assignmentView(a, manager) {
    const submission = a.submission, overdue = a.due_at && Date.parse(a.due_at) < Date.now();
    const locked = submission?.reviewed_at != null, archived = state.classData?.class?.archived;
    const editable = can('join_classes') && !locked && !archived;
    const submissionForm = editable ? `<form data-submit-assignment="${esc(a.id)}"><label class="portal-field"><span>${submission ? 'Update your observations' : 'Your observations'}</span><textarea name="text" required rows="4" maxlength="6000" placeholder="What changed? Which controller did better, and why?">${esc(submission?.text || '')}</textarea></label><label class="portal-field"><span>Attach one of your saved experiments · optional</span><select name="run_id" data-run-picker="${esc(submission?.run_id ?? '')}">${runOptions(submission?.run_id)}</select></label><div class="portal-form-footer"><button class="btn small" type="button" data-portal="load-runs">Refresh my experiments</button><button class="btn primary small" type="submit">${submission ? 'Update submission' : 'Submit assignment'} ↗</button></div></form>` : `<p class="portal-helper">${locked ? 'This submission has been reviewed and is locked.' : archived ? 'This classroom is archived. Existing work remains available to read.' : 'Submitting work is not enabled for your account. Contact your administrator.'}</p>`;
    const submitted = submission ? `<div class="portal-submitted"><small>Submitted ${esc(date(submission.updated_at || submission.submitted_at || submission.created_at))}</small><p class="portal-prewrap">${esc(submission.text)}</p>${submission.run_id != null ? badge('Attached experiment #' + submission.run_id) : ''}${submission.score != null || submission.feedback ? `<div class="portal-feedback"><strong>Faculty feedback ${submission.score != null ? '· ' + esc(submission.score) + '/100' : ''}</strong><p class="portal-prewrap">${esc(submission.feedback || 'Your score has been recorded.')}</p></div>` : '<small class="portal-helper">Awaiting faculty review.</small>'}</div>` : '';
    return `<article class="portal-assignment"><div class="portal-inline"><h4>${esc(a.title)}</h4>${manager ? badge((a.submission_count || 0) + ' submissions') : badge(submission ? (submission.score != null ? 'Reviewed' : 'Submitted') : archived ? 'Archived' : overdue ? 'Past due' : 'Open', submission ? 'success' : overdue || archived ? 'warning' : '')}</div><p class="portal-prewrap">${esc(a.instructions)}</p><div class="portal-inline"><small>Due: ${esc(date(a.due_at))}</small>${manager && can('review_submissions') ? `<button class="btn small" data-review-assignment="${esc(a.id)}">Review submissions ↗</button>` : ''}</div>${!manager ? `<details class="portal-submission"><summary>${submission ? 'Your submission & feedback' : editable ? 'Submit your experiment' : 'Submission access'} <span>↗</span></summary>${submitted}${submissionForm}</details>` : ''}</article>`;
  }
  function classSettingsView(c, manager) {
    if (!manager || !can('manage_classes')) return '';
    return `<details class="portal-card portal-disclosure"><summary>Classroom settings ${c.archived ? badge('Archived', 'warning') : '<span>＋</span>'}</summary><form id="portal-class-settings" data-class-id="${esc(c.id)}"><div class="portal-fields">${field('name', 'Classroom name', c.name, 'required maxlength="100"')}<label class="portal-field"><span>Description</span><textarea name="description" rows="3" maxlength="1000">${esc(c.description || '')}</textarea></label><label class="portal-toggle"><span><strong>Archive classroom</strong><small>Keep existing work readable. Pause new joins, assignments, announcements and submissions.</small></span><input type="checkbox" name="archived" ${c.archived ? 'checked' : ''}></label><button type="submit" class="btn primary">Save classroom settings ↗</button></div></form></details>`;
  }
  function runOptions(selected = '') {
    const selectedId = String(selected ?? '');
    const runs = state.runs || [];
    const missing = selectedId && !runs.some(run => String(run.id) === selectedId);
    return '<option value="">No experiment attached</option>' + (missing ? `<option value="${esc(selectedId)}" selected>Previously attached experiment #${esc(selectedId)}</option>` : '') + runs.map(run => `<option value="${esc(run.id)}" ${String(run.id) === selectedId ? 'selected' : ''}>#${esc(run.id)} · seed ${esc(run.seed)} · NS ${esc(run.p_ns)} / EW ${esc(run.p_ew)}</option>`).join('');
  }
  async function loadAdmin(epoch = state.epoch) {
    if (state.page !== 'admin' || S.page !== 'admin') return;
    const request = ++state.adminRequest;
    const [overview, people, settings] = await Promise.all([api('/projects/signallab/app/api/admin/overview'), api('/projects/signallab/app/api/admin/users'), api('/projects/signallab/app/api/admin/settings')]);
    if (!current(epoch) || request !== state.adminRequest) return;
    state.admin = overview; state.users = people.users || []; state.permissions = people.permissions || Object.keys(permissionsCopy); state.roleDefaults = people.role_defaults || {}; S.auth.settings = settings.settings;
    paint(adminView());
    if (state.adminTab === 'audit') await loadAudit();
  }
  function adminView() {
    const stats = state.admin?.stats || {};
    return `${message()}<div class="portal-stats">${[['REGISTERED PEOPLE', stats.users, 'Named accounts in this workspace'], ['AWAITING APPROVAL', stats.pending_faculty, 'Faculty requests to review'], ['ALL CLASSROOMS', stats.classes, 'Spaces for collaborative learning'], ['EXPERIMENTS SAVED', stats.runs, 'Evidence from the traffic lab']].map(([label, value, help], i) => `<div class="portal-stat"><span class="portal-eyebrow">${label}</span><strong>${esc(value || 0)}<span aria-hidden="true">${['◎', '◷', '↗', '∿'][i]}</span></strong><small>${help}</small></div>`).join('')}</div><div class="portal-tabbar" role="tablist" aria-label="Administration sections">${[['people', 'People & permissions'], ['settings', 'Workspace settings'], ['audit', 'Activity log']].map(([id, label]) => `<button role="tab" aria-selected="${state.adminTab === id}" class="${state.adminTab === id ? 'active' : ''}" data-admin-tab="${id}">${label}</button>`).join('')}</div><div id="portal-admin-content">${state.adminTab === 'people' ? peopleView() : state.adminTab === 'settings' ? settingsView() : loading('Loading activity…')}</div>`;
  }
  function filteredUsers() { return state.users.filter(u => (!state.query || [u.name, u.email, u.institution, u.department, u.identifier].some(v => String(v || '').toLowerCase().includes(state.query))) && (!state.roleFilter || u.role === state.roleFilter) && (!state.statusFilter || u.status === state.statusFilter)); }
  function peopleView() {
    return `<section class="portal-card"><span class="portal-eyebrow">SHARED HUB ACCOUNTS</span><h3>One place for access.</h3><p>Administrators and project assignments are managed in the Project Hub. SignalLab uses those permissions automatically.</p><a class="btn primary" href="/admin">Open hub management ↗</a><div class="table-wrap"><table class="journal-table"><thead><tr><th>NAME</th><th>EMAIL</th><th>PROJECT ROLE</th></tr></thead><tbody>${state.users.map(u=>`<tr><td>${esc(u.name||'Not provided')}</td><td>${esc(u.email)}</td><td>${esc(roleLabel(u.role))}</td></tr>`).join('')}</tbody></table></div></section>`;
  }
  function userListView() {
    const list = filteredUsers();
    return `<small class="portal-count">${list.length} of ${state.users.length} accounts</small><div class="portal-user-list">${list.map(u => `<button class="portal-user ${String(state.userId) === String(u.id) ? 'selected' : ''}" data-user-id="${esc(u.id)}"><span class="portal-avatar">${esc(initials(u.name))}</span><span class="portal-user-identity"><strong>${esc(u.name || 'Unnamed account')}</strong><small>${esc(u.email)}</small></span><span class="portal-user-tags">${badge(roleLabel(u.role))}${badge(u.status, u.status === 'active' ? 'success' : 'warning')}</span><span aria-hidden="true">↗</span></button>`).join('') || empty('No accounts match.', 'Try a different search or reset the filters.')}</div>`;
  }
  function userEditorView() {
    const u = state.users.find(x => String(x.id) === String(state.userId));
    if (!u) return `<section class="portal-card portal-selection-hint"><div class="portal-orbit" aria-hidden="true"><i></i><span>◎</span></div><h3>Every person. The right access.</h3><p>Select an account to inspect its details, approve faculty or adjust permissions.</p><div class="portal-role-guide"><strong>Student</strong><p>Explore, run experiments and submit class work.</p><strong>Faculty</strong><p>Create learning spaces and review their students’ work.</p><strong>Administrator</strong><p>Manage the workspace, people and access policies.</p></div></section>`;
    const owner = u.is_owner || u.email?.toLowerCase() === 'info.punith@gmail.com';
    const permissionKeys = state.permissions.map(p => typeof p === 'string' ? p : p.name || p.id).filter(Boolean);
    return `<form id="portal-user-form" data-user="${esc(u.id)}" class="portal-card portal-edit-card"><div class="portal-section-head"><div class="portal-person-heading"><span class="portal-avatar">${esc(initials(u.name))}</span><div><h3>${esc(u.name)}</h3><small>${esc(u.email)}</small></div></div><button type="button" class="btn small" data-portal="close-user" aria-label="Close account editor">×</button></div><dl class="portal-details"><div><dt>Institution</dt><dd>${esc(u.institution || 'Not provided')}</dd></div><div><dt>Department</dt><dd>${esc(u.department || 'Not provided')}</dd></div><div><dt>ID / semester</dt><dd>${esc([u.identifier, u.semester].filter(Boolean).join(' / ') || 'Not provided')}</dd></div><div><dt>Phone</dt><dd>${esc(u.phone || 'Not provided')}</dd></div></dl>${owner ? `<div class="portal-note"><strong>Workspace owner</strong><p>The owner’s administrator access is protected.</p></div>` : `<div class="portal-form-grid"><label class="portal-field"><span>Role</span><select name="role">${['student', 'faculty'].map(role => `<option value="${role}" ${u.role === role ? 'selected' : ''}>${roleLabel(role)}</option>`).join('')}</select></label><label class="portal-field"><span>Account status</span><select name="status">${['active', 'pending', 'suspended'].map(status => `<option value="${status}" ${u.status === status ? 'selected' : ''}>${status[0].toUpperCase() + status.slice(1)}</option>`).join('')}</select></label></div>${u.status === 'pending' ? '<p class="portal-note">Approve this faculty request by choosing <strong>Active</strong> and saving.</p>' : ''}<fieldset class="portal-permission-fieldset"><legend>Tool permissions</legend><p class="portal-helper">These controls grant access to tools; class membership and ownership still apply. Administrators always have all permissions.</p>${permissionKeys.map(key => `<label class="portal-checkbox"><input type="checkbox" name="permission" value="${esc(key)}" ${(u.permissions || []).includes(key) ? 'checked' : ''}><span><strong>${esc(permissionsCopy[key]?.[0] || key)}</strong><small>${esc(permissionsCopy[key]?.[1] || '')}</small></span></label>`).join('')}</fieldset><div class="portal-edit-actions"><button class="btn primary" type="submit">Save access ↗</button><button class="btn small" type="button" data-portal="role-defaults">Use role defaults</button></div><div class="portal-divider"></div><button class="btn small portal-caution" type="button" data-revoke-user="${esc(u.id)}">Sign out this user’s sessions</button><small class="portal-helper">The user can sign in again if their account remains active.</small>`}</form>`;
  }
  function settingsView() {
    const settings=S.auth.settings||{};
    const themes=window.Appearance?.themes||window.SignalThemes?.themes||[];
    const options=Array.isArray(themes)&&themes.length?themes.map(t=>[typeof t==='string'?t:t.id,typeof t==='string'?t:t.name||t.label||t.id]):[['garden','Garden studio'],['midnight','Midnight'],['indigo','Indigo'],['sunset','Sunset'],['terminal','Terminal']];
    if(settings.default_theme&&!options.some(([id])=>id===settings.default_theme))options.push([settings.default_theme,settings.default_theme]);
    return `<form id="portal-settings-form" class="portal-card"><span class="portal-eyebrow">SIGNALLAB PREFERENCES</span><h3>Make the studio yours.</h3><div class="portal-fields">${field('app_name','App title',settings.app_name||'SignalLab','required maxlength="80"')}${field('institution','Institution',settings.institution,'maxlength="120"')}<label class="portal-field"><span>Default appearance</span><select name="default_theme">${options.map(([id,label])=>`<option value="${esc(id)}" ${settings.default_theme===id?'selected':''}>${esc(label)}</option>`).join('')}</select></label><label class="portal-toggle"><span><strong>Bengaluru traffic interludes</strong><small>Show traffic humour with its learning insight.</small></span><input name="jokes_enabled" type="checkbox" ${settings.jokes_enabled!==false?'checked':''}></label><button class="btn primary" type="submit">Save workspace settings ↗</button></div></form><section class="portal-card"><h3>Verification is shared.</h3><p>Email sign-in, project verification, and account permissions are managed by the hub. No separate SignalLab account or email setup is needed.</p><a class="btn" href="/admin">Open hub management ↗</a></section>`;
  }
  async function loadAudit() {
    const epoch = state.epoch, request = ++state.auditRequest, data = await api('/projects/signallab/app/api/admin/audit');
    if (!current(epoch) || state.adminTab !== 'audit' || request !== state.auditRequest) return;
    const events = data.events || [];
    $('#portal-admin-content').innerHTML = `<section class="portal-card"><div class="portal-section-head"><div><span class="portal-eyebrow">ACCOUNTABILITY, BUILT IN</span><h3>Activity log</h3></div><button class="btn small" data-portal="refresh-audit">Refresh ↻</button></div><p class="portal-muted">Recent account, classroom and administration events recorded by the server.</p>${events.length ? `<div class="portal-audit">${events.map(event => `<article><span class="portal-audit-dot" aria-hidden="true"></span><div><strong>${esc(String(event.action || event.event || 'Activity').replace(/[._]/g, ' '))}</strong><p>${esc(event.actor_name || event.actor_email || event.email || (event.actor_id != null ? 'Account #' + event.actor_id : 'System'))}</p>${event.details ? `<small class="portal-prewrap">${esc(typeof event.details === 'object' ? JSON.stringify(event.details) : event.details)}</small>` : ''}</div><time>${esc(date(event.created_at || event.timestamp))}</time></article>`).join('')}</div>` : empty('A fresh start.', 'Administration events will appear as people use the workspace.')}</section>`;
  }
  async function loadReviews(assignmentId) {
    if (state.page !== 'classroom' || S.page !== 'classroom' || assignmentId == null) return;
    const epoch = state.epoch, classId = state.classId, request = ++state.reviewRequest;
    state.reviews = assignmentId;
    const data = await api('/projects/signallab/app/api/assignments/' + safeId(assignmentId) + '/submissions');
    if (!current(epoch) || String(state.classId) !== String(classId) || request !== state.reviewRequest) return;
    const assignment = state.classData?.assignments?.find(a => String(a.id) === String(assignmentId));
    const submissions = data.submissions || [];
    $('#portal-review-panel').innerHTML = `<section class="portal-card"><div class="portal-section-head"><div><span class="portal-eyebrow">FACULTY REVIEW DESK</span><h3>${esc(assignment?.title || 'Assignment submissions')}</h3></div><button class="btn small" data-portal="close-reviews">Close ×</button></div>${submissions.length ? `<div class="portal-reviews">${submissions.map(s => `<article class="portal-review"><div class="portal-inline"><div class="portal-person-heading"><span class="portal-avatar">${esc(initials(s.user_name || s.student_name || s.name))}</span><div><h4>${esc(s.user_name || s.student_name || s.name || 'Student #' + s.user_id)}</h4><small>${esc(s.email || s.user_email || s.student_email || '')}</small></div></div>${badge(s.score != null ? s.score + '/100' : 'Awaiting review', s.score != null ? 'success' : 'warning')}</div><small>Submitted ${esc(date(s.updated_at || s.submitted_at || s.created_at))}</small><p class="portal-prewrap portal-review-text">${esc(s.text)}</p>${s.run_id != null ? `<div class="portal-attachment">${badge('Experiment #' + s.run_id)}<button class="btn small" data-portal-run="${esc(s.run_id)}">Inspect attached experiment ↗</button></div>` : ''}<form data-review-submission="${esc(s.id)}"><div class="portal-form-grid">${field('score', 'Score / 100', s.score ?? '', 'type="number" min="0" max="100" step="1" required')}<label class="portal-field"><span>Feedback</span><textarea name="feedback" rows="3" maxlength="4000" required placeholder="Help them take the next step.">${esc(s.feedback || '')}</textarea></label></div><button class="btn primary small" type="submit">Save review ↗</button></form></article>`).join('')}</div>` : empty('No submissions yet.', 'Student observations and attached runs will appear here.')}</section>`;
    $('#portal-review-panel').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
  async function handleClick(event) {
    const button = event.target.closest('button'); if (!button) return;
    if (button.dataset.class) await action(button, async () => { state.classId = button.dataset.class; await loadClasses(); });
    if (button.dataset.userId) { state.userId = button.dataset.userId; $('#portal-user-list').innerHTML = userListView(); $('#portal-user-editor').innerHTML = userEditorView(); if (innerWidth < 1000) $('#portal-user-editor').scrollIntoView({ behavior: 'smooth', block: 'start' }); }
    if (button.dataset.adminTab) await action(button, async () => { state.adminTab = button.dataset.adminTab; paint(adminView()); if (state.adminTab === 'audit') await loadAudit(); });
    if (button.dataset.reviewAssignment) await action(button, () => loadReviews(button.dataset.reviewAssignment));
    if (button.dataset.revokeUser) await action(button, async valid => { const data = await api('/projects/signallab/app/api/admin/users/' + safeId(button.dataset.revokeUser) + '/revoke', { method: 'POST', body: '{}' }); if (!valid()) return; toast(`${data.revoked ?? ''} session(s) signed out.`); await loadAdmin(); });
    if (button.dataset.portalRun) await action(button, async valid => { const result = await api('/projects/signallab/app/api/runs/' + safeId(button.dataset.portalRun)); if (!valid()) return; S.sim = result; S.step = 0; navigate('lab'); toast('Attached experiment loaded.'); });
    const kind = button.dataset.portal;
    if (kind === 'retry') navigate(state.page);
    if (kind === 'refresh-admin') await action(button, () => loadAdmin());
    if (kind === 'refresh-audit') await action(button, () => loadAudit());
    if (kind === 'close-user') { state.userId = null; $('#portal-user-editor').innerHTML = userEditorView(); $('#portal-user-list').innerHTML = userListView(); }
    if (kind === 'close-reviews') { state.reviews = null; state.reviewRequest++; $('#portal-review-panel').innerHTML = ''; }
    if (kind === 'copy-code') await action(button, async () => { if (!navigator.clipboard?.writeText) throw new Error('Copy is unavailable here. Select the invitation code and copy it manually.'); await navigator.clipboard.writeText(button.dataset.code); }, 'Invitation code copied. Share it with your class.');
    if (kind === 'load-runs') await action(button, async valid => { const data = await api('/projects/signallab/app/api/runs'); if (!valid()) return; state.runs = data.runs || []; $$('[data-run-picker]').forEach(select => { const selected = select.value; select.innerHTML = runOptions(selected); }); toast(state.runs.length ? 'Your saved experiments are ready to attach.' : 'Run and save an experiment in the live lab first.'); });
    if (kind === 'role-defaults') { const form = $('#portal-user-form'), defaults = state.roleDefaults[form.elements.role.value] || []; form.querySelectorAll('[name="permission"]').forEach(input => input.checked = defaults.includes(input.value)); form.dataset.useDefaults = 'true'; toast('Role defaults selected. Save access to apply.'); }
  }
  async function handleSubmit(event) {
    const form = event.target; if (!(form instanceof HTMLFormElement)) return; event.preventDefault();
    const data = Object.fromEntries(new FormData(form)), button = event.submitter || form.querySelector('[type="submit"]');
    const classId = state.classId, reviewId = state.reviews, identity = user().id;
    await action(button, async valid => {
      if (form.id === 'portal-profile-form') {
        const changes = Object.fromEntries(Object.entries(data).filter(([key, value]) => value.trim() !== String(user()[key] || '').trim()));
        if (!Object.keys(changes).length) { toast('Your profile is already up to date.'); return; }
        const result = await api('/projects/signallab/app/api/me', { method: 'PATCH', body: JSON.stringify(changes) });
        if (identity !== user().id || S.auth.authenticated === false) return;
        S.auth.user = result.user; window.refreshIdentity?.();
        if (valid()) { paint(profileView()); toast('Your profile has been updated.'); }
      }
      if (form.id === 'portal-join-form' || form.id === 'portal-create-class') {
        const joining = form.id === 'portal-join-form';
        const result = await api(joining ? '/projects/signallab/app/api/classes/join' : '/projects/signallab/app/api/classes', { method: 'POST', body: JSON.stringify(joining ? { code: data.code.trim() } : data) });
        if (!valid()) return;
        state.classId = result.class?.id; await loadClasses();
        if (valid()) toast(joining ? 'You have joined the classroom.' : 'Classroom created. Share its invitation code.');
      }
      if (form.id === 'portal-assignment-form' || form.id === 'portal-announcement-form') {
        const assignment = form.id === 'portal-assignment-form';
        if (assignment) data.due_at = data.due_at ? new Date(data.due_at).toISOString() : null;
        await api('/projects/signallab/app/api/classes/' + safeId(classId) + (assignment ? '/assignments' : '/announcements'), { method: 'POST', body: JSON.stringify(data) });
        if (!valid()) return;
        await loadClasses(); if (valid()) toast(assignment ? 'Assignment published.' : 'Announcement posted.');
      }
      if (form.id === 'portal-class-settings') {
        data.archived = form.elements.archived.checked;
        await api('/projects/signallab/app/api/classes/' + safeId(form.dataset.classId), { method: 'PATCH', body: JSON.stringify(data) });
        if (!valid()) return;
        await loadClasses(); if (valid()) toast('Classroom settings saved.');
      }
      if (form.dataset.submitAssignment) {
        data.run_id = data.run_id ? Number(data.run_id) : null;
        await api('/projects/signallab/app/api/assignments/' + safeId(form.dataset.submitAssignment) + '/submit', { method: 'POST', body: JSON.stringify(data) });
        if (!valid()) return;
        await loadClasses(); if (valid()) toast('Your work has been submitted.');
      }
      if (form.dataset.reviewSubmission) {
        data.score = Number(data.score);
        await api('/projects/signallab/app/api/submissions/' + safeId(form.dataset.reviewSubmission) + '/review', { method: 'POST', body: JSON.stringify(data) });
        if (!valid()) return;
        if (state.reviews === reviewId && state.classId === classId) await loadReviews(reviewId);
        if (valid()) toast('Review saved for the student.');
      }
      if (form.id === 'portal-user-form') {
        data.permissions = form.dataset.useDefaults === 'true' ? null : [...form.querySelectorAll('[name="permission"]:checked')].map(input => input.value); delete data.permission;
        await api('/projects/signallab/app/api/admin/users/' + safeId(form.dataset.user), { method: 'PATCH', body: JSON.stringify(data) });
        if (!valid()) return;
        await loadAdmin(); if (valid()) toast('Account access updated.');
      }
      if (form.id === 'portal-settings-form') {
        for (const key of ['registration_enabled', 'faculty_approval', 'jokes_enabled']) if(form.elements[key]) data[key] = form.elements[key].checked;
        const result = await api('/projects/signallab/app/api/admin/settings', { method: 'PATCH', body: JSON.stringify(data) });
        if (identity !== user().id || S.auth.authenticated === false) return;
        S.auth.settings = result.settings; window.applySiteSettings?.();
        if (valid()) { paint(adminView()); toast('Workspace settings saved.'); }
      }
    });
  }
  function handleInput(event) { if (event.target.id === 'portal-user-search') { state.query = event.target.value.toLowerCase(); $('#portal-user-list').innerHTML = userListView(); } }
  function handleChange(event) {
    if (event.target.id === 'portal-role-filter') { state.roleFilter = event.target.value; $('#portal-user-list').innerHTML = userListView(); }
    if (event.target.id === 'portal-status-filter') { state.statusFilter = event.target.value; $('#portal-user-list').innerHTML = userListView(); }
    if (event.target.closest('#portal-user-form') && ['role', 'permission'].includes(event.target.name)) { const form = $('#portal-user-form'); delete form.dataset.useDefaults; if (event.target.name === 'role') { const defaults = state.roleDefaults[event.target.value] || []; form.querySelectorAll('[name="permission"]').forEach(input => input.checked = defaults.includes(input.value)); form.dataset.useDefaults = 'true'; } }
  }
  return { render, bind };
})();
