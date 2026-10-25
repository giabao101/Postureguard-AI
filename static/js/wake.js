/* wake.js — Hội thoại rảnh tay kiểu Siri cho PostureGuard
 * ─────────────────────────────────────────────────────────────────────────────
 * HAI CHẾ ĐỘ (tự chọn):
 *
 * ① "sr" — có SpeechRecognition (Chrome/Edge desktop & Android):
 *    mic → SpeechRecognition (vi-VN, liên tục, có kết quả tạm) → so khớp wake word NGAY TRONG
 *    TRÌNH DUYỆT (~200–500 ms) → tiếng "ting" + rung + pill "Đang nghe…" + mở khung chat
 *      • câu sau wake word ≥ 2 từ  → gửi VĂN BẢN tới /api/voice/ask (bỏ hẳn Whisper)
 *      • chỉ gọi tên / < 2 từ       → ghi âm câu kế tiếp (MediaRecorder có pre-roll)
 *                                     → /api/voice/turn kèm "X-Skip-Wake: 1"
 *    Nói vu vơ (không có wake word) → KHÔNG gửi gì lên server.
 *
 * ② "vad" — đường dự phòng (Safari iOS, Firefox, hoặc SpeechRecognition lỗi
 *    not-allowed / network / service-not-allowed / audio-capture): đúng luồng cũ —
 *    VAD năng lượng → gửi mọi câu nói tới /api/voice/turn, server tự tìm wake word.
 *    Lỗi "network" thì sau 60 giây thử lại chế độ ①.
 *
 * Chống tự nghe: dừng SpeechRecognition ngay khi TTS bắt đầu; TTS xong chờ 1,3 giây mới bật lại
 * và BỎ mọi kết quả nhận được trong lúc TTS phát; bỏ đoạn ghi âm lẫn tiếng TTS.
 * Ngắt lời: to hơn nhiễu nền ×3,5 trong ≥ 250 ms → huỷ TTS + huỷ request (AbortController) → nghe.
 * Lệnh "dừng lại / im đi / stop…": huỷ TTS ngay trên máy (và server trả action "stop_speaking").
 * Hỏi tiếp: 6 giây sau khi đọc xong không cần wake word; đang nói thì gia hạn thêm 6 giây.
 *
 * API: PGWake.init(hooks), toggle(), enable(), disable(), pause(lý_do), resume(lý_do),
 *      speak(text), stop(), state, mode, metrics ({lượt, p50_ms, p95_ms}), _detectWake(text)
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
    cooldownMs: 1500,     // nghỉ VAD sau khi TTS dừng
    srCooldownMs: 1300,   // nghỉ SpeechRecognition sau khi TTS dừng (chống tự nghe)
    bargeFactor: 3.5,     // ngắt lời: to hơn nhiễu nền bao nhiêu lần
    bargeMinRms: 0.07,
    bargeMs: 250,
    followupMs: 6000,     // cửa sổ hỏi tiếp
    awakeMs: 6000,        // sau wake word, chờ câu lệnh trong chừng này
    wakeLockMs: 1200,     // chống kích hoạt trùng
    graceMs: 600,         // chờ kết quả văn bản trước khi gửi âm thanh
    srRetryMs: 60000,     // lỗi mạng của SpeechRecognition → thử lại sau 60 giây
    fuzzy: 0.82
  };

  // ── DANH SÁCH TỪ — PHẢI KHỚP wake_engine.py (tests/test_wake_siri.py kiểm tra) ──
  var WAKE_PHRASES = [
    'xin chao', 'chao ban', 'chao tro ly', 'chao em', 'chao bot', 'chao ai',
    'tro ly oi', 'ai oi', 'bot oi', 'em oi', 'ban oi', 'oi ai',
    'hey ai', 'hey assistant', 'hey posture', 'ok ai', 'okay ai',
    'posture guard', 'postureguard', 'hello', 'hello ai', 'he lo', 'alo ai'
  ];
  var SHORT_WAKE = ['hi', 'hai', 'alo', 'chao', 'hey', 'helo', 'hello'];
  var CONTEXT_WORDS = ['ai', 'ban', 'tro', 'ly', 'bot', 'em', 'posture', 'guard', 'assistant', 'oi', 'there'];
  var STOP_PHRASES = ['dung lai', 'im di', 'dung doc', 'stop', 'shut up', 'tat giong', 'im lang',
                      'thoi dung', 'dung noi', 'ngung lai', 'ngung doc'];

  var STATE_TEXT = {
    off: 'Mic tắt — chạm để bật trợ lý giọng nói',
    starting: 'Đang bật micro…',
    listening: 'Đang nghe — nói "Xin chào" hoặc "Trợ lý ơi"',
    wake: 'Đang nghe…',
    recording: 'Đang nghe bạn nói…',
    thinking: 'Đang nghĩ…',
    speaking: 'Đang trả lời — nói to hoặc "dừng lại" để ngắt',
    followup: 'Mình nghe tiếp đây, bạn cứ hỏi…',
    paused: 'Tạm dừng nghe',
    offline: 'Mất kết nối — sẽ tự thử lại',
    error: 'Micro gặp lỗi'
  };
  var STATE_CLASS = {
    off: 'pill', starting: 'pill p-a', listening: 'pill p-g', wake: 'pill p-g', followup: 'pill p-g',
    recording: 'pill p-a', thinking: 'pill p-a', speaking: 'pill p-a', paused: 'pill',
    offline: 'pill p-r', error: 'pill p-r'
  };

  var S = {
    enabled: false, state: 'off', mode: 'vad', hooks: {}, pauses: {},
    stream: null, ctx: null, analyser: null, buf: null, timer: null,
    rec: null, recStart: 0, mime: '',
    noise: 0.01, speechMs: 0, silenceMs: 0, inUtter: false, uttStart: 0, ignoreVadUntil: 0,
    busy: false, abort: null, ttsQueue: [], ttsActive: false, ttsEndAt: 0, loudMs: 0, currentUtter: null,
    extTts: false, followUntil: 0, awakeUntil: 0, wakeLockUntil: 0, turnFromWake: false,
    // SpeechRecognition
    sr: null, srOn: false, srTimer: null, srIgnoreUntil: 0, srRetryAt: 0, lastInterimAt: 0,
    // phối hợp văn bản ↔ âm thanh trong một câu
    vadPending: false, turnConsumed: false, pendingSrText: '', forceAudio: false,
    lastText: '', lastTextAt: 0,
    sessionId: 'voice-' + Math.random().toString(36).slice(2, 10),
    metrics: []
  };

  function now() { return performance.now(); }
  function $(id) { return id ? document.getElementById(id) : null; }

  // ═══════════════════════════════════════════════════════════════════════════
  //  SO KHỚP WAKE WORD TRONG TRÌNH DUYỆT (bản JS của wake_engine.detect_wake_word)
  // ═══════════════════════════════════════════════════════════════════════════
  /** Bỏ dấu tiếng Việt, chữ thường: "Trợ lý ơi" → "tro ly oi". */
  function stripDiacritics(s) {
    return String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '')
      .replace(/đ/g, 'd').replace(/Đ/g, 'D').toLowerCase();
  }

  /** Tách từ theo ranh giới, giữ vị trí trong câu gốc: [{norm, raw, start, end}]. */
  function wordsWithSpans(text) {
    var src = String(text || '').normalize('NFC'), out = [], m, re = /[\p{L}\p{N}]+/gu;
    while ((m = re.exec(src)) !== null) {
      out.push({ norm: stripDiacritics(m[0]), raw: m[0], start: m.index, end: m.index + m[0].length });
    }
    return out;
  }

  /** Độ giống Jaro-Winkler (0–1), giống hệt bản Python. */
  function jaroWinkler(a, b) {
    if (a === b) return 1;
    var la = a.length, lb = b.length;
    if (!la || !lb) return 0;
    var rng = Math.max(0, Math.floor(Math.max(la, lb) / 2) - 1);
    var ma = new Array(la).fill(false), mb = new Array(lb).fill(false), matches = 0, i, j;
    for (i = 0; i < la; i++) {
      for (j = Math.max(0, i - rng); j < Math.min(lb, i + rng + 1); j++) {
        if (!mb[j] && a[i] === b[j]) { ma[i] = mb[j] = true; matches++; break; }
      }
    }
    if (!matches) return 0;
    var t = 0, k = 0;
    for (i = 0; i < la; i++) {
      if (!ma[i]) continue;
      while (!mb[k]) k++;
      if (a[i] !== b[k]) t++;
      k++;
    }
    t /= 2;
    var jaro = (matches / la + matches / lb + (matches - t) / matches) / 3, prefix = 0;
    for (i = 0; i < Math.min(4, la, lb); i++) { if (a[i] !== b[i]) break; prefix++; }
    return jaro + prefix * 0.1 * (1 - jaro);
  }

  /** Bỏ từ đệm đầu câu: "ơi, cho mình hỏi, …" → phần câu hỏi thật. */
  function stripLeadingFillers(text) {
    var ws = wordsWithSpans(text), cut = 0, i = 0;
    while (i < ws.length) {
      var w = ws[i].norm;
      var two = ws.slice(i, i + 2).map(function (x) { return x.norm; }).join(' ');
      var three = ws.slice(i, i + 3).map(function (x) { return x.norm; }).join(' ');
      if (three === 'cho minh hoi' || three === 'cho toi hoi' || three === 'cho em hoi') i += 3;
      else if (two === 'giup minh' || two === 'giup toi' || two === 'lam on') {
        if (i + 2 >= ws.length) break;
        i += 2;
      } else if (['oi', 'a', 'nhe', 'nha', 'ah', 'um', 'uh', 'hay'].indexOf(w) >= 0) i += 1;
      else break;
      cut = ws[i - 1].end;
    }
    return String(text).normalize('NFC').slice(cut).replace(/^[\s,.!?;:\-–—]+/, '').trim();
  }

  /**
   * Tìm wake word theo RANH GIỚI TỪ (không tìm chuỗi con) → {found, phrase, score, remainder}.
   * Cụm ≥ 6 ký tự so mờ Jaro-Winkler ≥ 0,82; từ ngắn ("hi", "hai", "alo"…) chỉ nhận ở đầu câu,
   * viết đúng không dấu và có từ ngữ cảnh theo sau → "chị", "thích", "hại", "hai giờ" không kích hoạt.
   */
  function detectWake(text) {
    var ws = wordsWithSpans(text);
    if (!ws.length) return { found: false, phrase: '', score: 0, remainder: '' };
    var norm = ws.map(function (w) { return w.norm; });
    var best = null, bestEnd = -1;
    WAKE_PHRASES.forEach(function (phrase) {
      var ptoks = phrase.split(' '), n = ptoks.length;
      for (var start = 0; start + n <= norm.length; start++) {
        var win = norm.slice(start, start + n).join(' '), score;
        if (win === phrase) score = 1;
        else if (phrase.length >= 6) {
          score = jaroWinkler(win, phrase);
          if (score < CFG.fuzzy || jaroWinkler(norm[start], ptoks[0]) < 0.85 ||
              jaroWinkler(norm[start + n - 1], ptoks[n - 1]) < 0.8) continue;
        } else continue;
        if (n === 1 && start !== 0) continue;
        var key = [score, -start, n];
        if (!best || key[0] > best.key[0] || (key[0] === best.key[0] &&
            (key[1] > best.key[1] || (key[1] === best.key[1] && key[2] > best.key[2])))) {
          best = { key: key, phrase: phrase, score: score };
          bestEnd = start + n;
        }
      }
    });
    if (!best) {
      var first = ws[0];
      if (SHORT_WAKE.indexOf(first.norm) >= 0 && first.raw.toLowerCase() === first.norm &&
          (ws.length === 1 || CONTEXT_WORDS.indexOf(ws[1].norm) >= 0)) {
        bestEnd = ws.length > 1 && CONTEXT_WORDS.indexOf(ws[1].norm) >= 0 ? 2 : 1;
        best = { phrase: norm.slice(0, bestEnd).join(' '), score: 1 };
      }
    }
    if (!best) return { found: false, phrase: '', score: 0, remainder: String(text || '').trim() };
    while (bestEnd < ws.length && ['ai', 'ban', 'oi', 'nhe', 'a'].indexOf(ws[bestEnd].norm) >= 0) bestEnd++;
    var src = String(text).normalize('NFC');
    return { found: true, phrase: best.phrase, score: best.score,
             remainder: stripLeadingFillers(src.slice(ws[bestEnd - 1].end)) };
  }

  /** Câu ngắn chứa "dừng lại / im đi / stop…" (khớp theo ranh giới từ). */
  function isStop(text) {
    var toks = wordsWithSpans(text).map(function (w) { return w.norm; });
    if (!toks.length || toks.length > 6) return false;
    var joined = ' ' + toks.join(' ') + ' ';
    return STOP_PHRASES.some(function (p) { return joined.indexOf(' ' + p + ' ') >= 0; });
  }

  function countWords(text) { return wordsWithSpans(text).length; }

  // ═══════════════════════════════════════════════════════════════════════════
  //  TRẠNG THÁI & ĐO ĐỘ TRỄ
  // ═══════════════════════════════════════════════════════════════════════════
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

  /** Bách phân vị (p50/p95) của tổng độ trễ các lượt gần đây. */
  function percentile(arr, p) {
    if (!arr.length) return null;
    var s = arr.slice().sort(function (a, b) { return a - b; });
    return s[Math.min(s.length - 1, Math.ceil(p / 100 * s.length) - 1)];
  }

  function metricsSummary() {
    var totals = S.metrics.map(function (m) { return m.tổng_ms; }).filter(function (x) { return x != null; });
    return { lượt: S.metrics.slice(), p50_ms: percentile(totals, 50), p95_ms: percentile(totals, 95) };
  }

  function recordMetric(entry) {
    S.metrics.push(entry);
    if (S.metrics.length > 50) S.metrics.shift();
    var sum = metricsSummary(), txt = $(S.hooks.pillText || 'wpt');
    if (txt && sum.p50_ms != null) {
      txt.title = 'Độ trễ (nói xong → nghe trả lời): p50 ' + sum.p50_ms + ' ms · p95 ' + sum.p95_ms +
                  ' ms · ' + sum.lượt.length + ' lượt. Lượt cuối: chờ ' + (entry.chờ_nói_xong_ms || 0) +
                  ', STT ' + (entry.stt_ms || 0) + ', AI ' + (entry.llm_ms || 0) + ', mạng ' + entry.mạng_ms +
                  ', TTS ' + entry.tts_ms + ' ms';
    }
    console.log('[Wake] Độ trễ lượt (' + entry.kênh + ', mục tiêu < 1500 ms):', entry,
                '| p50 =', sum.p50_ms, 'ms, p95 =', sum.p95_ms, 'ms');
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

  // ═══════════════════════════════════════════════════════════════════════════
  //  TIẾNG BÁO KHI NGHE THẤY WAKE WORD (WebAudio, 2 nốt — không dùng file âm thanh)
  // ═══════════════════════════════════════════════════════════════════════════
  function chime() {
    var ctx = S.ctx;
    if (!ctx) return;
    try {
      if (ctx.state === 'suspended') ctx.resume();
      var t = ctx.currentTime;
      [[880, 0], [1320, 0.11]].forEach(function (note) {
        var osc = ctx.createOscillator(), gain = ctx.createGain(), at = t + note[1];
        osc.type = 'sine';
        osc.frequency.value = note[0];
        gain.gain.setValueAtTime(0.0001, at);
        gain.gain.exponentialRampToValueAtTime(0.18, at + 0.015);
        gain.gain.exponentialRampToValueAtTime(0.0001, at + 0.1);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(at);
        osc.stop(at + 0.12);
      });
      S.ignoreVadUntil = now() + 300;          // VAD không coi tiếng "ting" là người nói
    } catch (e) { /* trình duyệt chặn âm thanh → bỏ qua, vẫn đổi trạng thái */ }
  }

  /** Nghe thấy wake word: tiếng báo + rung + pill "Đang nghe…" + mở khung chat (chống trùng 1,2 s). */
  function triggerWake() {
    var t = now();
    S.awakeUntil = t + CFG.awakeMs;
    S.turnFromWake = true;
    if (t < S.wakeLockUntil) return;
    S.wakeLockUntil = t + CFG.wakeLockMs;
    abortPending();
    chime();
    try { if (navigator.vibrate) navigator.vibrate(30); } catch (e) {}
    setState('wake');
    if (S.hooks.onWake) { try { S.hooks.onWake(); } catch (e) { console.warn(e); } }
  }

  // ═══════════════════════════════════════════════════════════════════════════
  //  RECORDER LIÊN TỤC (pre-roll) — dùng cho đường âm thanh
  // ═══════════════════════════════════════════════════════════════════════════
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
        if (rec._onBlob) rec._onBlob(blob, rec._vadMs || 0);
        else sendAudio(blob, rec._vadMs || 0, false);
      }
      rec._chunks = [];
    };
    try { rec.start(250); } catch (e) { console.warn('[Wake] Không khởi động được recorder:', e); return; }
    S.rec = rec;
    S.recStart = now();
  }

  /** Dừng recorder hiện tại (keep=true → giữ bản ghi, onBlob nhận Blob) và mở recorder mới. */
  function restartRecorder(keep, vadMs, onBlob) {
    var old = S.rec;
    S.rec = null;
    if (old && old.state !== 'inactive') {
      old._keep = !!keep;
      old._vadMs = vadMs;
      old._onBlob = onBlob || null;
      try { old.stop(); } catch (e) {}
    }
    if (S.enabled) startRecorder();
  }

  // ═══════════════════════════════════════════════════════════════════════════
  //  SPEECHRECOGNITION — nhận wake word cục bộ
  // ═══════════════════════════════════════════════════════════════════════════
  function srClass() { return window.SpeechRecognition || window.webkitSpeechRecognition || null; }

  function stopSR() {
    if (S.srTimer) { clearTimeout(S.srTimer); S.srTimer = null; }
    var r = S.sr;
    S.sr = null;
    S.srOn = false;
    if (r) { r.onend = null; r.onresult = null; r.onerror = null; try { r.abort(); } catch (e) {} }
  }

  function scheduleSR(ms) {
    if (S.srTimer) clearTimeout(S.srTimer);
    S.srTimer = setTimeout(function () { S.srTimer = null; startSR(); }, Math.max(0, ms || 0));
  }

  /** Bật SpeechRecognition (chỉ ở chế độ "sr", mic đang bật, không có TTS / tạm dừng). */
  function startSR() {
    var R = srClass();
    if (!R || S.mode !== 'sr' || !S.enabled || S.srOn) return;
    if (ttsBusy() || externallyBusy()) { scheduleSR(500); return; }
    var wait = S.srIgnoreUntil - now();
    if (wait > 0) { scheduleSR(wait); return; }
    var r;
    try {
      r = new R();
      r.lang = S.hooks.lang || 'vi-VN';
      r.continuous = true;
      r.interimResults = true;
      r.maxAlternatives = 1;
      r.onresult = onSRResult;
      r.onerror = onSRError;
      r.onend = function () { S.srOn = false; S.sr = null; if (S.mode === 'sr' && S.enabled) scheduleSR(250); };
      r.start();
      S.sr = r;
      S.srOn = true;
    } catch (e) {
      console.info('[Wake] SpeechRecognition không khởi động được → dùng đường dự phòng (VAD)');
      fallbackToVad(false);
    }
  }

  /** Lỗi nghiêm trọng của SpeechRecognition → chuyển sang luồng VAD cũ (giữ nguyên hoạt động). */
  function onSRError(e) {
    var err = (e && e.error) || '';
    if (err === 'no-speech' || err === 'aborted') return;            // bình thường, onend tự bật lại
    if (['not-allowed', 'service-not-allowed', 'network', 'audio-capture', 'language-not-supported'].indexOf(err) >= 0) {
      console.info('[Wake] SpeechRecognition lỗi "' + err + '" → dùng đường dự phòng (VAD + server)');
      fallbackToVad(err === 'network');
    }
  }

  function fallbackToVad(retryLater) {
    stopSR();
    S.mode = 'vad';
    S.srRetryAt = retryLater ? now() + CFG.srRetryMs : 0;
    if (S.enabled && !S.busy) setState(now() < S.followUntil ? 'followup' : 'listening');
  }

  /** Mỗi kết quả (kể cả tạm thời) của SpeechRecognition. */
  function onSRResult(e) {
    if (now() < S.srIgnoreUntil || ttsBusy()) return;                // bỏ mọi thứ nghe được lúc TTS phát
    var res = e.results[e.results.length - 1];
    if (!res || !res[0]) return;
    var text = res[0].transcript || '';
    if (!text.trim()) return;
    if (!res.isFinal) S.lastInterimAt = now();
    handleTranscript(text, !!res.isFinal);
  }

  /**
   * Quyết định với một đoạn văn bản nghe được:
   *  • chưa thức & ngoài cửa sổ hỏi tiếp: chỉ tìm wake word (không gửi gì nếu không có)
   *  • đã thức / đang hỏi tiếp: câu chốt ≥ 2 từ → gửi văn bản; ít hơn → để đường âm thanh quyết.
   */
  function handleTranscript(text, isFinal) {
    var t = now(), awake = t < S.awakeUntil, follow = t < S.followUntil;
    if (S.busy || S.forceAudio) {
      if (isFinal && isStop(text)) stopSpeaking();                    // "dừng lại" khi đang chờ AI
      return;
    }
    if (!awake && !follow) {
      var m = detectWake(text);
      if (!m.found) return;                                           // nói vu vơ → im lặng
      triggerWake();
      text = m.remainder;
    } else if (awake && S.turnFromWake) {
      var m2 = detectWake(text);                                      // cùng câu vẫn còn wake word
      if (m2.found) text = m2.remainder;
    }
    if (!isFinal) return;
    var q = String(text || '').trim(), n = countWords(q);
    if (!n) { if (S.turnFromWake) S.turnConsumed = true; return; }    // chỉ gọi tên → chờ câu lệnh
    if (isStop(q)) { S.turnConsumed = true; stopSpeaking(); return; }
    if (n >= 2 || !S.vadPending) {
      var wait = S.lastInterimAt ? Math.round(now() - S.lastInterimAt) : 0;
      sendText(q, follow && !S.turnFromWake, wait);
    } else {
      S.pendingSrText = q;                                            // 1 từ: đường âm thanh quyết
    }
  }

  // ═══════════════════════════════════════════════════════════════════════════
  //  VÒNG ĐO ÂM LƯỢNG (VAD) — phân câu, ngắt lời, đường âm thanh
  // ═══════════════════════════════════════════════════════════════════════════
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

  /** TTS (của mình hoặc của dashboard) vừa dừng: nghỉ, bỏ đoạn ghi lẫn tiếng máy, bật lại nhận dạng. */
  function onTtsEnded() {
    S.ttsEndAt = now();
    S.srIgnoreUntil = S.ttsEndAt + CFG.srCooldownMs;
    restartRecorder(false);
    stopSR();
    if (S.mode === 'sr') scheduleSR(CFG.srCooldownMs);
  }

  function tick() {
    if (!S.enabled || !S.analyser) return;
    if (S.ctx && S.ctx.state === 'suspended') return;
    var level = rms(), t = now(), frame = CFG.frameMs;

    if (S.mode === 'vad' && S.srRetryAt && t > S.srRetryAt && srClass() && navigator.onLine !== false) {
      S.srRetryAt = 0;
      S.mode = 'sr';
      scheduleSR(0);
    }

    if (ttsBusy()) {
      if (S.srOn) stopSR();                     // dừng nhận dạng NGAY khi máy bắt đầu nói
      if (!S.ttsActive) S.extTts = true;        // TTS của dashboard (lời nhắc, trả lời chat)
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
    if (S.extTts) { S.extTts = false; onTtsEnded(); return; }

    if (externallyBusy()) { if (S.srOn) stopSR(); if (S.state !== 'paused') setState('paused'); return; }
    if (S.mode === 'sr' && !S.srOn && !S.srTimer) scheduleSR(0);
    if (S.busy) return;
    if (t - S.ttsEndAt < CFG.cooldownMs || t < S.ignoreVadUntil) return;

    var awake = t < S.awakeUntil, follow = t < S.followUntil;
    if (!S.inUtter) {
      if (level < S.noise * 2.5) S.noise = Math.min(0.05, Math.max(0.002, S.noise * 0.96 + level * 0.04));
      var thr = Math.max(0.015, S.noise * 3);
      if (level > thr) {
        S.speechMs += frame;
        if (S.speechMs >= CFG.startMs) startUtterance(t, awake, follow);
      } else {
        S.speechMs = 0;
        if (t - S.recStart > CFG.prerollMs) restartRecorder(false);
        if (S.state !== 'wake' || !awake) {
          if (S.turnFromWake && !awake) S.turnFromWake = false;
          setState(follow ? 'followup' : 'listening');
        }
      }
      return;
    }

    var thrEnd = Math.max(0.012, S.noise * 2.2);
    S.silenceMs = level > thrEnd ? 0 : S.silenceMs + frame;
    var dur = t - S.uttStart;
    if (S.silenceMs >= CFG.endSilenceMs || dur > CFG.maxUtterMs) endUtterance(dur);
  }

  /** Bắt đầu một câu nói: gia hạn cửa sổ hỏi tiếp / chờ lệnh nếu đang mở. */
  function startUtterance(t, awake, follow) {
    S.inUtter = true;
    S.uttStart = t - S.speechMs;
    S.silenceMs = 0;
    S.vadPending = true;
    S.turnConsumed = false;
    S.pendingSrText = '';
    if (follow) S.followUntil = Math.max(S.followUntil, t + CFG.followupMs);   // đang nói → gia hạn
    if (awake) S.awakeUntil = Math.max(S.awakeUntil, t + CFG.awakeMs);
    if (S.mode === 'vad' || awake || follow) setState('recording');
  }

  /** Kết thúc một câu nói: chế độ "vad" gửi âm thanh như cũ; chế độ "sr" chỉ gửi khi đã thức. */
  function endUtterance(dur) {
    var t = now(), awake = t < S.awakeUntil, follow = t < S.followUntil, vadMs = S.silenceMs;
    S.inUtter = false;
    S.speechMs = 0;
    S.vadPending = false;
    var forced = S.forceAudio;
    S.forceAudio = false;
    if (dur - S.silenceMs < CFG.minUtterMs) { restartRecorder(false); return; }

    if (S.mode === 'vad') {                       // ── đường cũ: server lo wake word ──
      S.busy = true;
      setState('thinking');
      restartRecorder(true, vadMs);
      return;
    }
    if (!awake && !follow && !forced) { restartRecorder(false); return; }   // nói vu vơ: không gửi
    if (S.turnConsumed && !forced) { restartRecorder(false); return; }      // văn bản đã gửi rồi

    // Chờ một chút xem SpeechRecognition có trả văn bản (nhanh hơn) không; không có → gửi âm thanh
    var skipWake = awake || forced, followFlag = follow && !S.turnFromWake;
    restartRecorder(true, vadMs, function (blob, ms) {
      setTimeout(function () {
        if (S.busy || (S.turnConsumed && !forced)) return;
        if (S.pendingSrText && !forced) { sendText(S.pendingSrText, followFlag, ms); return; }
        sendAudio(blob, ms, skipWake, followFlag);
      }, forced ? 0 : CFG.graceMs);
    });
  }

  /** Ngắt lời: người dùng nói to khi máy đang đọc → dừng đọc, huỷ request, nghe ngay. */
  function bargeIn() {
    console.log('[Wake] Ngắt lời — dừng TTS');
    cancelSpeech();
    abortPending();
    S.ttsEndAt = 0;
    S.srIgnoreUntil = 0;
    S.followUntil = now() + CFG.followupMs;
    restartRecorder(false);           // bỏ phần ghi lẫn tiếng TTS
    S.inUtter = true;
    S.uttStart = now() - CFG.bargeMs;
    S.silenceMs = 0;
    S.vadPending = true;
    S.turnConsumed = false;
    S.forceAudio = S.mode === 'sr';   // đầu câu bị lỡ khi nhận dạng đang tắt → dùng bản ghi âm đầy đủ
    setState('recording');
    if (S.mode === 'sr') scheduleSR(0);
  }

  /** "Dừng lại / im đi": huỷ đọc + huỷ request + đóng cửa sổ hỏi tiếp. */
  function stopSpeaking() {
    cancelSpeech();
    abortPending();
    S.busy = false;
    S.followUntil = 0;
    S.awakeUntil = 0;
    S.turnFromWake = false;
    onTtsEnded();
    setState('listening');
    if (S.hooks.onStop) { try { S.hooks.onStop(); } catch (e) {} }
  }

  function cancelSpeech() {
    S.ttsQueue = [];
    S.ttsActive = false;
    S.currentUtter = null;
    try { if (window.speechSynthesis) window.speechSynthesis.cancel(); } catch (e) {}
  }

  function abortPending() {
    if (S.abort) { try { S.abort.abort(); } catch (e) {} S.abort = null; }
  }

  // ═══════════════════════════════════════════════════════════════════════════
  //  GỬI MỘT LƯỢT (văn bản / âm thanh)
  // ═══════════════════════════════════════════════════════════════════════════
  function beginRequest() {
    abortPending();
    S.abort = new AbortController();
    S.busy = true;
    S.turnConsumed = true;
    S.awakeUntil = 0;
    setState('thinking');
    return S.abort;
  }

  function apiBase() { return S.hooks.apiBase || ''; }

  /** Đường nhanh: trình duyệt đã có văn bản → /api/voice/ask (không Whisper). */
  function sendText(text, followFlag, waitMs) {
    var ctl = beginRequest(), t0 = now(), fromWake = S.turnFromWake;
    S.turnFromWake = false;
    var body = {
      text: text, followup: !!followFlag, session_id: S.sessionId, skip_wake: true,
      read_math: !!(S.hooks.readMath && S.hooks.readMath()), wait_ms: waitMs || 0
    };
    fetch(apiBase() + '/api/voice/ask', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      credentials: 'same-origin', signal: ctl.signal
    }).then(function (r) { return r.json(); })
      .then(function (res) { if (S.abort === ctl) S.abort = null; handleTurn(res, now() - t0, followFlag || fromWake, 'văn bản'); })
      .catch(function (err) { onRequestError(err, ctl); });
  }

  /** Đường âm thanh: /api/voice/turn (dự phòng, hoặc câu ngắn sau wake word với X-Skip-Wake). */
  function sendAudio(blob, vadMs, skipWake, followFlag) {
    if (!blob || blob.size < 300) { S.busy = false; return; }
    var inFollowup = followFlag === undefined ? now() < S.followUntil : !!followFlag;
    var ctl = beginRequest(), t0 = now();
    S.turnFromWake = false;
    var headers = {
      'Content-Type': blob.type || 'audio/webm',
      'X-Session-Id': S.sessionId,
      'X-Client-Timing': String(Math.round(vadMs || 0))
    };
    if (inFollowup) headers['X-Followup'] = '1';
    if (skipWake) headers['X-Skip-Wake'] = '1';
    if (S.hooks.readMath && S.hooks.readMath()) headers['X-Read-Math'] = '1';
    fetch(apiBase() + '/api/voice/turn', {
      method: 'POST', headers: headers, body: blob, credentials: 'same-origin', signal: ctl.signal
    }).then(function (r) { return r.json(); })
      .then(function (res) { if (S.abort === ctl) S.abort = null; handleTurn(res, now() - t0, inFollowup || skipWake, 'âm thanh'); })
      .catch(function (err) { onRequestError(err, ctl); });
  }

  function onRequestError(err, ctl) {
    if (S.abort === ctl) S.abort = null;
    if (err && err.name === 'AbortError') return;                     // bị huỷ chủ động (ngắt lời / dừng)
    console.warn('[Wake] Lỗi mạng:', err && err.message);
    S.busy = false;
    setState('offline');
    setTimeout(function () { if (S.state === 'offline') setState('listening'); }, 4000);
  }

  function handleTurn(res, netMs, inConversation, channel) {
    S.busy = false;
    if (!res) return;
    if (!res.success) {
      if (inConversation && res.error) say(res.error, null);
      return;
    }
    if (res.action === 'stop_speaking') { stopSpeaking(); return; }
    if (res.intent === 'none' || (!res.reply && !res.action)) {       // không có wake word → im lặng
      setState(now() < S.followUntil ? 'followup' : 'listening');
      return;
    }
    var t = now();
    if (res.text && res.text === S.lastText && t - S.lastTextAt < CFG.wakeLockMs) return;
    S.lastText = res.text || '';
    S.lastTextAt = t;

    var m = res.timings || {};
    var entry = { lúc: new Date().toLocaleTimeString('vi-VN'), kênh: channel, ý_định: res.intent,
                  chờ_nói_xong_ms: m.vad_ms || 0, stt_ms: m.stt_ms || 0, llm_ms: m.llm_ms || 0,
                  server_ms: m.total_ms || 0, mạng_ms: Math.max(0, Math.round(netMs - (m.total_ms || 0))),
                  tts_ms: null, tổng_ms: null };

    if (res.text && S.hooks.onUserText) S.hooks.onUserText(res.text);
    if (res.action && S.hooks.onAction) {
      try { S.hooks.onAction(res.action, res.action_data || {}); } catch (e) { console.warn(e); }
    }
    if (res.reply && S.hooks.onReply) S.hooks.onReply(res.reply);

    var windowS = res.followup_window_sec == null ? CFG.followupMs / 1000 : res.followup_window_sec;
    var replyAt = now();
    say(res.reply_speech || res.reply, function () {
      S.followUntil = windowS > 0 ? now() + windowS * 1000 : 0;       // "tạm biệt / thôi" → 0: đóng ngay
    }, function () {
      entry.tts_ms = Math.round(now() - replyAt);
      entry.tổng_ms = Math.round(entry.chờ_nói_xong_ms + netMs + entry.tts_ms);
      recordMetric(entry);
    });
  }

  // ═══════════════════════════════════════════════════════════════════════════
  //  TTS THEO HÀNG ĐỢI
  // ═══════════════════════════════════════════════════════════════════════════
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
    stopSR();                                    // chống tự nghe: tắt nhận dạng TRƯỚC khi máy nói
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
      onTtsEnded();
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

  // ═══════════════════════════════════════════════════════════════════════════
  //  BẬT / TẮT
  // ═══════════════════════════════════════════════════════════════════════════
  /** Chỉ mở micro khi người dùng bấm bật (hoặc đã bật trước đó và quyền mic còn hiệu lực). */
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
      S.mode = srClass() ? 'sr' : 'vad';
      startRecorder();
      S.timer = setInterval(tick, CFG.frameMs);
      if (S.mode === 'sr') startSR();
      else console.info('[Wake] Trình duyệt không có SpeechRecognition → dùng đường dự phòng (VAD + server)');
      store('pg_wake_on', '1');
      setState('listening');
      return true;
    }).catch(function (err) {
      console.warn('[Wake] Không bật được mic:', err && err.name);
      setState('error', micErrorText(err));
      return false;
    });
  }

  function disable() {
    S.enabled = false;
    stopSR();
    abortPending();
    if (S.timer) { clearInterval(S.timer); S.timer = null; }
    if (S.rec && S.rec.state !== 'inactive') { S.rec._keep = false; try { S.rec.stop(); } catch (e) {} }
    S.rec = null;
    if (S.stream) S.stream.getTracks().forEach(function (t) { t.stop(); });
    S.stream = null;
    if (S.ctx) { try { S.ctx.close(); } catch (e) {} }
    S.ctx = S.analyser = null;
    S.inUtter = S.busy = false;
    S.followUntil = S.awakeUntil = 0;
    store('pg_wake_on', '0');
    setState('off');
  }

  function init(hooks) {
    S.hooks = hooks || {};
    var pill = $(S.hooks.pill || 'wpill'), txt = $(S.hooks.pillText || 'wpt');
    if (pill) {
      pill.style.cursor = 'pointer';
      pill.setAttribute('role', 'button');
      pill.setAttribute('tabindex', '0');
      pill.title = 'Bật/tắt trợ lý giọng nói rảnh tay';
      pill.addEventListener('click', toggle);
      pill.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); } });
    }
    if (txt) txt.setAttribute('aria-live', 'polite');   // trình đọc màn hình báo trạng thái
    // iOS/Safari: AudioContext chỉ chạy sau thao tác chạm
    document.addEventListener('touchend', function () { if (S.ctx && S.ctx.state === 'suspended') S.ctx.resume(); }, { passive: true });
    document.addEventListener('click', function () { if (S.ctx && S.ctx.state === 'suspended') S.ctx.resume(); });
    window.addEventListener('offline', function () { if (S.enabled) setState('offline'); });
    window.addEventListener('online', function () {
      if (!S.enabled) return;
      setState('listening');
      if (S.mode === 'vad' && srClass()) { S.srRetryAt = 0; S.mode = 'sr'; scheduleSR(0); }
    });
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
    pause: function (why) { S.pauses[why || 'x'] = true; stopSR(); },
    resume: function (why) {
      S.pauses[why || 'x'] = false;
      S.ttsEndAt = now();
      restartRecorder(false);
      if (S.mode === 'sr') scheduleSR(CFG.srCooldownMs);
    },
    speak: function (text) { say(text, null); },
    stop: stopSpeaking,
    get state() { return S.state; },
    get mode() { return S.mode; },
    get metrics() { return metricsSummary(); },
    _detectWake: detectWake,
    _isStop: isStop,
    _cfg: CFG
  };
})();
