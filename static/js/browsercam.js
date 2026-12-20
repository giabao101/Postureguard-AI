/* browsercam.js — Camera của chính trình duyệt + nhận dạng tư thế ngay trên máy (YOLO-pose của dự án)
 * ─────────────────────────────────────────────────────────────────────────────
 * Đăng nhập trên máy nào → máy đó giữ camera. Trình duyệt:
 *   1. mở webcam (getUserMedia), chạy model tư thế của dự án (exp.pt = YOLO26n-pose, 17 khớp COCO) xuất
 *      ONNX 320×320 bằng onnxruntime-web — tải lười khi bật cam lần đầu, ưu tiên WebGPU, không có thì WASM.
 *      Cùng model với PC Mini → mọi thiết bị cho cùng kiểu điểm khớp.
 *   2. letterbox 320×320 → model → lọc tin cậy 0,5 → NMS → người có khung lớn nhất → 17 điểm toạ độ ảnh gốc
 *   3. gửi điểm khớp lên Render ~5 lần/giây (/api/browser/pose) — KHÔNG gửi video; máy chậm thì nhận dạng
 *      thưa hơn nhưng vẫn gửi đều
 *   4. vẽ skeleton ngay trên máy; màu theo kết quả chấm điểm của Render
 * Render (CameraFSM) quyết định bật/tắt: ESP32 báo sai → tự bật; AI thấy ngồi tốt 3 giây → tự tắt.
 * Bản local (app_hybrid.py) không có trường camera_source → module này đứng yên.
 * PC Mini giữ webcam (camera_source 'pc-mini', server trả 409 source:'pc-mini') → máy này chỉ xem, không mở camera.
 */
const ORT_VERSION = '1.31.1';
const ORT_BASE = `https://cdn.jsdelivr.net/npm/onnxruntime-web@${ORT_VERSION}/dist/`;
// yolo export model=exp.pt format=onnx imgsz=320 opset=12 end2end=False → đầu ra thô [1, 56, 2100].
// ?v= đổi khi thay model (bộ nhớ đệm HTTP giữ file cũ theo đúng địa chỉ).
const MODEL_URL = '/static/models/yolo26n-pose-320.onnx?v=efb84a7a';
const INPUT = 320;             // cạnh ảnh vuông đưa vào model
const CONF_TH = 0.5;           // ngưỡng tin cậy người
const IOU_TH = 0.45;           // NMS
const BONES = [[3, 4], [5, 6], [3, 5], [4, 6], [5, 7], [7, 9], [6, 8], [8, 10], [5, 11], [6, 12], [11, 12]];
// Mã lỗi → các khớp (chỉ số COCO) bị tô ĐỎ khi điểm dưới ngưỡng cảnh báo
const HEAD_J = [0, 1, 2, 3, 4];
const ALERT_JOINTS = {
  HEAD_TILT: HEAD_J, HUNCHED_BACK: [...HEAD_J, 5, 6], LYING_ON_DESK: [...HEAD_J, 5, 6],
  TOO_CLOSE: [...HEAD_J, 5, 6], SHOULDER_TILT: [5, 6], TRUNK_LEAN: [5, 6, 11, 12], HIP_TILT: [11, 12],
  ARM_OVEREXTEND: [5, 6, 7, 8, 9, 10], ARM_OVERBENT: [5, 6, 7, 8, 9, 10],
};
const C_GOOD = '#00ff88', C_BAD = '#ff2d55';
const DETECT_EVERY_MS = 100;   // ~10 lần nhận dạng/giây (máy chậm tự giãn, tối đa MAX_DETECT_EVERY_MS)
const MAX_DETECT_EVERY_MS = 1000;
const SEND_EVERY_MS = 200;     // ~5 lần gửi/giây
const SHARE_EVERY_MS = 200;    // ~5 ảnh/giây cho thiết bị đang xem (chỉ khi có người xem)
const SHARE_WIDTH = 480;       // ảnh chia sẻ nhỏ: ~20–40 KB/khung

