const CACHE_VERSION = 'v1.1.0';
const STATIC_CACHE = `daily-briefing-static-${CACHE_VERSION}`;
const DATA_CACHE = `daily-briefing-data-${CACHE_VERSION}`;

const CORE_ASSETS = [
  './',
  './index.html',
  './styles.css',
  './app.js',
  './manifest.json',
  './icons/icon-192.png',
  './icons/icon-512.png'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(STATIC_CACHE).then(async (cache) => {
      // 逐个容错缓存，避免图标尚未生成时阻塞 SW 安装
      await Promise.allSettled(
        CORE_ASSETS.map((asset) =>
          cache.add(new Request(asset, { cache: 'reload' })).catch(() => null)
        )
      );
    }).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => key !== STATIC_CACHE && key !== DATA_CACHE)
          .map((key) => caches.delete(key))
      )
    ).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const { request } = event;

  // 绝不拦截非 GET 请求（如 POST /api/ingest/muse、/api/clear-muse）
  if (request.method !== 'GET') {
    return;
  }

  const url = new URL(request.url);

  // 仅处理同源请求
  if (url.origin !== self.location.origin) {
    return;
  }

  // 绝不拦截 /api/ 路径
  if (url.pathname.includes('/api/')) {
    return;
  }

  // 对 /data/ JSON、HTML 及核心 JS/CSS 均采用 Network-First，确保新版界面在线秒生效、离线仍可读
  const isDataRequest = url.pathname.includes('/data/') && url.pathname.endsWith('.json');
  const isHtmlRequest =
    request.mode === 'navigate' ||
    (request.headers.get('accept') || '').includes('text/html') ||
    url.pathname.endsWith('/') ||
    url.pathname.endsWith('.html');
  const isCoreCode =
    url.pathname.endsWith('.js') ||
    url.pathname.endsWith('.css') ||
    url.pathname.endsWith('manifest.json');

  if (isDataRequest) {
    event.respondWith(networkFirst(request, DATA_CACHE));
    return;
  }

  if (isHtmlRequest) {
    event.respondWith(networkFirst(request, STATIC_CACHE, './index.html'));
    return;
  }

  if (isCoreCode) {
    event.respondWith(networkFirst(request, STATIC_CACHE));
    return;
  }

  // 图标等静态资源采用 Stale-While-Revalidate
  event.respondWith(staleWhileRevalidate(request, STATIC_CACHE));
});

async function networkFirst(request, cacheName, fallbackUrl = null) {
  const cache = await caches.open(cacheName);
  try {
    const networkResponse = await fetch(request);
    if (networkResponse && networkResponse.ok) {
      cache.put(request, networkResponse.clone());
    }
    return networkResponse;
  } catch (_err) {
    const cached = await cache.match(request);
    if (cached) {
      return cached;
    }
    if (fallbackUrl) {
      const fallback = await cache.match(fallbackUrl);
      if (fallback) {
        return fallback;
      }
    }
    return new Response(
      JSON.stringify({ error: 'offline', message: '当前处于离线状态且暂无本地缓存' }),
      {
        status: 503,
        headers: { 'Content-Type': 'application/json; charset=utf-8' }
      }
    );
  }
}

async function staleWhileRevalidate(request, cacheName) {
  const cache = await caches.open(cacheName);
  const cached = await cache.match(request);

  const networkPromise = fetch(request)
    .then((response) => {
      if (response && response.ok) {
        cache.put(request, response.clone());
      }
      return response;
    })
    .catch(() => null);

  if (cached) {
    return cached;
  }

  const fresh = await networkPromise;
  if (fresh) {
    return fresh;
  }

  return new Response('', { status: 504, statusText: 'Offline' });
}
