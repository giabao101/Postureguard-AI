/* Chạy static/js/wake.js trong Node với micro / nhận dạng / giọng đọc / mạng GIẢ để kiểm tra luồng hội thoại
 * (tests/test_wake_siri.py gọi file này). AudioContext cố ý ở trạng thái "suspended" như khi trình duyệt chặn
 * âm thanh — đúng kịch bản lỗi gốc: phiên hội thoại vẫn phải hết giờ và nhận dạng vẫn phải bật lại.
 * In ra JSON {ok, checks:[[tên, đạt?]]}. */
'use strict';
const WAKE_JS = process.argv[2];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const checks = [];
const check = (name, ok) => checks.push([name, !!ok]);

// ── DOM tối thiểu ──
const els = {};
function el(id) {
  return els[id] || (els[id] = {
    id, className: '', textContent: '', title: '', attrs: {}, style: {},
    setAttribute(k, v) { this.attrs[k] = String(v); }, getAttribute(k) { return this.attrs[k]; },
    addEventListener() {}
  });
}
globalThis.window = globalThis;
window.location = { search: '' };
window.isSecureContext = true;
window.addEventListener = () => {};
globalThis.document = { getElementById: el, addEventListener() {}, removeEventListener() {} };
Object.defineProperty(globalThis, 'navigator', {
  configurable: true, writable: true,
  value: { mediaDevices: { getUserMedia: () => Promise.resolve({ getTracks: () => [] }) }, vibrate() {}, onLine: true }
});

// ── Giọng đọc giả: 'normal' đọc xong sau 80 ms; 'stuck' không bao giờ gọi onstart/onend ──
const log = [];
let synthCur = null;
window.speechSynthesis = {
  speaking: false, mode: 'normal',
  speak(u) {
    log.push(['speak', u.text]); this.speaking = true; synthCur = u;
    if (this.mode !== 'normal') return;
    setTimeout(() => { if (u.onstart) u.onstart(); setTimeout(() => {
      if (synthCur === u) { this.speaking = false; synthCur = null; } if (u.onend) u.onend(); }, 80); }, 10);
  },
  cancel() { const u = synthCur; this.speaking = false; synthCur = null; if (u && u.onerror) setTimeout(() => u.onerror({}), 0); },
  resume() {}
};
window.SpeechSynthesisUtterance = function (t) { this.text = t; };

// ── Nhận dạng giọng nói giả ──
let sr = null;
window.SpeechRecognition = function () {
  this.start = () => { sr = this; setTimeout(() => this.onstart && this.onstart(), 5); };
  this.abort = () => { if (sr === this) sr = null; };
};
function speak(text) {               // người dùng nói một câu (kết quả chốt)
  if (!sr || !sr.onresult) { log.push(['missed', text]); return false; }
  const res = [{ transcript: text }]; res.isFinal = true;
  sr.onresult({ results: [res] });
  return true;
}

// ── Âm thanh giả: AudioContext bị chặn (suspended) ──
let oscillators = 0;
window.MediaRecorder = function () {
  this.state = 'recording'; this.mimeType = 'audio/webm';
  this.start = () => {}; this.stop = () => { this.state = 'inactive'; if (this.onstop) this.onstop(); };
};
MediaRecorder.isTypeSupported = () => true;
window.AudioContext = function () {
  this.state = 'suspended'; this.currentTime = 0; this.destination = {};
  this.createMediaStreamSource = () => ({ connect() {} });
  this.createAnalyser = () => ({ fftSize: 1024, getFloatTimeDomainData(b) { b.fill(0.5); } });
  this.createOscillator = () => { oscillators++; return { frequency: {}, connect() {}, start() {}, stop() {} }; };
  this.createGain = () => ({ gain: { setValueAtTime() {}, exponentialRampToValueAtTime() {} }, connect() {} });
  this.resume = () => Promise.resolve(); this.close = () => {};
};

