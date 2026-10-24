/* browsercam.js — Camera của chính trình duyệt + nhận dạng tư thế ngay trên máy (MediaPipe Pose)
 * ─────────────────────────────────────────────────────────────────────────────
 * Đăng nhập trên máy nào → máy đó giữ camera. Trình duyệt:
 *   1. mở webcam (getUserMedia), chạy MediaPipe PoseLandmarker (tải lười, chỉ khi bật cam lần đầu)
 *   2. đổi 33 điểm BlazePose → 17 điểm COCO (đúng thứ tự posture_algorithms.py dùng)
 *   3. gửi điểm khớp lên Render ~5 lần/giây (/api/browser/pose) — KHÔNG gửi video
 *   4. vẽ skeleton ngay trên máy; màu theo kết quả chấm điểm của Render
 * Render (CameraFSM) quyết định bật/tắt: ESP32 báo sai → tự bật; AI thấy ngồi tốt 3 giây → tự tắt.
 * Bản local (app_hybrid.py) không có trường camera_source → module này đứng yên.
 */
const MP_VERSION = '0.10.14';
const MP_BASE = `https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@${MP_VERSION}`;
const MODEL_URL = 'https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task';
// BlazePose (33 điểm) → COCO-17: mũi, mắt T/P, tai T/P, vai, khuỷu, cổ tay, hông, gối, cổ chân
const COCO_FROM_BLAZE = [0, 2, 5, 7, 8, 11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28];
const BONES = [[3, 4], [5, 6], [3, 5], [4, 6], [5, 7], [7, 9], [6, 8], [8, 10], [5, 11], [6, 12], [11, 12]];
const DETECT_EVERY_MS = 100;   // ~10 lần nhận dạng/giây
const SEND_EVERY_MS = 200;     // ~5 lần gửi/giây

const S = {
  clientId: null, owner: true, source: null, wantOn: false,
  stream: null, landmarker: null, loading: null, running: false,
  lastDetect: 0, lastSend: 0, sending: false, latestKp: null, latestWH: [640, 480],
  verdict: { is_bad: false, score: 100 }, timer: null,
};

const $ = (id) => document.getElementById(id);

function msg(text, kind) {
  const el = $('bcmsg');
  if (!el) return;
  el.style.display = text ? '' : 'none';
  el.className = 'bcmsg' + (kind ? ' bcmsg-' + kind : '');
  el.innerHTML = text || '';
}

function camErrorText(err) {
  const n = (err && err.name) || '';
  if (!window.isSecureContext) return 'Camera chỉ chạy qua HTTPS. Bạn mở bằng link https:// nhé.';
  if (n === 'NotAllowedError' || n === 'SecurityError')
    return 'Bạn chưa cho phép camera. Bấm biểu tượng ổ khoá cạnh thanh địa chỉ → cho phép Camera → bật lại.';
  if (n === 'NotFoundError' || n === 'OverconstrainedError') return 'Không tìm thấy webcam trên máy này.';
  if (n === 'NotReadableError') return 'Webcam đang bị ứng dụng khác dùng (Zoom, Teams…). Tắt ứng dụng đó rồi thử lại.';
  return 'Không mở được webcam (' + (n || 'lỗi lạ') + ').';
}

async function loadLandmarker() {
  if (S.landmarker) return S.landmarker;
  if (!S.loading) {
    S.loading = (async () => {
      msg('Đang tải bộ nhận dạng tư thế (lần đầu ~15 MB)…', 'info');
      const vision = await import(`${MP_BASE}/vision_bundle.mjs`);
      const fileset = await vision.FilesetResolver.forVisionTasks(`${MP_BASE}/wasm`);
      const make = (delegate) => vision.PoseLandmarker.createFromOptions(fileset, {
        baseOptions: { modelAssetPath: MODEL_URL, delegate },
        runningMode: 'VIDEO', numPoses: 1,
        minPoseDetectionConfidence: 0.5, minPosePresenceConfidence: 0.5, minTrackingConfidence: 0.5,
      });
      try { S.landmarker = await make('GPU'); } catch (e) { S.landmarker = await make('CPU'); }
      msg('');
      return S.landmarker;
    })().catch((e) => { S.loading = null; throw e; });
  }
  return S.loading;
}

function toCoco(landmarks, w, h) {
  return COCO_FROM_BLAZE.map((i) => {
    const p = landmarks[i];
    if (!p) return [0, 0, 0];
    let c = typeof p.visibility === 'number' && p.visibility > 0 ? p.visibility : 0.9;
    if (p.x < -0.05 || p.x > 1.05 || p.y < -0.05 || p.y > 1.05) c = Math.min(c, 0.2);   // ngoài khung
    return [+(p.x * w).toFixed(1), +(p.y * h).toFixed(1), +c.toFixed(2)];
  });
}

function draw(kp, w, h) {
  const cv = $('bcc');
  if (!cv) return;
  if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
  const g = cv.getContext('2d');
  g.clearRect(0, 0, w, h);
  if (!kp) return;
  const bad = S.verdict.is_bad;
  g.lineWidth = Math.max(2, w / 220);
  g.strokeStyle = bad ? '#ff4d6d' : '#00ff88';
  for (const [a, b] of BONES) {
    if (kp[a][2] > 0.35 && kp[b][2] > 0.35) {
      g.beginPath(); g.moveTo(kp[a][0], kp[a][1]); g.lineTo(kp[b][0], kp[b][1]); g.stroke();
    }
  }
  g.fillStyle = '#ffffff';
  for (const p of kp.slice(0, 13)) {
    if (p[2] > 0.35) { g.beginPath(); g.arc(p[0], p[1], Math.max(3, w / 150), 0, 6.283); g.fill(); }
  }
}

