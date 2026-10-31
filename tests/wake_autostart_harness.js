/* Kịch bản tự bật trợ lý (không cần bấm nút mic), mic khung chat, backoff nhận dạng, tab ẩn, hàng đợi
 * giọng đọc dùng chung — chạy static/js/wake.js THẬT với trình duyệt giả trong Node.
 * Cách dùng: node wake_autostart_harness.js <wake.js> <kịch_bản>  → in JSON {ok, checks:[[tên, đạt?]]}
 * (tests/test_wake_autostart.py gọi từng kịch bản). */
'use strict';
const WAKE_JS = process.argv[2];
const SCENARIO = process.argv[3];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const checks = [];
const check = (name, ok) => checks.push([name, !!ok]);

// ── Trình duyệt giả ──────────────────────────────────────────────────────────
function makeTarget() {
  const map = {};
  return {
    listeners: map,
    addEventListener(t, fn) { (map[t] = map[t] || []).push(fn); },
    removeEventListener(t, fn) { map[t] = (map[t] || []).filter((f) => f !== fn); },
    dispatch(t, ev) { (map[t] || []).slice().forEach((fn) => fn(ev || { type: t })); },
    count(t) { return (map[t] || []).length; }
  };
}
const els = {};
function el(id) {
  return els[id] || (els[id] = {
    id, className: '', textContent: '', title: '', attrs: {}, style: {}, ...makeTarget(),
    setAttribute(k, v) { this.attrs[k] = String(v); }, getAttribute(k) { return this.attrs[k]; }
  });
}
const doc = makeTarget();
doc.getElementById = el;
doc.hidden = false;
const win = makeTarget();
globalThis.window = globalThis;
window.addEventListener = win.addEventListener; window.removeEventListener = win.removeEventListener;
window.location = { search: '' };
window.isSecureContext = true;
globalThis.document = doc;

const storage = {};
globalThis.localStorage = { getItem: (k) => (k in storage ? storage[k] : null), setItem: (k, v) => { storage[k] = String(v); } };

let gumCalls = 0;
const perm = { state: 'prompt', onchange: null };
Object.defineProperty(globalThis, 'navigator', {
  configurable: true, writable: true,
  value: {
    mediaDevices: { getUserMedia: () => { gumCalls++; return perm.state === 'denied'
      ? Promise.reject(Object.assign(new Error('x'), { name: 'NotAllowedError' }))
      : Promise.resolve({ getTracks: () => [{ stop() {} }] }); } },
    permissions: { query: () => Promise.resolve(perm) },
    userActivation: { hasBeenActive: true },
    userAgent: 'Mozilla/5.0 (Windows NT 10.0) Chrome/130',
    vibrate() {}, onLine: true
  }
});

const spoken = [];
let synthCur = null;
window.speechSynthesis = {
  speaking: false,
  speak(u) { spoken.push(u.text); this.speaking = true; synthCur = u;
    setTimeout(() => { if (u.onstart) u.onstart(); setTimeout(() => {
      if (synthCur === u) { this.speaking = false; synthCur = null; } if (u.onend) u.onend(); }, 60); }, 5); },
  cancel() { const u = synthCur; this.speaking = false; synthCur = null; if (u && u.onerror) setTimeout(() => u.onerror({}), 0); },
  resume() {}
};
window.SpeechSynthesisUtterance = function (t) { this.text = t; };

// Nhận dạng giả: srMode 'ok' chạy tới khi bị huỷ; 'quickfail' tự kết thúc ngay sau khi bật
let sr = null, srStarts = [], srMode = 'ok';
window.SpeechRecognition = function () {
  const self = this;
  this.start = () => {
    sr = self; srStarts.push(Date.now());
    setTimeout(() => { if (self.onstart) self.onstart(); }, 2);
    if (srMode === 'quickfail') setTimeout(() => { if (sr === self) sr = null; if (self.onend) self.onend(); }, 10);
  };
  this.abort = () => { if (sr === self) sr = null; };
};
function srSay(text, final) {
  if (!sr || !sr.onresult) return false;
  const res = [{ transcript: text }]; res.isFinal = final !== false;
  sr.onresult({ results: [res] });
  return true;
}