const S = {
  clientId: null, owner: true, source: null, wantOn: false,
  stream: null, model: null, ep: null, loading: null, running: false,
  lastDetect: 0, lastSend: 0, sending: false, latestKp: null, latestWH: [640, 480], hasResult: false,
  busy: false, input: null, prep: null, prepCtx: null, modelBytes: null, fails: 0, switching: false,
  detectEvery: DETECT_EVERY_MS, inferMs: 0, frames: 0, fpsT0: 0, fps: 0,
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

function loadScript(src) {
  return new Promise((ok, fail) => {
    const el = document.createElement('script');
    el.src = src; el.async = true; el.crossOrigin = 'anonymous';
    el.onload = () => ok();
    el.onerror = () => fail(new Error('không tải được ' + src));
    document.head.appendChild(el);
  });
}

/** Tải onnxruntime-web + model (một lần). WebGPU nếu trình duyệt có, lỗi thì lùi về WASM. */
async function loadModel() {
  if (S.model) return S.model;
  if (!S.loading) {
    S.loading = (async () => {
      msg('Đang tải bộ nhận dạng tư thế (lần đầu ~15 MB)…', 'info');
      const gpu = !!(navigator.gpu && window.isSecureContext);
      if (!window.ort) await loadScript(ORT_BASE + (gpu ? 'ort.webgpu.min.js' : 'ort.wasm.min.js'));
      const ort = window.ort;
      ort.env.wasm.wasmPaths = ORT_BASE;
      ort.env.wasm.numThreads = window.crossOriginIsolated ? Math.min(4, navigator.hardwareConcurrency || 1) : 1;
      // force-cache: đã tải một lần thì lấy từ bộ nhớ đệm, kể cả qua service worker (sw.js chuyển nguyên yêu cầu)
      const res = await fetch(MODEL_URL, { cache: 'force-cache' });
      if (!res.ok) throw new Error('model HTTP ' + res.status);
      S.modelBytes = new Uint8Array(await res.arrayBuffer());
      let session = null;
      if (gpu) {
        try { session = await createSession('webgpu'); } catch (e) { console.warn('[Cam] WebGPU lỗi → WASM', e); }
      }
      if (!session) session = await createSession('wasm');
      S.model = session;
      msg('');
      return session;
    })().catch((e) => { S.loading = null; throw e; });
  }
  return S.loading;
}

async function createSession(ep) {
  const ort = window.ort;
  const session = await ort.InferenceSession.create(S.modelBytes.slice(),
    { executionProviders: [ep], graphOptimizationLevel: 'all' });
  // Chạy thử một lần: WebGPU biên dịch shader ở lần chạy đầu → khỏi giật lúc bắt đầu nhận dạng
  await session.run({ [session.inputNames[0]]:
    new ort.Tensor('float32', new Float32Array(3 * INPUT * INPUT), [1, 3, INPUT, INPUT]) });
  S.ep = ep;
  return session;
}

/** WebGPU hỏng giữa chừng (mất thiết bị GPU, driver lỗi) → mọi lần chạy đều lỗi: chuyển hẳn sang WASM. */
async function fallbackToWasm() {
  if (S.switching) return;
  S.switching = true;
  console.warn('[Cam] WebGPU lỗi liên tục → chuyển sang WASM');
  const old = S.model;
  S.model = null;
  try {
    S.model = await createSession('wasm');
    S.fails = 0; S.inferMs = 0;
    try { if (old && old.release) await old.release(); } catch (e) { /* phiên cũ đã hỏng */ }
  } catch (e) {
    console.warn('[Cam] WASM cũng lỗi', e);
    S.model = old;
  } finally {
    S.switching = false;
  }
}

/** Letterbox kiểu ultralytics: thu nhỏ giữ tỉ lệ vào size×size, đệm đều hai bên (màu 114). */
export function letterbox(w, h, size = INPUT) {
  const r = Math.min(size / w, size / h);
  const nw = Math.round(w * r), nh = Math.round(h * r);
  return { r, nw, nh, left: Math.round((size - nw) / 2 - 0.1), top: Math.round((size - nh) / 2 - 0.1), size };
}

/** RGBA (ImageData của ảnh đã letterbox) → Float32 NCHW: RGB, chia 255. `out` dùng lại bộ nhớ nếu đúng cỡ. */
export function toTensorData(rgba, size = INPUT, out = null) {
  const n = size * size;
  const t = out && out.length === 3 * n ? out : new Float32Array(3 * n);
  for (let i = 0, p = 0; i < n; i++, p += 4) {
    t[i] = rgba[p] / 255;
    t[n + i] = rgba[p + 1] / 255;
    t[2 * n + i] = rgba[p + 2] / 255;
  }
  return t;
}

function iou(a, b) {
  const iw = Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0]));
  const ih = Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
  const inter = iw * ih;
  return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter + 1e-9);
}

/**
 * Đầu ra YOLO-pose → 17 điểm [[x, y, conf], …] toạ độ ảnh gốc, đúng thứ tự COCO; không có người → null.
 *   dims [1, 56, N]: đầu thô (cx, cy, w, h, conf, 17 × (x, y, v)) — file model của dự án
 *   dims [1, N, 57]: bản xuất mặc định có sẵn NMS (x1, y1, x2, y2, conf, lớp, 17 × 3)
 * Lọc conf ≥ confTh → NMS (IoU > iouTh bị bỏ) → người có khung LỚN NHẤT → bỏ đệm letterbox, kẹp vào khung
 * ảnh (giống ultralytics trên PC Mini).
 */