async function sendPose(kp, w, h) {
  if (S.sending) return;
  S.sending = true;
  try {
    const r = await fetch('/api/browser/pose', {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ kp, w, h }),
    });
    if (r.status === 401) { location.replace('/login'); return; }
    if (r.status === 409) { S.owner = false; stop(); showNotOwner(); return; }
    if (!r.ok) return;
    const d = await r.json();
    S.verdict = { is_bad: !!d.is_bad, score: d.score };
    if (!d.calibrated && d.person) msg(`Đang hiệu chuẩn — ngồi thẳng ${Math.round((d.calibration_progress || 0) * 100)}%`, 'info');
    else if (!d.person) msg('Chưa thấy bạn trong khung hình — ngồi vào giữa camera nhé.', 'info');
    else msg('');
    if (d.camera_active === false && !S.wantOn) stop();
  } catch (e) {
    msg('Mất kết nối tới máy chủ, đang thử lại…', 'warn');
  } finally {
    S.sending = false;
  }
}

function tick() {
  if (!S.running) return;
  const v = $('bcv');
  const now = performance.now();
  if (v && v.readyState >= 2 && S.landmarker && now - S.lastDetect >= DETECT_EVERY_MS) {
    S.lastDetect = now;
    const w = v.videoWidth || 640, h = v.videoHeight || 480;
    try {
      const res = S.landmarker.detectForVideo(v, now);
      const lm = res && res.landmarks && res.landmarks[0];
      S.latestKp = lm ? toCoco(lm, w, h) : null;
      S.latestWH = [w, h];
      draw(S.latestKp, w, h);
    } catch (e) { /* khung lỗi → bỏ qua */ }
    if (now - S.lastSend >= SEND_EVERY_MS) {
      S.lastSend = now;
      sendPose(S.latestKp, w, h);
    }
  }
  // Tab ẩn: rAF bị dừng → dùng setTimeout 1 giây để vẫn theo dõi (chậm hơn)
  if (document.hidden) S.timer = setTimeout(tick, 1000); else requestAnimationFrame(tick);
}

function showVideo(on) {
  const v = $('bcv'), c = $('bcc'), img = $('vf');
  if (v) v.style.display = on ? 'block' : 'none';
  if (c) c.style.display = on ? 'block' : 'none';
  if (img) img.style.visibility = on ? 'hidden' : 'visible';
}

async function start() {
  if (S.running || S.starting) return;
  S.starting = true;
  try {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) throw new Error('Trình duyệt không hỗ trợ camera');
    S.stream = await navigator.mediaDevices.getUserMedia({
      video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: 'user' }, audio: false,
    });
    const v = $('bcv');
    v.srcObject = S.stream;
    v.muted = true; v.playsInline = true;
    await v.play();
    showVideo(true);
    await loadLandmarker();
    S.running = true;
    S.lastDetect = S.lastSend = 0;
    msg('Đang hiệu chuẩn — ngồi thẳng 3 giây', 'info');
    tick();
  } catch (e) {
    console.warn('[Cam] ', e);
    stop();
    msg(e && e.name ? camErrorText(e) : ('Không tải được bộ nhận dạng tư thế: ' + (e && e.message || e)), 'warn');
  } finally {
    S.starting = false;
  }
}

function stop() {
  S.running = false;
  if (S.timer) { clearTimeout(S.timer); S.timer = null; }
  if (S.stream) { S.stream.getTracks().forEach((t) => t.stop()); S.stream = null; }
  const v = $('bcv');
  if (v) v.srcObject = null;
  draw(null, 1, 1);
  showVideo(false);
}

function showNotOwner() {
  msg('Camera đang mở trên máy khác của bạn. <button type="button" class="bcbtn" id="bcclaim">Dùng camera máy này</button>', 'info');
  const b = $('bcclaim');
  if (b) b.onclick = claim;
}

async function claim() {
  await fetch('/api/camera/claim', { method: 'POST', credentials: 'same-origin' });
  S.owner = true;
  msg('');
}

/** Gọi từ dashboard mỗi khi có bản tin trạng thái (SSE). */
function onStats(d) {
  if (!d || !d.camera_source) return;           // bản local / PC Mini cũ → không dùng camera trình duyệt
  S.source = d.camera_source;
  if (d.camera_source !== 'browser') { if (S.running) stop(); return; }
  S.owner = !!S.clientId && d.camera_owner === S.clientId;
  const want = !!d.camera_active;
  if (!S.owner) {
    if (S.running) stop();
    if (want || d.camera_owner_live) showNotOwner(); else msg('');
    return;
  }
  if (want && !S.running) start();
  else if (!want && S.running && !S.wantOn) stop();
  if (!want) S.wantOn = false;
}

/** Bấm "Bật camera": mở webcam ngay trong thao tác chạm (Safari/iOS yêu cầu). */
function userStart() { S.wantOn = true; S.owner = true; start(); setTimeout(() => { S.wantOn = false; }, 4000); }
function userStop() { S.wantOn = false; stop(); }

async function init() {
  try { S.clientId = localStorage.getItem('pg_client_id'); } catch (e) {}
  try {
    const r = await fetch('/api/me', { credentials: 'same-origin' });
    if (r.ok) {
      const me = await r.json();
      if (me.client_id) {
        S.clientId = me.client_id;
        try { localStorage.setItem('pg_client_id', me.client_id); } catch (e) {}
      }
    }
  } catch (e) {}
}

window.PGCam = { init, onStats, start: userStart, stop: userStop, claim, get running() { return S.running; } };
init();