// Recorder giả: dừng thì trả đúng một chunk `blobSize` byte (như trình duyệt thật), rồi onstop
let recStarts = 0, recStops = 0, blobSize = 2000, supported = null;
window.MediaRecorder = function (stream, opts) {
  this.state = 'recording'; this.mimeType = (opts && opts.mimeType) || 'audio/webm';
  this.start = () => { recStarts++; };
  this.stop = () => {
    recStops++; this.state = 'inactive';
    if (this.ondataavailable) this.ondataavailable({ data: new Blob([new Uint8Array(blobSize)], { type: this.mimeType }) });
    if (this.onstop) this.onstop();
  };
};
MediaRecorder.isTypeSupported = (t) => !supported || supported.indexOf(t) >= 0;
// Âm lượng micro điều khiển được; AudioContext có thể bị treo (điện thoại chưa chạm màn hình)
let micLevel = 0.001, ctxStart = 'running', resumeWorks = true, lastCtx = null;
window.AudioContext = function () {
  lastCtx = this;
  this.state = ctxStart; this.currentTime = 0; this.destination = {};
  this.createMediaStreamSource = () => ({ connect() {} });
  this.createAnalyser = () => ({ fftSize: 1024, getFloatTimeDomainData(b) { b.fill(micLevel); } });
  this.createOscillator = () => ({ frequency: {}, connect() {}, start() {}, stop() {} });
  this.createGain = () => ({ gain: { setValueAtTime() {}, exponentialRampToValueAtTime() {} }, connect() {} });
  this.resume = () => { if (resumeWorks) this.state = 'running'; return Promise.resolve(); }; this.close = () => {};
};

const fetches = [];
let fetchDelay = 20;
globalThis.fetch = (url, opts) => {
  const body = typeof opts.body === 'string' ? JSON.parse(opts.body) : null;
  const headers = opts.headers || {};
  const rec = { url, body, signal: opts.signal, headers, bytes: opts.body && opts.body.size };
  fetches.push(rec);
  const text = (body && body.text) || '';
  // /api/voice/turn ngoài phiên (không X-Conversation, không X-Skip-Wake) → server không thấy tên gọi
  const noWake = /voice\/turn/.test(url) && !headers['X-Conversation'] && !headers['X-Skip-Wake'];
  return new Promise((resolve, reject) => {
    const done = () => resolve({ ok: true, status: 200, json: () => Promise.resolve(noWake
      ? { success: true, text: 'nói vu vơ', intent: 'none', reply: '', conversation: false, timings: {} }
      : { success: true, text, intent: 'question',
      action: 'chat_reply', reply: 'Trả lời: ' + text, reply_speech: 'Trả lời: ' + text, conversation: true,
      conversation_idle_sec: 28, timings: {} }) });
    const t = setTimeout(done, fetchDelay);
    if (opts.signal) opts.signal.addEventListener('abort', () => {
      clearTimeout(t); const e = new Error('abort'); e.name = 'AbortError'; reject(e); });
  });
};

// ── Kịch bản ─────────────────────────────────────────────────────────────────
const banners = [], states = [], replies = [];
const ANDROID = 'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36';
const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 Version/17.5 Mobile/15E148 Safari/604.1';
/** Người dùng nói một câu: mức âm `lv` trong `ms`, rồi im lặng đủ để VAD chốt câu. */
async function talk(ms, lv) {
  micLevel = lv || 0.05; await sleep(ms);
  micLevel = 0.001; await sleep(1000);
}
const turnFetches = () => fetches.filter((f) => /voice\/turn/.test(f.url));
/** Chờ điều kiện đúng (tối đa ms) — tránh chập chờn khi máy chạy test đang bận. */
async function waitFor(cond, ms) {
  const t0 = Date.now();
  while (!cond() && Date.now() - t0 < (ms || 1500)) await sleep(25);
  return cond();
}
async function boot(opts) {
  Object.assign(perm, { state: opts.perm || 'prompt' });
  if (opts.stored !== undefined) storage.pg_wake_on = opts.stored;
  if (opts.ua) navigator.userAgent = opts.ua;
  require(WAKE_JS);
  const W = window.PGWake;
  W.init({ onBanner: (k) => banners.push(k), onState: (s, label) => states.push(s + ':' + label),
           onReply: (t) => replies.push(t) });
  Object.assign(W._cfg, { srCooldownMs: 120, cooldownMs: 60, ttsStartMs: 400, vadCalibMs: 100 });
  await sleep(40);
  return W;
}

