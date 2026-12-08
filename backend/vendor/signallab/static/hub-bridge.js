'use strict';
(() => {
  const bar = document.createElement('div');
  bar.className = 'hub-project-bar';
  bar.innerHTML = '<a href="/hub" data-hub-return>← Back to Hub</a><div class="focus-project-label"><span>BY PUNITH DEWANGAN</span><strong>SignalLab</strong></div><button type="button" class="focus-tools" aria-expanded="false">Workspace tools</button>';
  bar.querySelector('.focus-tools').onclick=()=>{const open=document.body.classList.toggle('show-project-tools');bar.querySelector('.focus-tools').setAttribute('aria-expanded',String(open));};
  document.body.prepend(bar);
  document.body.classList.add('hub-mounted');
  const playStyles=document.createElement('link');playStyles.rel='stylesheet';playStyles.href='/static/project-play.css';document.head.append(playStyles);const playScript=document.createElement('script');playScript.src='/static/project-play.js';document.head.append(playScript);
  const actionStyles=document.createElement('link');actionStyles.rel='stylesheet';actionStyles.href='/static/action-motion.css';document.head.append(actionStyles);
  let leaving = false;
  async function leave(event) {
    event?.preventDefault();
    if (leaving) return;
    leaving = true;
    try {
      const token = typeof S !== 'undefined' ? S.csrf : '';
      const response = await fetch('/api/projects/signallab/close', {
        method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-CSRF-Token': token},
        body: '{}'
      });
      if (!response.ok && response.status !== 401) throw new Error('Could not close project access. Please try again.');
      location.assign('/hub');
    } catch (error) {
      leaving = false;
      if (typeof toast === 'function') toast(error.message, true);
      else window.alert(error.message);
    }
  }
  document.addEventListener('click', event => {
    if (event.target.closest('[data-hub-return]')) leave(event);
  });
  for (const id of ['logout', 'logout-compact', 'admin-logout', 'admin-other']) {
    const button = document.getElementById(id);
    if (button) {
      button.onclick = leave;
      button.textContent = 'Back to hub';
      button.title = 'Close SignalLab access and return to the hub';
    }
  }
})();
