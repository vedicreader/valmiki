// Network first for the shell, so updates land at once; the cache only serves when the VPN is down.
const C = 'valmiki-v3', SHELL = ['./', 'app.js', 'app.css', 'icon.svg', 'manifest.webmanifest'];
self.addEventListener('install', e => e.waitUntil(caches.open(C).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== C).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.startsWith('/api/')) return;
  e.respondWith(fetch(e.request).then(r => { const copy = r.clone(); caches.open(C).then(c => c.put(e.request, copy)); return r; }).catch(() => caches.match(e.request)));
});
self.addEventListener('push', e => {
  const d = e.data ? e.data.json() : { title: 'Valmiki', body: '' };
  e.waitUntil(self.registration.showNotification(d.title, { body: d.body, icon: 'icon.svg', badge: 'icon.svg', tag: d.thread, data: d }));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = `./#thread=${e.notification.data?.thread || ''}`;
  e.waitUntil(self.clients.matchAll({ type: 'window' }).then(ws => {
    const w = ws.find(c => c.url.startsWith(self.registration.scope));
    return w ? w.navigate(url).then(c => c.focus()) : self.clients.openWindow(url);
  }));
});
