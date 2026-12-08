import React, {useEffect, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {hub} from './hub';
import './style.css';

function App() {
  const [name, setName] = useState('');
  const [note, setNote] = useState('');
  const [status, setStatus] = useState('Loading your notebook…');
  const [ready, setReady] = useState(false);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    Promise.all([hub('hub:me'), hub('hub:load')]).then(([me, data]) => {
      setName(me.name || 'learner'); setNote(data.note || ''); setReady(true); setStatus('Your notes are private to your account.');
    }).catch(error => setStatus(error.message));
  }, []);
  async function save() {
    setSaving(true);
    try { await hub('hub:save', {note}); setStatus('Saved to your hub account.'); }
    catch (error) { setStatus(error.message); }
    finally { setSaving(false); }
  }
  return <main><p className="eyebrow">BY PUNITH DEWANGAN</p><h1>Space for your ideas.</h1><p>{name ? `Welcome, ${name}.` : 'My learning notebook'}</p><label htmlFor="note">Your notes</label><textarea id="note" value={note} onChange={e => setNote(e.target.value)} disabled={!ready} maxLength={50000}/><button onClick={save} disabled={!ready || saving}>{saving ? 'Saving…' : 'Save my notes →'}</button><p role="status">{status}</p></main>;
}
createRoot(document.getElementById('root')).render(<App/>);