export function decodePose(out, dims, lb, w, h, confTh = CONF_TH, iouTh = IOU_TH) {
  let n, get, k0, xyxy;
  if (dims[1] === 56) {
    n = dims[2]; get = (c, i) => out[c * n + i]; k0 = 5; xyxy = false;
  } else if (dims[2] === 56 || dims[2] === 57) {
    const C = dims[2];
    n = dims[1]; get = (c, i) => out[i * C + c]; k0 = C - 51; xyxy = C === 57;
  } else {
    return null;
  }
  const cand = [];
  for (let i = 0; i < n; i++) {
    const sc = get(4, i);
    if (!(sc >= confTh)) continue;
    const a = get(0, i), b = get(1, i), c = get(2, i), d = get(3, i);
    cand.push(xyxy ? [a, b, c, d, sc, i] : [a - c / 2, b - d / 2, a + c / 2, b + d / 2, sc, i]);
  }
  if (!cand.length) return null;
  cand.sort((p, q) => q[4] - p[4]);
  const keep = [];
  for (const bx of cand) if (keep.every((k) => iou(bx, k) <= iouTh)) keep.push(bx);
  const area = (k) => (k[2] - k[0]) * (k[3] - k[1]);
  let best = keep[0];
  for (const k of keep) if (area(k) > area(best)) best = k;
  const i = best[5], kp = [];
  for (let j = 0; j < 17; j++) {
    const x = (get(k0 + 3 * j, i) - lb.left) / lb.r;
    const y = (get(k0 + 3 * j + 1, i) - lb.top) / lb.r;
    const c = get(k0 + 3 * j + 2, i);
    kp.push([+Math.min(Math.max(x, 0), w).toFixed(1), +Math.min(Math.max(y, 0), h).toFixed(1), +c.toFixed(2)]);
  }
  return kp;
}

/** Máy chậm: giãn nhịp nhận dạng (≥ 1,5 × thời gian một lần chạy, 100 ms…1 s). Gửi điểm vẫn đều 5 lần/giây. */
function pace(ms) {
  S.inferMs = S.inferMs ? S.inferMs * 0.8 + ms * 0.2 : ms;
  S.detectEvery = Math.min(MAX_DETECT_EVERY_MS, Math.max(DETECT_EVERY_MS, Math.round(S.inferMs * 1.5)));
  S.frames++;
  const now = performance.now();
  if (!S.fpsT0) S.fpsT0 = now;
  else if (now - S.fpsT0 >= 2000) {
    S.fps = +(S.frames * 1000 / (now - S.fpsT0)).toFixed(1);
    S.frames = 0; S.fpsT0 = now;
  }
}

/** Một lần nhận dạng (bất đồng bộ — tick không bị chặn trong lúc model chạy). */
async function detect(v) {
  S.busy = true;
  const t0 = performance.now();
  try {
    const w = v.videoWidth || 640, h = v.videoHeight || 480;
    const lb = letterbox(w, h);
    const cv = S.prep || (S.prep = document.createElement('canvas'));
    if (cv.width !== INPUT || cv.height !== INPUT) { cv.width = INPUT; cv.height = INPUT; S.prepCtx = null; }
    const g = S.prepCtx || (S.prepCtx = cv.getContext('2d', { willReadFrequently: true }));
    g.fillStyle = 'rgb(114,114,114)';
    g.fillRect(0, 0, INPUT, INPUT);
    g.drawImage(v, lb.left, lb.top, lb.nw, lb.nh);
    S.input = toTensorData(g.getImageData(0, 0, INPUT, INPUT).data, INPUT, S.input);
    const m = S.model;
    const res = await m.run({ [m.inputNames[0]]: new window.ort.Tensor('float32', S.input, [1, 3, INPUT, INPUT]) });
    const o = res[m.outputNames[0]];
    if (!S.running) return;
    S.latestKp = decodePose(o.data, o.dims, lb, w, h);
    S.latestWH = [w, h];
    S.hasResult = true;
    S.fails = 0;
    draw(S.latestKp, w, h);
    pace(performance.now() - t0);
  } catch (e) {
    S.latestKp = null;                 // khung lỗi → coi như chưa thấy người, khung sau thử lại
    if (++S.fails >= 3 && S.ep === 'webgpu') fallbackToWasm();
  } finally {
    S.busy = false;
  }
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
  if (v && v.readyState >= 2 && S.model) {
    if (!S.busy && now - S.lastDetect >= S.detectEvery) {
      S.lastDetect = now;
      detect(v);
    }
    // Gửi đều ~5 lần/giây với kết quả mới nhất, kể cả khi máy chậm nhận dạng thưa hơn
    if (S.hasResult && now - S.lastSend >= SEND_EVERY_MS) {
      S.lastSend = now;
      sendPose(S.latestKp, S.latestWH[0], S.latestWH[1]);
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
    await loadModel();
    S.running = true;
    S.lastDetect = S.lastSend = 0;
    S.hasResult = false; S.busy = false; S.latestKp = null;
    S.detectEvery = DETECT_EVERY_MS; S.inferMs = 0; S.frames = 0; S.fpsT0 = 0;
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

const api = {
  init, onStats, start: userStart, stop: userStop, claim,
  get running() { return S.running; },
  /** Đo hiệu năng: bộ chạy (webgpu/wasm), ms mỗi lần nhận dạng, nhịp nhận dạng, số lần nhận dạng/giây. */
  get perf() { return { ep: S.ep, inferMs: Math.round(S.inferMs), detectEveryMs: S.detectEvery, fps: S.fps }; },
};
// Chạy trong trình duyệt; test (Node) chỉ import các hàm tiền/hậu xử lý ở trên
if (typeof window !== 'undefined' && typeof document !== 'undefined') {
  window.PGCam = api;
  init();
}
