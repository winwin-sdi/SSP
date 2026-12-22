/* SSP 수첩 — 서비스 워커 (오프라인 지원)
 * · 앱 화면(html/css/js)과 data/*.json 은 '네트워크 우선' → 온라인이면 항상 최신, 끊겼을 때만 저장본 사용
 * · 이미지(로고·사진)는 '저장본 우선' → 한 번 본 이미지는 오프라인에서도 표시
 * · 버전(sw.js?v=...)이 바뀌면 옛 저장본은 자동으로 지웁니다.
 */
const VER = new URL(self.location.href).searchParams.get('v') || '0';
const CACHE = 'ssp-' + VER;
const SHELL = ['./', 'index.html', 'css/app.css?v=' + VER, 'js/app.js?v=' + VER, 'manifest.webmanifest',
  'data/members.json', 'data/rules.json', 'data/notices.json'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => Promise.all(SHELL.map(u => c.add(u).catch(() => {})))).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k.startsWith('ssp-') && k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});

async function networkFirst(req) {
  const cache = await caches.open(CACHE);
  try {
    const res = await fetch(req);
    if (res && res.ok) cache.put(req, res.clone());
    return res;
  } catch (err) {
    const hit = await cache.match(req, { ignoreSearch: req.mode === 'navigate' });
    if (hit) return hit;
    if (req.mode === 'navigate') { const page = await cache.match('index.html'); if (page) return page; }
    throw err;
  }
}

async function cacheFirst(req) {
  const cache = await caches.open(CACHE);
  const hit = await cache.match(req);
  if (hit) return hit;
  const res = await fetch(req);
  if (res && res.ok) cache.put(req, res.clone());
  return res;
}

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;                 // 외부(글꼴 등)는 건드리지 않음
  if (/\.(png|jpe?g|webp|gif|svg|ico)$/i.test(url.pathname)) { e.respondWith(cacheFirst(req)); return; }
  e.respondWith(networkFirst(req));
});
