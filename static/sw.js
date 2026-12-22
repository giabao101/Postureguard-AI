/* PostureGuard AI — service worker (ứng dụng cài lên điện thoại / máy tính)
   • Trang và API luôn lấy từ mạng (số liệu tư thế phải là mới nhất, đăng nhập phải đúng).
   • Mất mạng, hoặc máy chủ đang khởi động lại (502–504) → trang chờ, tự vào lại khi kết nối được.
   • File có ?v=<mã nội dung>: dùng thẳng bản đã lưu. Biểu tượng: dùng bản đã lưu, tải bản mới ở nền. */
const VERSION = 'pg-v17-1';
const STATIC = ['/static/icons/icon-192.png', '/static/icons/icon-512.png', '/manifest.webmanifest'];
const OFFLINE = `<!DOCTYPE html><html lang="vi"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="theme-color" content="#040c18">
<title>PostureGuard · Đang kết nối</title><style>
body{margin:0;min-height:100vh;min-height:100dvh;display:flex;align-items:center;justify-content:center;padding:24px;box-sizing:border-box;
font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#e4f2ff;background:radial-gradient(90% 60% at 50% 0%,rgba(0,229,255,.14),transparent 60%),#040c18;text-align:center}
.b{max-width:340px}img{width:72px;height:72px;border-radius:18px}h1{font-size:20px;margin:16px 0 8px}p{color:#8fb0c9;line-height:1.5;font-size:14px}
button{margin-top:18px;min-height:48px;padding:0 22px;border:0;border-radius:14px;font:700 15px system-ui;color:#03101c;background:linear-gradient(135deg,#00ff88,#00e5ff)}
</style></head><body><div class="b"><img src="/static/icons/icon-192.png" alt=""><h1>Đang kết nối lại…</h1>
<p>Chưa có mạng hoặc máy chủ đang khởi động. Trang tự mở lại khi kết nối được. ESP32 vẫn tự đo và tự bíp nhắc.</p>
<button onclick="location.reload()">Thử lại ngay</button></div>
<script>setInterval(function(){fetch('/api/health',{cache:'no-store'}).then(function(r){if(r.ok)location.reload()}).catch(function(){})},4000)</script>
</body></html>`;
const waiting = () => new Response(OFFLINE, { headers: { 'Content-Type': 'text/html; charset=utf-8' } });

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => c.addAll(STATIC)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  if (req.mode === 'navigate') {
    e.respondWith(fetch(req).then((r) => (r.status >= 502 && r.status <= 504 ? waiting() : r)).catch(waiting));
    return;
  }
  if (url.pathname.startsWith('/static/') || url.pathname === '/manifest.webmanifest') {
    e.respondWith(caches.open(VERSION).then((c) => c.match(req).then((hit) => {
      const fixed = url.searchParams.has('v');
      if (hit && fixed) return hit;
      const net = fetch(req).then(async (res) => {
        if (res.ok) {
          if (fixed) await c.delete(url.pathname, { ignoreSearch: true });      // bỏ bản cũ của cùng file
          await c.put(req, res.clone());
        }
        return res;
      }).catch(() => hit);
      return hit || net;
    })));
  }
});
