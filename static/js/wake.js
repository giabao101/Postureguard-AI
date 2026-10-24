/* wake.js — Hội thoại rảnh tay kiểu Siri cho PostureGuard
 * ─────────────────────────────────────────────────────────────────────────────
 * Luồng: mic → VAD (năng lượng RMS + ngưỡng nhiễu tự thích nghi) → ghi âm
 *        → POST /api/voice/turn (server lo Whisper + wake word + ý định + LLM)
 *        → đọc trả lời bằng TTS theo HÀNG ĐỢI → cửa sổ hỏi tiếp 6s (không cần wake word).
 *
 * Chống tự nghe:
 *   • Không bắt đầu câu mới khi TTS (của mình hay của dashboard) đang phát.
 *   • Sau khi TTS dừng: chờ 1,5s và bỏ đoạn đã ghi trong lúc TTS phát.
 *   • Ngắt lời (barge-in): người dùng nói TO hơn ngưỡng trong ~260ms → dừng TTS, nghe ngay.
 *
 * Không cắt mất âm đầu wake word: MediaRecorder chạy liên tục và được khởi động lại
 * sau mỗi ~1,5s im lặng, nên bản ghi luôn có sẵn phần "đệm trước" (pre-roll).
 *
 * API: PGWake.init(hooks), PGWake.toggle(), PGWake.enable(), PGWake.disable(),
 *      PGWake.pause(lý_do), PGWake.resume(lý_do), PGWake.speak(text), PGWake.metrics
 */
