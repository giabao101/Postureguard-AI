/* browsercam.js — Camera của chính trình duyệt + nhận dạng tư thế ngay trên máy (MediaPipe Pose)
 * ─────────────────────────────────────────────────────────────────────────────
 * Đăng nhập trên máy nào → máy đó giữ camera. Trình duyệt:
 *   1. mở webcam (getUserMedia), chạy MediaPipe PoseLandmarker (tải lười, chỉ khi bật cam lần đầu)
 *   2. đổi 33 điểm BlazePose → 17 điểm COCO (đúng thứ tự posture_algorithms.py dùng)
 *   3. gửi điểm khớp lên Render ~5 lần/giây (/api/browser/pose) — KHÔNG gửi video
 *   4. vẽ skeleton ngay trên máy; màu theo kết quả chấm điểm của Render
 * Render (CameraFSM) quyết định bật/tắt: ESP32 báo sai → tự bật; AI thấy ngồi tốt 3 giây → tự tắt.
 * Bản local (app_hybrid.py) không có trường camera_source → module này đứng yên.
 * PC Mini giữ webcam (camera_source 'pc-mini', server trả 409 source:'pc-mini') → máy này chỉ xem, không mở camera.
 */
const MP_VERSION = '0.10.14';
const MP_BASE = `https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@${MP_VERSION}`;
const MODEL_URL = 'https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task';
// BlazePose (33 điểm) → COCO-17: mũi, mắt T/P, tai T/P, vai, khuỷu, cổ tay, hông, gối, cổ chân
const COCO_FROM_BLAZE = [0, 2, 5, 7, 8, 11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28];
const BONES = [[3, 4], [5, 6], [3, 5], [4, 6], [5, 7], [7, 9], [6, 8], [8, 10], [5, 11], [6, 12], [11, 12]];
// Mã lỗi → các khớp (chỉ số COCO) bị tô ĐỎ khi điểm dưới ngưỡng cảnh báo
const HEAD_J = [0, 1, 2, 3, 4];
const ALERT_JOINTS = {
  HEAD_TILT: HEAD_J, HUNCHED_BACK: [...HEAD_J, 5, 6], LYING_ON_DESK: [...HEAD_J, 5, 6],
  TOO_CLOSE: [...HEAD_J, 5, 6], SHOULDER_TILT: [5, 6], TRUNK_LEAN: [5, 6, 11, 12], HIP_TILT: [11, 12],
  ARM_OVEREXTEND: [5, 6, 7, 8, 9, 10], ARM_OVERBENT: [5, 6, 7, 8, 9, 10],
};
const C_GOOD = '#00ff88', C_BAD = '#ff2d55';
const DETECT_EVERY_MS = 100;   // ~10 lần nhận dạng/giây
const SEND_EVERY_MS = 200;     // ~5 lần gửi/giây
const SHARE_EVERY_MS = 200;    // ~5 ảnh/giây cho thiết bị đang xem (chỉ khi có người xem)
const SHARE_WIDTH = 480;       // ảnh chia sẻ nhỏ: ~20–40 KB/khung

const S = {
  clientId: null, owner: true, source: null, wantOn: false,
  stream: null, landmarker: null, loading: null, running: false,
  lastDetect: 0, lastSend: 0, sending: false, latestKp: null, latestWH: [640, 480],
  verdict: { is_bad: false, score: 100, alerts: [], warnBelow: 80 }, timer: null,
  viewers: 0, lastShare: 0, sharing: false, shareCanvas: null,
};

const $ = (id) => document.getElementById(id);

