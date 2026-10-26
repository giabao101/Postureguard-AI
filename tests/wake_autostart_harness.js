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

let recStarts = 0, recStops = 0;
window.MediaRecorder = function () {
  this.state = 'recording'; this.mimeType = 'audio/webm';
  this.start = () => { recStarts++; };
  this.stop = () => { recStops++; this.state = 'inactive'; if (this.onstop) this.onstop(); };
};
MediaRecorder.isTypeSupported = () => true;
window.AudioContext = function () {
  this.state = 'running'; this.currentTime = 0; this.destination = {};
  this.createMediaStreamSource = () => ({ connect() {} });
  this.createAnalyser = () => ({ fftSize: 1024, getFloatTimeDomainData(b) { b.fill(0.001); } });
  this.createOscillator = () => ({ frequency: {}, connect() {}, start() {}, stop() {} });
  this.createGain = () => ({ gain: { setValueAtTime() {}, exponentialRampToValueAtTime() {} }, connect() {} });
  this.resume = () => Promise.resolve(); this.close = () => {};
};

const fetches = [];
let fetchDelay = 20;
globalThis.fetch = (url, opts) => {
  const body = typeof opts.body === 'string' ? JSON.parse(opts.body) : null;
  const rec = { url, body, signal: opts.signal };
  fetches.push(rec);
  const text = (body && body.text) || '';
  return new Promise((resolve, reject) => {
    const done = () => resolve({ ok: true, json: () => Promise.resolve({ success: true, text, intent: 'question',
      action: 'chat_reply', reply: 'Trả lời: ' + text, reply_speech: 'Trả lời: ' + text, conversation: true,
      conversation_idle_sec: 28, timings: {} }) });
    const t = setTimeout(done, fetchDelay);
    if (opts.signal) opts.signal.addEventListener('abort', () => {
      clearTimeout(t); const e = new Error('abort'); e.name = 'AbortError'; reject(e); });
  });
};

// ── Kịch bản ─────────────────────────────────────────────────────────────────
const banners = [], states = [];
async function boot(opts) {
  Object.assign(perm, { state: opts.perm || 'prompt' });
  if (opts.stored !== undefined) storage.pg_wake_on = opts.stored;
  require(WAKE_JS);
  const W = window.PGWake;
  W.init({ onBanner: (k) => banners.push(k), onState: (s) => states.push(s), onReply: () => {} });
  Object.assign(W._cfg, { srCooldownMs: 120, cooldownMs: 60, ttsStartMs: 400 });
  await sleep(40);
  return W;
}

const scenarios = {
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
    await sleep(1200);
    const gaps = srStarts.slice(1).map((t, i) => t - srStarts[i]);
    check('nhận dạng chết sớm → tự bật lại có lùi dần', gaps.length >= 3 && gaps[1] >= 90 && gaps[2] >= 280);
    check('5 lần hỏng liên tiếp → chuyển sang VAD (vẫn nghe được)', W.mode === 'vad' && W.enabled);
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