(function () {
  'use strict';

  var CFG = {
    frameMs: 30,          // chu kỳ đo âm lượng
    startMs: 150,         // nói liên tục bao lâu thì coi là bắt đầu câu
    endSilenceMs: 750,    // im lặng bao lâu thì coi là nói xong
    maxUtterMs: 9000,     // câu dài nhất
    minUtterMs: 400,      // ngắn hơn → bỏ (tiếng ho, gõ bàn)
    prerollMs: 1500,      // khởi động lại recorder sau chừng này im lặng
    cooldownMs: 1500,     // nghỉ sau khi TTS dừng
    bargeFactor: 3.5,     // ngắt lời: to hơn nhiễu nền bao nhiêu lần
    bargeMinRms: 0.07,
    bargeMs: 260,
    followupMs: 6000
  };

  var STATE_TEXT = {
    off: 'Mic tắt — chạm để bật trợ lý giọng nói',
    starting: 'Đang bật micro…',
    listening: 'Đang nghe — nói "Xin chào" hoặc "Trợ lý ơi"',
    followup: 'Mình nghe tiếp đây, bạn cứ hỏi…',
    recording: 'Đang nghe bạn nói…',
    processing: 'Đang nghĩ…',
    speaking: 'Đang trả lời (nói to để ngắt lời)',
    paused: 'Tạm dừng nghe',
    offline: 'Mất kết nối — sẽ tự thử lại',
    error: 'Micro gặp lỗi'
  };
  var STATE_CLASS = {
    off: 'pill', starting: 'pill p-a', listening: 'pill p-g', followup: 'pill p-g',
    recording: 'pill p-a', processing: 'pill p-a', speaking: 'pill p-a', paused: 'pill',
    offline: 'pill p-r', error: 'pill p-r'
  };

  var S = {
    enabled: false, state: 'off', hooks: {}, pauses: {},
    stream: null, ctx: null, analyser: null, buf: null, timer: null,
    rec: null, recStart: 0, mime: '',
    noise: 0.01, speechMs: 0, silenceMs: 0, inUtter: false, uttStart: 0,
    busy: false, ttsQueue: [], ttsActive: false, ttsEndAt: 0, loudMs: 0, currentUtter: null,
    followUntil: 0, lastText: '', lastTextAt: 0, pendingTurn: null,
    sessionId: 'voice-' + Math.random().toString(36).slice(2, 10),
    metrics: []
  };

  function now() { return performance.now(); }
  function $(id) { return id ? document.getElementById(id) : null; }

  function setState(st, detail) {
    if (S.state === st && !detail) return;
    S.state = st;
    var pill = $(S.hooks.pill || 'wpill'), txt = $(S.hooks.pillText || 'wpt');
    if (pill) {
      pill.className = STATE_CLASS[st] || 'pill';
      pill.setAttribute('aria-pressed', S.enabled ? 'true' : 'false');
    }
    if (txt) txt.textContent = detail || STATE_TEXT[st] || st;
  }

  function store(key, val) {
    try { if (val === undefined) return localStorage.getItem(key); localStorage.setItem(key, val); }
    catch (e) { return null; }
  }

  function micErrorText(err) {
    if (!window.isSecureContext) return 'Micro chỉ chạy qua HTTPS hoặc localhost. Bạn mở bằng link https:// nhé.';
    var n = (err && err.name) || '';
    if (n === 'NotAllowedError' || n === 'SecurityError' || n === 'PermissionDeniedError')
      return 'Bạn chưa cho phép micro. Bấm biểu tượng ổ khoá cạnh thanh địa chỉ → cho phép Micro → bấm lại nút mic.';
    if (n === 'NotFoundError' || n === 'OverconstrainedError' || n === 'DevicesNotFoundError')
      return 'Không tìm thấy micro trên thiết bị này.';
    if (n === 'NotReadableError' || n === 'TrackStartError')
      return 'Micro đang bị ứng dụng khác dùng, bạn tắt ứng dụng đó rồi thử lại nhé.';
    return 'Không bật được micro (' + (n || 'lỗi lạ') + ').';
  }

  function pickMime() {
    if (!window.MediaRecorder || typeof MediaRecorder.isTypeSupported !== 'function') return '';
    var types = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'];
    for (var i = 0; i < types.length; i++) if (MediaRecorder.isTypeSupported(types[i])) return types[i];
    return '';
  }

  // ── RECORDER LIÊN TỤC ──────────────────────────────────────────────────────
  function startRecorder() {
    if (!S.stream) return;
    var rec;
    try { rec = S.mime ? new MediaRecorder(S.stream, { mimeType: S.mime }) : new MediaRecorder(S.stream); }
    catch (e) { rec = new MediaRecorder(S.stream); }
    rec._chunks = [];
    rec._keep = false;
    rec.ondataavailable = function (e) { if (e.data && e.data.size) rec._chunks.push(e.data); };
    rec.onstop = function () {
      if (rec._keep && rec._chunks.length) {
        var blob = new Blob(rec._chunks, { type: rec.mimeType || S.mime || 'audio/webm' });
        sendTurn(blob, rec._vadMs || 0);
      }
      rec._chunks = [];
    };
    try { rec.start(250); } catch (e) { console.warn('[Wake] Không khởi động được recorder:', e); return; }
    S.rec = rec;
    S.recStart = now();
  }

  function restartRecorder(keep, vadMs) {
    var old = S.rec;
    S.rec = null;
    if (old && old.state !== 'inactive') {
      old._keep = !!keep;
      old._vadMs = vadMs;
      try { old.stop(); } catch (e) {}
    }
    if (S.enabled) startRecorder();
  }

  // ── VÒNG ĐO ÂM LƯỢNG ───────────────────────────────────────────────────────
  function rms() {
    S.analyser.getFloatTimeDomainData(S.buf);
    var sum = 0;
    for (var i = 0; i < S.buf.length; i++) sum += S.buf[i] * S.buf[i];
    return Math.sqrt(sum / S.buf.length);
  }

  function externallyBusy() {
    if (window._isRecordingAudio) return true;           // đang dùng nút mic thủ công
    for (var k in S.pauses) if (S.pauses[k]) return true;
    return false;
  }

  function ttsBusy() {
    return S.ttsActive || !!(window.speechSynthesis && window.speechSynthesis.speaking);
  }

  function tick() {
    if (!S.enabled || !S.analyser) return;
    if (S.ctx && S.ctx.state === 'suspended') return;
    var level = rms(), t = now(), frame = CFG.frameMs;

    if (ttsBusy()) {
      if (!S.ttsActive) S.extTts = true;      // TTS của dashboard (lời nhắc, trả lời chat)
      if (level > Math.max(CFG.bargeMinRms, S.noise * CFG.bargeFactor)) {
        S.loudMs += frame;
        if (S.loudMs >= CFG.bargeMs) bargeIn();
      } else {
        S.loudMs = 0;
      }
      if (S.state !== 'speaking') setState('speaking');
      return;
    }
    S.loudMs = 0;
    if (S.extTts) {                           // TTS bên ngoài vừa dừng → cooldown + bỏ đoạn ghi lẫn
      S.extTts = false;
      S.ttsEndAt = t;
      restartRecorder(false);
      return;
    }

    if (externallyBusy()) { if (S.state !== 'paused') setState('paused'); return; }
    if (S.busy) return;
    if (t - S.ttsEndAt < CFG.cooldownMs) return;

    if (!S.inUtter) {
      if (level < S.noise * 2.5) S.noise = Math.min(0.05, Math.max(0.002, S.noise * 0.96 + level * 0.04));
      var thr = Math.max(0.015, S.noise * 3);
      if (level > thr) {
        S.speechMs += frame;
        if (S.speechMs >= CFG.startMs) {
          S.inUtter = true;
          S.uttStart = t - S.speechMs;
          S.silenceMs = 0;
          setState('recording');
        }
      } else {
        S.speechMs = 0;
        if (t - S.recStart > CFG.prerollMs) restartRecorder(false);
        setState(t < S.followUntil ? 'followup' : 'listening');
      }
      return;
    }

    var thrEnd = Math.max(0.012, S.noise * 2.2);
    S.silenceMs = level > thrEnd ? 0 : S.silenceMs + frame;
    var dur = t - S.uttStart;
    if (S.silenceMs >= CFG.endSilenceMs || dur > CFG.maxUtterMs) {
      S.inUtter = false;
      S.speechMs = 0;
      if (dur - S.silenceMs < CFG.minUtterMs) { restartRecorder(false); return; }
      S.busy = true;
      setState('processing');
      restartRecorder(true, S.silenceMs);
    }
  }

  function bargeIn() {
    console.log('[Wake] Ngắt lời — dừng TTS');
    S.ttsQueue = [];
    S.ttsActive = false;
    S.currentUtter = null;
    try { window.speechSynthesis.cancel(); } catch (e) {}
    S.ttsEndAt = 0;
    S.followUntil = now() + CFG.followupMs;
    restartRecorder(false);           // bỏ phần ghi lẫn tiếng TTS
    S.inUtter = true;
    S.uttStart = now() - CFG.bargeMs;
    S.silenceMs = 0;
    setState('recording');
  }

  // ── GỬI MỘT LƯỢT ───────────────────────────────────────────────────────────
  function sendTurn(blob, vadMs) {
    if (!blob || blob.size < 300) { S.busy = false; return; }
    var headers = {
      'Content-Type': blob.type || 'audio/webm',
      'X-Session-Id': S.sessionId,
      'X-Client-Timing': String(Math.round(vadMs || 0))
    };
    var inFollowup = now() < S.followUntil;
    if (inFollowup) headers['X-Followup'] = '1';
    if (S.hooks.readMath && S.hooks.readMath()) headers['X-Read-Math'] = '1';
    var t0 = now();
    fetch((S.hooks.apiBase || '') + '/api/voice/turn', { method: 'POST', headers: headers, body: blob })
      .then(function (r) { return r.json(); })
      .then(function (res) { handleTurn(res, now() - t0, inFollowup); })
      .catch(function (err) {
        console.warn('[Wake] Lỗi mạng:', err);
        S.busy = false;
        setState('offline');
        setTimeout(function () { if (S.state === 'offline') setState('listening'); }, 4000);
      });
  }

  function handleTurn(res, netMs, inFollowup) {
    S.busy = false;
    if (!res) return;
    if (!res.success) {
      if (inFollowup && res.error) say(res.error, null);
      return;
    }
    if (res.intent === 'none' || (!res.reply && !res.action)) return;   // không có wake word → im lặng
    var t = now();
    if (res.text && res.text === S.lastText && t - S.lastTextAt < CFG.cooldownMs) return;
    S.lastText = res.text || '';
    S.lastTextAt = t;

    var m = res.timings || {};
    var entry = { lúc: new Date().toLocaleTimeString('vi-VN'), ý_định: res.intent,
                  vad_ms: m.vad_ms, stt_ms: m.stt_ms, llm_ms: m.llm_ms, server_ms: m.total_ms,
                  mạng_ms: Math.max(0, Math.round(netMs - (m.total_ms || 0))), tts_ms: null, tổng_ms: null };
    S.metrics.push(entry);
    if (S.metrics.length > 50) S.metrics.shift();

    if (res.text && S.hooks.onUserText) S.hooks.onUserText(res.text);
    if (res.action && S.hooks.onAction) {
      try { S.hooks.onAction(res.action, res.action_data || {}); } catch (e) { console.warn(e); }
    }
    if (res.reply && S.hooks.onReply) S.hooks.onReply(res.reply);

    var window_s = res.followup_window_sec == null ? CFG.followupMs / 1000 : res.followup_window_sec;
    var replyAt = now();
    say(res.reply_speech || res.reply, function () {
      S.followUntil = window_s > 0 ? now() + window_s * 1000 : 0;
    }, function () {
      entry.tts_ms = Math.round(now() - replyAt);
      entry.tổng_ms = Math.round((entry.vad_ms || 0) + netMs + entry.tts_ms);
      console.log('[Wake] Độ trễ (mục tiêu < 1500ms từ lúc nói xong tới lúc nghe trả lời):', entry);
      var txt = $(S.hooks.pillText || 'wpt');
      if (txt) txt.title = 'Lượt gần nhất: ' + entry.tổng_ms + 'ms (STT ' + entry.stt_ms + ', AI ' + entry.llm_ms + ')';
    });
  }

  // ── TTS THEO HÀNG ĐỢI ──────────────────────────────────────────────────────
  function splitSentences(text) {
    var parts = String(text).match(/[^.!?;\n]+[.!?;]*\s*/g) || [String(text)];
    var out = [], cur = '';
    parts.forEach(function (p) {
      if ((cur + p).length > 180 && cur) { out.push(cur.trim()); cur = p; } else cur += p;
    });
    if (cur.trim()) out.push(cur.trim());
    return out;
  }

  function say(text, onDone, onStart) {
    if (!text || (S.hooks.isMuted && S.hooks.isMuted()) || !window.speechSynthesis) {
      if (onStart) onStart();
      if (onDone) onDone();
      S.ttsEndAt = now();
      return;
    }
    var chunks = splitSentences(text);
    chunks.forEach(function (c, i) {
      S.ttsQueue.push({ text: c, onStart: i === 0 ? onStart : null, onDone: i === chunks.length - 1 ? onDone : null });
    });
    if (!S.ttsActive) nextUtterance();
  }

  function nextUtterance() {
    var item = S.ttsQueue.shift();
    if (!item) {
      S.ttsActive = false;
      S.ttsEndAt = now();
      restartRecorder(false);      // bỏ phần đã ghi lẫn tiếng TTS
      return;
    }
    S.ttsActive = true;
    var u = new SpeechSynthesisUtterance(item.text);
    var isVi = /[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]/i.test(item.text) ||
               !/\b(the|is|are|you|and)\b/i.test(item.text);
    u.lang = isVi ? 'vi-VN' : 'en-US';
    var v = S.hooks.pickVoice ? S.hooks.pickVoice(isVi ? 'vi' : 'en') : null;
    if (v) u.voice = v;
    u.rate = 1.05;
    S.currentUtter = u;                       // giữ tham chiếu, tránh bị GC huỷ giữa chừng (Chrome)
    u.onstart = function () { setState('speaking'); if (item.onStart) item.onStart(); };
    var finished = false;
    var done = function () {
      if (finished) return;
      finished = true;
      S.currentUtter = null;
      if (item.onDone) item.onDone();
      if (S.ttsActive) nextUtterance();
    };
    u.onend = done;
    u.onerror = done;
    try { window.speechSynthesis.resume(); window.speechSynthesis.speak(u); } catch (e) { done(); }
  }

  // ── BẬT / TẮT ──────────────────────────────────────────────────────────────
  function enable() {
    if (S.enabled) return Promise.resolve(true);
    if (!window.isSecureContext || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setState('error', micErrorText(null));
      return Promise.resolve(false);
    }
    if (!window.MediaRecorder) {
      setState('error', 'Trình duyệt chưa hỗ trợ ghi âm, bạn dùng Chrome, Edge hoặc Safari mới nhé.');
      return Promise.resolve(false);
    }
    setState('starting');
    return navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 }
    }).then(function (stream) {
      S.stream = stream;
      var Ctx = window.AudioContext || window.webkitAudioContext;
      S.ctx = new Ctx();
      var src = S.ctx.createMediaStreamSource(stream);
      S.analyser = S.ctx.createAnalyser();
      S.analyser.fftSize = 1024;
      S.buf = new Float32Array(S.analyser.fftSize);
      src.connect(S.analyser);
      if (S.ctx.state === 'suspended') S.ctx.resume();
      S.mime = pickMime();
      S.enabled = true;
      startRecorder();
      S.timer = setInterval(tick, CFG.frameMs);
      store('pg_wake_on', '1');
      setState('listening');
      return true;
    }).catch(function (err) {
      console.warn('[Wake] Không bật được mic:', err);
      setState('error', micErrorText(err));
      return false;
    });
  }

  function disable() {
    S.enabled = false;
    if (S.timer) { clearInterval(S.timer); S.timer = null; }
    if (S.rec && S.rec.state !== 'inactive') { S.rec._keep = false; try { S.rec.stop(); } catch (e) {} }
    S.rec = null;
    if (S.stream) S.stream.getTracks().forEach(function (t) { t.stop(); });
    S.stream = null;
    if (S.ctx) { try { S.ctx.close(); } catch (e) {} }
    S.ctx = S.analyser = null;
    S.inUtter = S.busy = false;
    S.followUntil = 0;
    store('pg_wake_on', '0');
    setState('off');
  }

  function init(hooks) {
    S.hooks = hooks || {};
    var pill = $(S.hooks.pill || 'wpill');
    if (pill) {
      pill.style.cursor = 'pointer';
      pill.setAttribute('role', 'button');
      pill.setAttribute('tabindex', '0');
      pill.title = 'Bật/tắt trợ lý giọng nói rảnh tay';
      pill.addEventListener('click', toggle);
      pill.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); } });
    }
    // iOS/Safari: AudioContext chỉ chạy sau thao tác chạm
    document.addEventListener('touchend', function () { if (S.ctx && S.ctx.state === 'suspended') S.ctx.resume(); }, { passive: true });
    document.addEventListener('click', function () { if (S.ctx && S.ctx.state === 'suspended') S.ctx.resume(); });
    setState('off');
    // Tự bật lại nếu lần trước người dùng đã bật VÀ quyền mic đã được cấp sẵn
    if (store('pg_wake_on') === '1' && navigator.permissions && navigator.permissions.query) {
      navigator.permissions.query({ name: 'microphone' }).then(function (p) {
        if (p.state === 'granted') enable();
      }).catch(function () {});
    }
  }

  function toggle() { return S.enabled ? (disable(), Promise.resolve(false)) : enable(); }

  window.PGWake = {
    init: init, enable: enable, disable: disable, toggle: toggle,
    pause: function (why) { S.pauses[why || 'x'] = true; },
    resume: function (why) { S.pauses[why || 'x'] = false; S.ttsEndAt = now(); restartRecorder(false); },
    speak: function (text) { say(text, null); },
    get state() { return S.state; },
    get metrics() { return S.metrics.slice(); },
    _cfg: CFG
  };
})();