function msg(text, kind) {
  const el = $('bcmsg');
  if (!el) return;
  const cls = 'bcmsg' + (kind ? ' bcmsg-' + kind : '');
  // Không dựng lại khi nội dung không đổi — nếu không nút "Dùng camera máy này" bị thay mới
  // vài lần mỗi giây (theo SSE) và người dùng bấm hụt
  if (el.dataset.raw === (text || '') && el.className === cls) return;
  el.dataset.raw = text || '';
  el.style.display = text ? '' : 'none';
  el.className = cls;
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

/**
 * Khớp cần tô đỏ: điểm < ngưỡng cảnh báo (mặc định 80) → các khớp của lỗi đang mắc; điểm thấp mà
 * không rõ lỗi nào → cả khung xương. Điểm ≥ ngưỡng → không khớp nào đỏ.
 */
function hotJoints(v) {
  const hot = new Set();
  if (v.score == null || v.score >= v.warnBelow) return hot;
  for (const code of v.alerts || []) (ALERT_JOINTS[code] || []).forEach((j) => hot.add(j));
  if (!hot.size) for (let j = 0; j < 13; j++) hot.add(j);
  return hot;
}

/** Vẽ khung xương lên context g (sx, sy: hệ số thu nhỏ; lw: độ dày nét; r: bán kính khớp). */
function paintSkeleton(g, kp, sx, sy, lw, r) {
  const hot = hotJoints(S.verdict);
  g.lineWidth = lw;
  g.lineCap = 'round';
  for (const [a, b] of BONES) {
    if (kp[a][2] > 0.35 && kp[b][2] > 0.35) {
      g.strokeStyle = hot.has(a) || hot.has(b) ? C_BAD : C_GOOD;
      g.beginPath(); g.moveTo(kp[a][0] * sx, kp[a][1] * sy); g.lineTo(kp[b][0] * sx, kp[b][1] * sy); g.stroke();
    }
  }
  for (let j = 0; j < 13; j++) {
    const p = kp[j];
    if (p[2] <= 0.35) continue;
    const bad = hot.has(j);
    g.save();
    if (bad) { g.shadowColor = C_BAD; g.shadowBlur = r * 3; }
    g.fillStyle = bad ? C_BAD : '#ffffff';
    g.beginPath(); g.arc(p[0] * sx, p[1] * sy, bad ? r * 1.6 : r, 0, 6.283); g.fill();
    g.restore();
  }
}

function draw(kp, w, h) {
  const cv = $('bcc');
  if (!cv) return;
  if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
  const g = cv.getContext('2d');
  g.clearRect(0, 0, w, h);
  if (!kp) return;
  paintSkeleton(g, kp, 1, 1, Math.max(2, w / 220), Math.max(3, w / 150));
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
    if (r.status === 409) { await on409(r); return; }
    if (!r.ok) return;
    const d = await r.json();
    S.verdict = { is_bad: !!d.is_bad, score: d.score, alerts: d.alerts || [],
                  warnBelow: typeof d.warn_below === 'number' ? d.warn_below : 80 };
    S.viewers = d.viewers || 0;
    if (!d.calibrated && d.person) msg(`Đang hiệu chuẩn — ngồi thẳng ${Math.round((d.calibration_progress || 0) * 100)}%`, 'info');
    else if (!d.person) msg('Chưa thấy bạn trong khung hình — ngồi vào giữa camera nhé.', 'info');
    else msg(S.viewers ? `👁 Đang chia sẻ hình cho ${S.viewers} thiết bị` : '');
    if (d.camera_active === false && !S.wantOn) stop();
  } catch (e) {
    msg('Mất kết nối tới máy chủ, đang thử lại…', 'warn');
  } finally {
    S.sending = false;
  }
}

