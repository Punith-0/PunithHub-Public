const pending = new Map();
window.addEventListener('message', event => {
  if (event.source !== parent) return;
  const request = pending.get(event.data?.id);
  if (!request) return;
  pending.delete(event.data.id);
  clearTimeout(request.timer);
  event.data.error ? request.reject(new Error(event.data.error)) : request.resolve(event.data.result);
});
export function hub(type, value) {
  return new Promise((resolve, reject) => {
    if (parent === window) return reject(new Error('Open this app through PunithHub to use sign-in and storage.'));
    const id = crypto.randomUUID();
    const timer = setTimeout(() => { pending.delete(id); reject(new Error('Hub request timed out. Please retry.')); }, 10000);
    pending.set(id, {resolve, reject, timer});
    parent.postMessage({id, type, value}, '*');
  });
}