// ── Server giả (/api/voice/ask) ──
const calls = [];
globalThis.fetch = (url, opts) => {
  const body = typeof opts.body === 'string' ? JSON.parse(opts.body) : null;
  calls.push({ url, body });
  const text = (body && body.text) || '';
  const reply = { success: true, text, intent: 'question', action: 'chat_reply', reply: 'Trả lời: ' + text,
                  reply_speech: 'Trả lời: ' + text, conversation: true,
                  conversation_idle_sec: /hết giờ/.test(text) ? 1 : 28, timings: {} };
  return new Promise((resolve, reject) => setTimeout(() => {
    if (opts.signal && opts.signal.aborted) { const e = new Error('abort'); e.name = 'AbortError'; reject(e); return; }
    resolve({ ok: true, json: () => Promise.resolve(reply) });
  }, 20));
};

(async () => {
  require(WAKE_JS);
  const W = window.PGWake;
  const replies = [], states = [];
  W.init({ onReply: (t) => replies.push(t), onState: (s) => states.push(s) });
  check('trạng thái đầu là off và báo hook', states[0] === 'off');
  Object.assign(W._cfg, { srCooldownMs: 250, ttsStartMs: 300, cooldownMs: 100 });   // rút ngắn để test nhanh
  const COOL = 450;

  await W.enable();
  await sleep(30);
  check('bật mic → chế độ SpeechRecognition, đang chờ wake', W.mode === 'sr' && W.state === 'listening');

  speak('hôm nay trời đẹp quá');
  await sleep(60);
  check('ngoài phiên, câu không có wake word → không gửi gì', calls.length === 0 && !W.conversation.open);

  speak('Xin chào');
  await sleep(40);
  check('gọi tên → chuông 2 nốt + mở phiên ngay', oscillators >= 2 && W.conversation.open);
  check('gọi tên → chào lại', replies.length === 1 && log.some((l) => l[0] === 'speak'));
  await sleep(150 + COOL);
  check('nhận dạng bật lại sau khi đọc xong (dù AudioContext bị chặn)', !!sr);

  const qs = ['tư thế của tôi thế nào', 'còn cách khắc phục thì sao', 'mình nên nghỉ mấy phút'];
  for (const q of qs) {
    speak(q);
    await sleep(60);
    await sleep(150 + COOL);
  }
  check('3 câu liên tiếp trong phiên đều được gửi (không lặp wake word)',
        calls.length === 3 && calls.every((c) => c.url === '/api/voice/ask' && c.body.conversation === true));
  check('mỗi câu đều có câu trả lời', replies.length === 4);

  speak('dừng lại');
  await sleep(40);
  check('"dừng lại" chỉ dừng đọc, phiên vẫn mở, không gọi server', W.conversation.open && calls.length === 3);
  await sleep(COOL);

  speak('tạm biệt');
  await sleep(40);
  check('"tạm biệt" đóng phiên và chào', !W.conversation.open && replies.length === 5);
  await sleep(150 + COOL);

  speak('Trợ lý ơi hết giờ thử nhé');            // server trả conversation_idle_sec = 1
  await sleep(150 + COOL);
  check('wake + câu hỏi trong một hơi → trả lời', calls.length === 4 && W.conversation.open);
  await sleep(1600);
  check('im lặng quá thời gian phiên → tự đóng (tick vẫn chạy khi AudioContext suspended)', !W.conversation.open);

  window.speechSynthesis.mode = 'stuck';
  W.speak('Câu thử kẹt');
  await sleep(550);                              // ttsStartMs 300 + 150 ms chờ trước khi đọc lại
  check('TTS không bắt đầu → đọc lại 1 lần', log.filter((l) => l[1] === 'Câu thử kẹt').length === 2);
  await sleep(450);
  check('TTS kẹt → watchdog nhả, không treo ở "đang trả lời"', !W.talking && W.state !== 'speaking');
  window.speechSynthesis.mode = 'normal';
  await sleep(COOL);
  check('sau khi TTS kẹt, nhận dạng vẫn bật lại', !!sr);

  W.disable();
  const ok = checks.every((c) => c[1]);
  console.log(JSON.stringify({ ok, checks, missed: log.filter((l) => l[0] === 'missed') }));
  process.exit(0);
})().catch((e) => { console.log(JSON.stringify({ ok: false, error: String(e && e.stack || e), checks })); process.exit(0); });