/** Gửi một ảnh nhỏ (đã vẽ skeleton) cho các thiết bị đang xem. Không ai xem → không gửi. */
function shareFrame(v) {
  if (S.sharing || !S.viewers || !v.videoWidth) return;
  S.sharing = true;
  const w = SHARE_WIDTH, h = Math.round(SHARE_WIDTH * v.videoHeight / v.videoWidth);
  const cv = S.shareCanvas || (S.shareCanvas = document.createElement('canvas'));
  if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
  const g = cv.getContext('2d');
  g.drawImage(v, 0, 0, w, h);
  const kp = S.latestKp, sx = w / v.videoWidth, sy = h / v.videoHeight;
  if (kp) paintSkeleton(g, kp, sx, sy, 3, 3);
  g.fillStyle = 'rgba(4,12,24,.75)'; g.fillRect(8, 8, 150, 26);
  g.fillStyle = S.verdict.score != null && S.verdict.score < S.verdict.warnBelow ? C_BAD : C_GOOD;
  g.font = 'bold 15px system-ui,sans-serif';
  g.fillText(`Điểm: ${S.verdict.score ?? '--'}`, 16, 27);
  cv.toBlob(async (blob) => {
    try {
      if (!blob) return;
      const r = await fetch('/api/browser/frame', {
        method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'image/jpeg' }, body: blob,
      });
      if (r.status === 409) { await on409(r); return; }
      if (r.ok || r.status === 429) { const d = await r.json(); S.viewers = d.viewers || 0; }
    } catch (e) { /* mạng chập chờn → khung sau gửi lại */ }
    finally { S.sharing = false; }
  }, 'image/jpeg', 0.6);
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
    if (S.viewers && now - S.lastShare >= SHARE_EVERY_MS) {
      S.lastShare = now;
      shareFrame(v);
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
  // Máy giữ camera tự thấy video → dashboard ngừng tải ảnh từ server (khỏi tải lại chính ảnh mình gửi)
  window._pgLocalVideo = !!on;
  window.dispatchEvent(new CustomEvent('pg-local-video', { detail: !!on }));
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

/** 409: máy khác giữ camera → nút "Dùng camera máy này"; PC Mini giữ webcam → chỉ tắt, không có nút. */
async function on409(r) {
  S.owner = false;
  stop();
  let d = null;
  try { d = await r.json(); } catch (e) {}
  if (d && d.source === 'pc-mini') { S.source = 'pc-mini'; msg(''); return; }
  showNotOwner();
}

function showNotOwner() {
  if (S.source === 'pc-mini') { msg(''); return; }
  // Máy giữ camera đang gửi hình (vd. web mở trên PC Mini) → chỉ xem, không mời giành camera
  if (S.ownerLive) { msg('📺 Đang xem camera của máy đang giữ camera (PC Mini)', 'info'); return; }
  msg('📺 Đang xem camera của thiết bị khác <button type="button" class="bcbtn" id="bcclaim">Dùng camera máy này</button>', 'info');
  const b = $('bcclaim');
  if (b && !b.onclick) b.onclick = claim;
}

async function claim() {
  if (S.source === 'pc-mini') return;          // PC Mini giữ webcam → không chuyển camera sang máy này
  // Mở webcam NGAY trong thao tác chạm (iOS/Safari yêu cầu); nhận dạng chỉ bắt đầu sau khi tải xong
  // mô hình — lúc đó quyền giữ camera đã chuyển xong nên không bị server từ chối.
  S.owner = true;
  S.wantOn = true;
  msg('Đang chuyển camera sang máy này…', 'info');
  start();
  try {
    await fetch('/api/camera/claim', { method: 'POST', credentials: 'same-origin' });
    if (!S.lastActive) await fetch('/api/camera/on', { method: 'POST', credentials: 'same-origin' });
  } catch (e) { msg('Mất kết nối, bấm lại giúp mình nhé.', 'warn'); }
  setTimeout(() => { S.wantOn = false; }, 6000);
}

/** Gọi từ dashboard mỗi khi có bản tin trạng thái (SSE). */
function onStats(d) {
  if (!d || !d.camera_source) return;           // bản local / PC Mini cũ → không dùng camera trình duyệt
  S.source = d.camera_source;
  if (d.camera_source !== 'browser') { if (S.running) stop(); S.wantOn = false; msg(''); return; }
  const want = !!d.camera_active;
  S.lastActive = want;
  if (S.wantOn && d.camera_owner !== S.clientId) return;   // vừa bấm "Dùng camera máy này", chờ server cập nhật
  S.owner = !!S.clientId && d.camera_owner === S.clientId;
  S.ownerLive = !!d.camera_owner_live;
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
function userStart() {
  if (S.source === 'pc-mini') return;
  if (!S.owner && S.ownerLive) return;         // máy khác đang gửi hình → máy này chỉ xem
  S.wantOn = true; S.owner = true; start(); setTimeout(() => { S.wantOn = false; }, 4000);
}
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