const scenarios = {
  // ── Điện thoại ────────────────────────────────────────────────────────────
  async androidVad() {
    const W = await boot({ perm: 'granted', ua: ANDROID });
    await sleep(200);
    check('Android: có SpeechRecognition nhưng nghe bằng VAD (SR không dùng chung micro)', W.enabled && W.mode === 'vad' && !sr);
    check('Android: ghi âm webm', /webm/.test(W.debugInfo().mime));
    await talk(900);
    await waitFor(() => turnFetches().length === 1);
    const f = turnFetches();
    check('nói câu ngắn ngoài phiên → gửi 1 bản ghi đi tìm wake word', f.length === 1 && f[0].bytes >= 300 &&
          !f[0].headers['X-Conversation'] && /audio\/webm/.test(f[0].headers['Content-Type']));
    check('server không thấy tên gọi → im lặng, không treo "Đang nghĩ…"', W.state === 'listening' && !replies.length);
    await talk(5200);                                     // nói dài 5,2 s → không thể là "Xin chào"
    check('câu dài ngoài phiên → không gửi (không request rác)', turnFetches().length === 1 && W.debugInfo().câu_bỏ_qua >= 1);
    await talk(700);
    await talk(700);                                      // 2 câu sát nhau (< 2,5 s)
    check('ngoài phiên tối đa 1 lần gửi / 2,5 s', turnFetches().length <= 2);
  },
  async iosMp4() {
    supported = ['audio/mp4', 'audio/webm'];
    const W = await boot({ perm: 'granted', ua: IPHONE });
    await sleep(200);
    check('iPhone: nghe bằng VAD, ghi âm audio/mp4', W.mode === 'vad' && W.debugInfo().mime === 'audio/mp4' &&
          W.debugInfo().thiết_bị === 'iOS');
    await talk(900);
    await waitFor(() => turnFetches().length === 1);
    const f = turnFetches();
    check('gửi đúng Content-Type audio/mp4', f.length === 1 && f[0].headers['Content-Type'] === 'audio/mp4');
  },
  async suspendedCtx() {
    ctxStart = 'suspended'; resumeWorks = false;
    const W = await boot({ perm: 'granted', ua: ANDROID });
    await sleep(2000);
    check('AudioContext bị treo → nhắc chạm màn hình (không im lặng "Đang nghe")', banners.indexOf('tap') >= 0);
    await talk(900);
    check('khi treo, không gửi gì', turnFetches().length === 0);
    resumeWorks = true;                                   // người dùng chạm → resume được
    lastCtx.resume();
    await sleep(400);
    check('chạm xong → hết nhắc, nghe lại bình thường', banners[banners.length - 1] === '');
    await talk(900);
    check('sau khi chạm, nói được', await waitFor(() => turnFetches().length === 1));
  },
  async deadMic() {
    micLevel = 0;
    const W = await boot({ perm: 'granted', ua: ANDROID });
    W._cfg.deadMicMs = 800;
    await sleep(1400);
    check('micro không gửi âm thanh → "Không nghe thấy micro — chạm để thử lại"',
          W.state === 'error' && /Không nghe thấy micro/.test(states[states.length - 1]) && banners.indexOf('dead') >= 0);
    micLevel = 0.001;
    const before = gumCalls;
    await W.retry();
    await sleep(300);
    check('nút "Thử lại" xin lại micro và nghe tiếp', gumCalls === before + 1 && W.enabled && W.state === 'listening');
  },
  async srDeaf() {
    const W = await boot({ perm: 'granted' });             // máy tính: SR
    W._cfg.deafSpeechMs = 1500;
    await sleep(200);
    check('máy tính: nghe bằng SpeechRecognition', W.mode === 'sr');
    await talk(900);                                      // SR không ra chữ nào
    await talk(900);
    check('SR "điếc" (VAD nghe thấy nói, SR im) → tự chuyển VAD, câu vừa nói được gửi đi',
          await waitFor(() => W.mode === 'vad' && turnFetches().length === 1));
  },
  async ptt() {
    const W = await boot({ perm: 'granted', ua: ANDROID });
    await sleep(200);
    W.pttStart();
    await sleep(30);
    check('giữ nút → đang ghi', W.debugInfo().engine === 'PTT' && W.state === 'recording');
    await sleep(500);
    W.pttStop();
    await sleep(80);
    const f = turnFetches();
    check('thả nút → gửi /api/voice/turn với X-Conversation: 1 + X-Skip-Wake: 1',
          f.length === 1 && f[0].headers['X-Conversation'] === '1' && f[0].headers['X-Skip-Wake'] === '1');
    await sleep(200);
    check('có câu trả lời và mở phiên hỏi tiếp', replies.length === 1 && W.conversation.open);
    W.pttStart(); await sleep(100); W.pttStop(); await sleep(60);
    check('giữ quá ngắn → không gửi, nhắc giữ lâu hơn', turnFetches().length === 1 &&
          /Giữ lâu hơn/.test(states[states.length - 1]));
  },
  async tinyBlob() {
    blobSize = 100;
    const W = await boot({ perm: 'granted', ua: ANDROID });
    await sleep(200);
    W.pttStart(); await sleep(500); W.pttStop(); await sleep(150);
    check('bản ghi < 300 byte → không gửi, báo lỗi rõ', turnFetches().length === 0 &&
          /byte/.test(W.debugInfo().lỗi_gần_nhất || ''));
    check('trong phiên → nói xin lỗi, không im lặng', replies.some((t) => /chưa nghe rõ/.test(t)));
  },
  async quietGate() {
    const W = await boot({ perm: 'granted', ua: ANDROID });
    await sleep(200);
    await talk(350);                                      // tiếng ngắn (thở / gõ bàn) < 600 ms
    check('tiếng ngắn < 600 ms → KHÔNG gửi lên server (không cho Whisper "ảo giác")', turnFetches().length === 0);
    check('báo "Chưa nghe thấy giọng nói"', states.some((s) => /Chưa nghe thấy giọng nói/.test(s)));
    await talk(900);
    check('câu nói thật vẫn được gửi', await waitFor(() => turnFetches().length === 1));
  },
  // ── Máy tính ─────────────────────────────────────────────────────────────
  async srNoText() {
    // Nguyên nhân gốc "Hãy subscribe cho kênh…": trong phiên, VAD bắt tiếng gõ phím mà SR không ra chữ nào
    // → trước đây vẫn gửi đoạn gần im lặng cho Whisper. Giờ: SR không nghe ra chữ → không gửi.
    const W = await boot({ perm: 'granted' });
    srSay('Xin chào');
    await sleep(400);
    check('đang trong phiên (máy tính, SR)', W.conversation.open && W.mode === 'sr');
    await talk(900);                                      // VAD thấy "tiếng", SR im lặng
    await sleep(800);                                     // quá thời gian chờ chữ (graceMs)
    check('SR không ra chữ → KHÔNG gửi âm thanh cho Whisper', turnFetches().length === 0 && fetches.length === 0);
    srSay('tư thế của tôi thế nào');
    check('nói thật (SR ra chữ) vẫn trả lời bình thường', await waitFor(() => fetches.length === 1));
  },
  async granted() {
    const W = await boot({ perm: 'granted' });
    check('quyền đã cấp → tự bật NGAY, không cần bấm nút mic', W.enabled && gumCalls === 1);
    check('đang nghe bằng SpeechRecognition', W.mode === 'sr' && W.state === 'listening' && !!sr);
    check('không hiện dải nhắc', !banners.filter(Boolean).length);
    srSay('Xin chào');
    await sleep(30);
    check('nói "Xin chào" là mở phiên (không bấm gì)', W.conversation.open && spoken.length === 1);
  },
  async prompt() {
    const W = await boot({ perm: 'prompt' });
    check('chưa có quyền → KHÔNG xin quyền ngay', gumCalls === 0 && !W.enabled);
    check('trạng thái "cần quyền micro" + dải nhắc', W.state === 'needperm' && banners.indexOf('arm') >= 0);
    check('chờ thao tác đầu tiên: pointerdown/touchstart/keydown/scroll',
          doc.count('pointerdown') >= 1 && doc.count('touchstart') >= 1 && doc.count('keydown') >= 1 && win.count('scroll') >= 1);
    perm.state = 'granted';
    win.dispatch('scroll');
    await sleep(20);
    check('một thao tác bất kỳ (cuộn trang) → tự bật', W.enabled && gumCalls === 1);
    check('dải nhắc tự ẩn sau khi bật', banners[banners.length - 1] === '');
    doc.dispatch('pointerdown'); doc.dispatch('keydown');
    await sleep(20);
    check('chỉ chạy MỘT lần (gỡ listener, không xin mic lần 2)',
          gumCalls === 1 && win.count('scroll') === 0 && doc.count('touchstart') === 0);
    srSay('Hello');
    await sleep(30);
    check('nói "Hello" → trợ lý đáp', W.conversation.open && spoken.length === 1);
  },
  async denied() {
    const W = await boot({ perm: 'denied' });
    check('bị chặn → không bật, báo lỗi micro + dải hướng dẫn', !W.enabled && W.state === 'error' &&
          banners.indexOf('denied') >= 0 && gumCalls === 0);
  },
  async alwaysOn() {
    // bản trước từng lưu "đã tắt" → giờ bỏ qua, vào trang là trợ lý tự sẵn sàng
    const W = await boot({ perm: 'granted', stored: '0' });
    check('vào trang luôn tự bật (kể cả từng bị tắt ở bản trước)', W.enabled && gumCalls === 1 && W.state === 'listening');
    el('wpill').dispatch('click');
    el('wpill').dispatch('keydown', { key: 'Enter', preventDefault() {} });
    await W.toggle();                                   // tên API cũ — giờ chỉ bật
    await sleep(20);
    check('chạm pill mic / gọi toggle() KHÔNG tắt trợ lý', W.enabled && gumCalls === 1 && !!sr);
  },
  async manualMic() {
    const W = await boot({ perm: 'granted' });
    srSay('Xin chào');
    await sleep(250);                                   // chào xong + hết thời gian chống tự nghe
    fetchDelay = 400;
    srSay('tư thế của tôi thế nào');
    await sleep(30);
    const pending = fetches[fetches.length - 1];
    const recBefore = recStarts;
    W.pause('manual-mic');
    await sleep(60);
    check('bấm mic chat → huỷ lượt wake đang chờ (AbortController)', pending && pending.signal.aborted);
    check('bấm mic chat → dừng nhận dạng + recorder (không 2 luồng ghi âm)', !sr && recStarts === recBefore);
    check('trạng thái "Tạm dừng"', W.state === 'paused');
    await sleep(500);
    check('câu trả lời của lượt bị huỷ không được đọc', !spoken.some((t) => /tư thế của tôi/.test(t)));
    W.resume('manual-mic');
    await sleep(250);
    check('gửi xong → resume: recorder + nhận dạng chạy lại', recStarts > recBefore && !!sr && W.state !== 'paused');
  },
  async backoff() {
    srMode = 'quickfail';
    const W = await boot({ perm: 'granted' });
    W._cfg.srBackoffMs = [30, 100, 300];               // tỉ lệ như 300 ms → 1 s → 3 s, rút ngắn cho test
    const toVad = await waitFor(() => W.mode === 'vad', 3000);
    const gaps = srStarts.slice(1).map((t, i) => t - srStarts[i]);
    check('nhận dạng chết sớm → tự bật lại có lùi dần', gaps.length >= 3 && gaps[1] >= 90 && gaps[2] >= 280);
    check('5 lần hỏng liên tiếp → chuyển sang VAD (vẫn nghe được)', toVad && W.enabled);
  },
  async noSpeech() {
    const W = await boot({ perm: 'granted' });
    W._cfg.srQuickFailMs = 50;
    await sleep(80);
    const r = sr, before = srStarts.length;
    r.onerror({ error: 'no-speech' }); sr = null; r.onend();
    await sleep(W._cfg.srBackoffMs[0] + 80);
    check("'no-speech' không làm nhận dạng dừng hẳn — bật lại ngay", srStarts.length === before + 1 && !!sr);
    check("'no-speech' không bị tính là lỗi", W.debugInfo().nhận_dạng_lỗi_liên_tiếp === 0 && W.mode === 'sr');
    const r2 = sr;
    r2.onerror({ error: 'aborted' }); sr = null; r2.onend();
    await sleep(W._cfg.srBackoffMs[0] + 80);
    check("'aborted' cũng chỉ bật lại", !!sr && W.mode === 'sr');
    sr.onerror({ error: 'not-allowed' });
    check("'not-allowed' → dừng nhận dạng, dùng VAD", W.mode === 'vad');
  },
  async hidden() {
    const W = await boot({ perm: 'granted' });
    doc.hidden = true; doc.dispatch('visibilitychange');
    await sleep(60);
    check('tab ẩn → tạm dừng', W.state === 'paused' && !sr);
    await sleep(300);
    doc.hidden = false; doc.dispatch('visibilitychange');
    await sleep(250);
    check('quay lại tab → nghe tiếp', W.enabled && !!sr && W.state === 'listening');
    srSay('Xin chào');
    await sleep(30);
    check('sau khi quay lại vẫn gọi được', W.conversation.open);
  },
  async alertQueue() {
    const W = await boot({ perm: 'granted' });
    // câu trả lời dài → hàng đợi tách thành 2 đoạn (≤ 180 ký tự / đoạn)
    const s1 = 'Đoạn một ' + 'nói về tư thế ngồi '.repeat(6).trim() + '.';
    const s2 = 'Đoạn hai ' + 'nói về cách nghỉ ngơi '.repeat(5).trim() + '.';
    const alert = 'Bạn đang nghiêng đầu sang trái, giữ đầu thẳng lại nhé.';
    W.speak(s1 + ' ' + s2);
    W.speak('Trả lời thứ hai.');
    await sleep(10);
    const srWhileSpeaking = !!sr;
    W.speak(alert, { priority: 'alert' });
    await sleep(900);
    check('cảnh báo chèn SAU câu đang đọc, TRƯỚC câu trả lời đang chờ (không cắt lời)',
          JSON.stringify(spoken) === JSON.stringify([s1, s2, alert, 'Trả lời thứ hai.']));
    check('khi máy đọc, nhận dạng tắt (không tự nghe chính mình)', !srWhileSpeaking);
    spoken.length = 0;
    srSay('mình đang nói dở', false);                 // người dùng đang nói (kết quả tạm)
    const t0 = Date.now();
    W.speak('Bạn đang gù lưng, ngồi thẳng lên và thả lỏng vai nhé.', { priority: 'alert' });
    while (!spoken.length && Date.now() - t0 < 3000) await sleep(20);
    const waited = Date.now() - t0;
    check('người dùng đang nói → hoãn cảnh báo (≥ 0,6 s, tối đa 2 s)', spoken.length === 1 && waited >= 600 && waited <= 2300);
  }
};

(async () => {
  try {
    await scenarios[SCENARIO]();
    if (window.PGWake && window.PGWake.enabled) window.PGWake.disable();
    console.log(JSON.stringify({ ok: checks.length > 0 && checks.every((c) => c[1]), checks }));
  } catch (e) {
    console.log(JSON.stringify({ ok: false, error: String((e && e.stack) || e), checks }));
  }
  process.exit(0);
})();
