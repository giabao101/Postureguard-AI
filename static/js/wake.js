/* wake.js — Hội thoại rảnh tay kiểu Siri cho PostureGuard
 * ─────────────────────────────────────────────────────────────────────────────
 * MỘT LẦN GỌI TÊN = MỘT PHIÊN HỘI THOẠI
 *   listening ──"Xin chào"──► wake (ting + rung + chào) ──► followup ◄────────────┐
 *                                                         │ người dùng nói câu bất kỳ │
 *                                                         ▼                          │
 *                                         recording ► thinking ──► speaking ─────────┘
 *   followup ──"tạm biệt / thôi"──► listening (chào ngắn)
 *   followup ──im lặng CFG.convIdleMs (28 s)──► listening (tiếng "tút" nhỏ, không đọc gì)
 *   "im đi / dừng lại / stop" → chỉ dừng ĐỌC, phiên vẫn mở.
 *   Trạng thái: off · starting · listening · wake · recording · thinking · speaking · followup
 *               · paused · offline · error
 *   Trong phiên: KHÔNG cần lặp wake word; mỗi lượt xong và mỗi khi bắt đầu nói đều gia hạn phiên.
 *   Ngoài phiên: không có wake word → KHÔNG gửi gì lên server (trừ khi nhận dạng đang khởi động lại
 *   đúng lúc người dùng bắt đầu nói — khi đó gửi bản ghi âm để server tìm wake word, không bỏ lỡ).
 *
 * HAI CHẾ ĐỘ NGHE (tự chọn):
 * ① "sr" — có SpeechRecognition (Chrome/Edge desktop & Android): nhận wake word ngay trên máy,
 *    câu hỏi đã thành chữ → /api/voice/ask (bỏ Whisper). Câu mà nhận dạng bị lỡ đầu (ví dụ nói
 *    ngay khi máy vừa đọc xong) → gửi bản ghi âm đầy đủ tới /api/voice/turn (X-Skip-Wake).
 * ② "vad" — dự phòng (Safari iOS, Firefox, hoặc SpeechRecognition lỗi not-allowed / network /
 *    service-not-allowed / audio-capture): VAD năng lượng → /api/voice/turn, server tìm wake word;
 *    trong phiên gửi kèm "X-Conversation: 1" (quyết định lúc BẮT ĐẦU nói, không phải lúc gửi).
 *
 * Chống tự nghe: tắt nhận dạng khi TTS phát, bỏ kết quả nghe được trong lúc đó, bật lại sau ~1,3 s.
 * TTS kẹt (Chrome không gọi onstart/onend) → watchdog tự huỷ, nghe tiếp — không bao giờ treo ở "Đang trả lời".
 * Bật lại tự động khi tải trang chỉ sau thao tác chạm/bấm đầu tiên (Chrome chặn âm thanh và giọng đọc
 * trước đó → trước đây trợ lý "nghe" nhưng im lặng).
 * Ngắt lời: to hơn nhiễu nền ×3,5 trong ≥ 250 ms → huỷ TTS + huỷ request (AbortController) → nghe.
 * Không bao giờ nuốt câu hỏi trong phiên: server không hiểu / lỗi / mạng rớt → nói câu xin lỗi ngắn.
 * Gỡ lỗi: mở trang với ?debug=1 → console in từng lượt {text, intent, action, reply, ms}.
 *
 * API: PGWake.init(hooks), toggle(), enable(), disable(), pause(lý_do), resume(lý_do),
 *      speak(text), stop(), endConversation(), state, mode, conversation, talking, metrics, _detectWake(text)
 * hooks: pill, pillText, onWake(), onConversation(open, lý_do), onState(state, text), onUserText(t),
 *        onReply(t), onAction(a, data), onStop(), pickVoice(lang), readMath(), isMuted(), lang, apiBase
 */
(function () {
  'use strict';

  var CFG = {
    frameMs: 30,          // chu kỳ đo âm lượng
    startMs: 150,         // nói liên tục bao lâu thì coi là bắt đầu câu
    endSilenceMs: 750,    // im lặng bao lâu thì coi là nói xong
    maxUtterMs: 12000,    // câu dài nhất
    minUtterMs: 400,      // ngắn hơn → bỏ (tiếng ho, gõ bàn)
    prerollMs: 1500,      // khởi động lại recorder sau chừng này im lặng
    cooldownMs: 700,      // nghỉ VAD sau khi TTS dừng (đuôi tiếng loa)
    srCooldownMs: 1300,   // nghỉ SpeechRecognition sau khi TTS dừng (chống tự nghe, 1,2–1,5 s)
    ttsStartMs: 2500,     // TTS không bắt đầu sau chừng này → thử lại 1 lần rồi bỏ qua
    ttsMsPerChar: 95,     // ước lượng thời lượng đọc → watchdog chống kẹt onend
    srLateMaxMs: 6000,    // ngoài phiên: câu dài hơn → không gửi âm thanh đi tìm wake word
    bargeFactor: 3.5,     // ngắt lời: to hơn nhiễu nền bao nhiêu lần
    bargeMinRms: 0.07,
    bargeMs: 250,
    convIdleMs: 28000,    // phiên hội thoại tự đóng sau chừng này im lặng (server có thể đổi)
    wakeLockMs: 1200,     // chống kích hoạt trùng
    graceMs: 600,         // chờ kết quả văn bản trước khi gửi âm thanh
    srRetryMs: 60000,     // lỗi mạng của SpeechRecognition → thử lại sau 60 giây
    fuzzy: 0.82
  };

  // ── DANH SÁCH TỪ — PHẢI KHỚP wake_engine.py (tests/test_wake_siri.py kiểm tra) ──
  var WAKE_PHRASES = [
    'xin chao', 'chao ban', 'chao tro ly', 'chao em', 'chao bot', 'chao ai',
    'tro ly oi', 'ai oi', 'bot oi', 'em oi', 'ban oi', 'oi ai',
    'hey ai', 'hey assistant', 'hey posture', 'hey posture guard', 'hey postureguard', 'ok ai', 'okay ai',
    'posture guard', 'postureguard', 'hello', 'hello ai', 'he lo', 'alo ai'
  ];
  var SHORT_WAKE = ['hi', 'hai', 'alo', 'chao', 'hey', 'helo', 'hello'];
  var CONTEXT_WORDS = ['ai', 'ban', 'tro', 'ly', 'bot', 'em', 'posture', 'guard', 'assistant', 'oi', 'there'];
  var STOP_PHRASES = ['im di', 'dung doc', 'dung lai', 'stop', 'shut up', 'tat giong', 'im lang',
                      'thoi dung', 'dung noi', 'ngung doc', 'ngung noi'];
  var EXIT_PHRASES = ['tam biet', 'ket thuc', 'cam on het', 'thoat', 'bye', 'goodbye',
                      'hen gap lai', 'thoi', 'thoi nhe', 'thoi nha', 'thoi du roi', 'khong can nua',
                      'ket thuc hoi thoai', 'ngung lai', 'het roi'];
  var TAIL_PARTICLES = ['nhe', 'nha', 'a', 'ban', 'nhe ban', 'di', 'ma', 'nghe', 'roi'];
  var EXIT_QUESTION_MARKERS = ['tai sao', 'vi sao', 'sao', 'gi', 'the nao', 'lam sao', 'khong',
                               'bao nhieu', 'nhu the nao', 'co nen'];

  var GREETINGS = ['Mình đây, bạn hỏi gì nào?', 'Có mình đây! Bạn muốn hỏi gì?', 'Mình nghe nè, bạn nói đi.'];
  var BYES = ['Tạm biệt bạn, cần gì cứ gọi mình nhé!', 'Ok, mình nghỉ đây. Cần thì gọi "Xin chào" nhé.'];
  var SORRY = 'Mình chưa trả lời được, bạn nói lại giúp mình nhé.';
  var SORRY_NET = 'Mạng đang chập chờn nên mình chưa trả lời được, bạn hỏi lại giúp mình nhé.';

  // Chữ ngắn trên nút mic (vừa thanh điều hướng điện thoại); giải thích dài nằm trong title.
  var STATE_TEXT = {
    off: 'Mic tắt',
    starting: 'Đang bật mic…',
    listening: 'Chờ "Xin chào"',
    wake: 'Đang nghe…',
    followup: 'Hỏi tiếp đi',
    recording: 'Đang nghe bạn…',
    thinking: 'Đang nghĩ…',
    speaking: 'Đang trả lời',
    paused: 'Tạm dừng',
    offline: 'Mất mạng',
    error: 'Lỗi mic'
  };
  var STATE_HINT = {
    off: 'Mic tắt — chạm để bật trợ lý giọng nói rảnh tay',
    starting: 'Đang xin quyền và bật micro',
    listening: 'Đang chờ — nói "Xin chào" hoặc "Trợ lý ơi" để gọi trợ lý',
    wake: 'Đã nghe thấy tên — bạn hỏi đi',
    followup: 'Đang hội thoại — hỏi bất kỳ điều gì, không cần gọi tên lại. Nói "tạm biệt" để kết thúc',
    recording: 'Đang nghe bạn nói',
    thinking: 'Đang hỏi trợ lý AI',
    speaking: 'Đang trả lời — nói to hoặc "im đi" để ngắt',
    paused: 'Tạm dừng nghe (đang dùng nút mic trong khung chat)',
    offline: 'Mất kết nối mạng — sẽ tự thử lại',
    error: 'Micro gặp lỗi'
  };
  var STATE_CLASS = {
    off: 'pill', starting: 'pill p-a', listening: 'pill p-g', wake: 'pill p-g p-conv', followup: 'pill p-g p-conv',
    recording: 'pill p-a', thinking: 'pill p-a', speaking: 'pill p-a', paused: 'pill',
    offline: 'pill p-r', error: 'pill p-r'
  };

  var DEBUG = false;
  try { DEBUG = /[?&]debug=1\b/.test(window.location.search); } catch (e) {}

  var S = {
    enabled: false, state: '', mode: 'vad', hooks: {}, pauses: {},   // '' → lần setState('off') đầu tiên vẫn báo hook
    stream: null, ctx: null, analyser: null, buf: null, timer: null,
    rec: null, recStart: 0, mime: '',
    noise: 0.01, speechMs: 0, silenceMs: 0, inUtter: false, uttStart: 0, ignoreVadUntil: 0,
    busy: false, quiet: false, abort: null, ttsQueue: [], ttsActive: false, ttsEndAt: 0, loudMs: 0, currentUtter: null,
    extTts: false, synthStuck: false, starting: null, wakeLockUntil: 0, wakeAt: -Infinity, wakeShownUntil: 0, greetedAt: -Infinity, countdownShown: -1,
    // phiên hội thoại
    conv: { open: false, until: 0, idleMs: 28000, turns: 0 },
    // SpeechRecognition
    sr: null, srOn: false, srReadyAt: 0, srTimer: null, srIgnoreUntil: 0, srRetryAt: 0, lastInterimAt: 0,
    // phối hợp văn bản ↔ âm thanh trong một câu
    vadPending: false, turnConsumed: false, pendingSrText: '', forceAudio: false,
    uttInConv: false, uttSrLate: false,
    lastText: '', lastTextAt: 0,
    sessionId: 'voice-' + Math.random().toString(36).slice(2, 10),
    metrics: []
  };
  S.conv.idleMs = CFG.convIdleMs;

  function now() { return performance.now(); }
  function $(id) { return id ? document.getElementById(id) : null; }
  function pick(arr) { return arr[Math.floor(Math.random() * arr.length)]; }
  function dbg() { if (DEBUG) console.log.apply(console, ['[Wake·debug]'].concat([].slice.call(arguments))); }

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

  /** Có dấu "?" hoặc từ hỏi ("dừng lại có tốt không") → là câu hỏi, không phải lệnh. */
  function looksLikeQuestion(text, joined) {
    if (String(text || '').indexOf('?') >= 0) return true;
    var padded = ' ' + joined + ' ';
    return EXIT_QUESTION_MARKERS.some(function (m) { return padded.indexOf(' ' + m + ' ') >= 0; });
  }

  /** Câu ngắn chứa "im đi / dừng lại / dừng đọc / stop…" → dừng ĐỌC, giữ phiên (khớp theo ranh giới từ). */
  function isStop(text) {
    var toks = wordsWithSpans(text).map(function (w) { return w.norm; });
    if (!toks.length || toks.length > 6) return false;
    var joined = toks.join(' ');
    if (looksLikeQuestion(text, joined)) return false;
    var padded = ' ' + joined + ' ';
    return STOP_PHRASES.some(function (p) { return padded.indexOf(' ' + p + ' ') >= 0; });
  }

  function countWords(text) { return wordsWithSpans(text).length; }

  /** "Tạm biệt", "thôi nhé" → kết thúc phiên (bản JS của wake_engine.is_exit_command). */
  function isExit(text) {
    if (String(text || '').indexOf('?') >= 0) return false;
    var toks = wordsWithSpans(text).map(function (w) { return w.norm; });
    if (!toks.length || toks.length > 6) return false;
    while (toks.length > 1 && TAIL_PARTICLES.indexOf(toks[toks.length - 1]) >= 0) toks.pop();
    var joined = toks.join(' ');
    if (EXIT_PHRASES.indexOf(joined) >= 0) return true;
    if (looksLikeQuestion('', joined)) return false;
    return EXIT_PHRASES.some(function (p) {
      return p.indexOf(' ') >= 0 && (joined.indexOf(p + ' ') === 0 ||
        (joined.length > p.length && joined.slice(-(p.length + 1)) === ' ' + p));
    });
  }

  // ═══════════════════════════════════════════════════════════════════════════
  //  TRẠNG THÁI & ĐO ĐỘ TRỄ
  // ═══════════════════════════════════════════════════════════════════════════
  /**
   * Đổi trạng thái + nút mic. label: chữ ngắn trên nút (mặc định STATE_TEXT);
   * hint: giải thích dài (title + hook onState) — ví dụ lý do lỗi micro.
   */
  function setState(st, label, hint) {
    if (S.state === st && !label && !hint) return;
    S.state = st;
    var pill = $(S.hooks.pill || 'wpill'), txt = $(S.hooks.pillText || 'wpt');
    label = label || STATE_TEXT[st] || st;
    hint = hint || STATE_HINT[st] || label;
    if (pill) {
      pill.className = STATE_CLASS[st] || 'pill';
      pill.setAttribute('aria-pressed', S.enabled ? 'true' : 'false');
      pill.setAttribute('data-state', st);
      if (!S.metrics.length || st === 'error' || st === 'off') pill.title = hint;
    }
    if (txt && txt.textContent !== label) txt.textContent = label;
    if (S.hooks.onState) { try { S.hooks.onState(st, label, hint); } catch (e) {} }
  }

  /** Trạng thái lúc rảnh: trong phiên → "Hỏi tiếp đi" + đếm ngược; ngoài phiên → chờ wake word. */
  function setRestingState() {
    if (!S.conv.open) { S.countdownShown = -1; setState('listening'); return; }
    var secs = Math.max(0, Math.ceil((S.conv.until - now()) / 1000));
    if (S.state === 'followup' && secs === S.countdownShown) return;
    S.countdownShown = secs;
    setState('followup', STATE_TEXT.followup + (secs <= 10 ? ' · ' + secs + 's' : ''));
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
    var sum = metricsSummary(), pill = $(S.hooks.pill || 'wpill');
    if (pill && sum.p50_ms != null) {
      pill.title = 'Lượt cuối: ' + entry.ý_định + ' · ' + entry.kênh + ' · tổng ' + entry.tổng_ms + ' ms (chờ ' +
                   (entry.chờ_nói_xong_ms || 0) + ', STT ' + (entry.stt_ms || 0) + ', AI ' + (entry.llm_ms || 0) +
                   ', mạng ' + entry.mạng_ms + ', TTS ' + entry.tts_ms + ' ms)\nĐộ trễ p50 ' + sum.p50_ms +
                   ' ms · p95 ' + sum.p95_ms + ' ms · ' + sum.lượt.length + ' lượt. Chạm để bật/tắt.';
    }
    dbg('độ trễ lượt (' + entry.kênh + ', mục tiêu < 1500 ms):', entry,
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
  //  ÂM BÁO (WebAudio — không dùng file âm thanh)
  // ═══════════════════════════════════════════════════════════════════════════
  /** notes: [[tần số Hz, trễ giây], …]; vol: âm lượng đỉnh. */
  function tone(notes, vol) {
    var ctx = S.ctx;
    if (!ctx) return;
    try {
      if (ctx.state === 'suspended') ctx.resume();
      var t = ctx.currentTime;
      notes.forEach(function (note) {
        var osc = ctx.createOscillator(), gain = ctx.createGain(), at = t + note[1];
        osc.type = 'sine';
        osc.frequency.value = note[0];
        gain.gain.setValueAtTime(0.0001, at);
        gain.gain.exponentialRampToValueAtTime(vol, at + 0.015);
        gain.gain.exponentialRampToValueAtTime(0.0001, at + 0.1);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(at);
        osc.stop(at + 0.12);
      });
      S.ignoreVadUntil = now() + 300;          // VAD không coi tiếng báo là người nói
    } catch (e) { /* trình duyệt chặn âm thanh → bỏ qua, vẫn đổi trạng thái */ }
  }
  function chime() { tone([[880, 0], [1320, 0.11]], 0.18); }          // "ting-ting": mở phiên
  function closeTone() { tone([[660, 0], [440, 0.12]], 0.07); }       // "tút" nhỏ: đóng phiên

  // ═══════════════════════════════════════════════════════════════════════════
  //  PHIÊN HỘI THOẠI
  // ═══════════════════════════════════════════════════════════════════════════
  /** Mở (hoặc gia hạn) phiên: trong phiên mọi câu nói đều được trả lời, không cần wake word. */
  function openConversation(idleSec) {
    if (idleSec > 0) S.conv.idleMs = idleSec * 1000;
    var wasOpen = S.conv.open;
    S.conv.open = true;
    S.conv.until = now() + S.conv.idleMs;
    if (!wasOpen) {
      S.conv.turns = 0;
      dbg('mở phiên hội thoại, tự đóng sau', S.conv.idleMs, 'ms im lặng');
      if (S.hooks.onConversation) { try { S.hooks.onConversation(true, 'wake'); } catch (e) {} }
    }
  }

  function touchConversation() {
    if (S.conv.open) S.conv.until = Math.max(S.conv.until, now() + S.conv.idleMs);
  }

  /** Đóng phiên → quay về chế độ CHỈ nghe wake word. reason: 'exit' | 'timeout' | 'off'. */
  function closeConversation(reason) {
    if (!S.conv.open) return;
    S.conv.open = false;
    S.conv.until = 0;
    S.pendingSrText = '';
    dbg('đóng phiên hội thoại:', reason);
    if (reason === 'timeout') {
      closeTone();
      setState('listening', 'Đã nghỉ — gọi lại nhé', 'Đã kết thúc hội thoại — nói "Xin chào" để gọi lại');
      S.wakeShownUntil = now() + 2500;
    }
    if (S.hooks.onConversation) { try { S.hooks.onConversation(false, reason); } catch (e) {} }
  }

  /** Nghe thấy wake word: ting + rung + "Đang nghe…" + mở khung chat + MỞ PHIÊN ngay (không đợi TTS). */
  function triggerWake() {
    var t = now();
    S.wakeAt = t;
    openConversation(0);
    if (t < S.wakeLockUntil) return;
    S.wakeLockUntil = t + CFG.wakeLockMs;
    abortPending();
    if (ttsBusy()) cancelSpeech();
    chime();
    try { if (navigator.vibrate) navigator.vibrate(30); } catch (e) {}
    setState('wake');
    S.wakeShownUntil = t + 900;
    if (S.hooks.onWake) { try { S.hooks.onWake(); } catch (e) { console.warn(e); } }
  }

  /** Chỉ gọi tên ("Xin chào") → chào ngắn ngay trên máy rồi chờ câu hỏi. */
  function greet() {
    var t = now();
    if (t - S.greetedAt < CFG.wakeLockMs * 2) return;
    S.greetedAt = t;
    var g = pick(GREETINGS);
    if (S.hooks.onReply) { try { S.hooks.onReply(g); } catch (e) {} }
    say(g, touchConversation);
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
      if (rec._keep && rec._chunks.length && rec._onBlob) {
        rec._onBlob(new Blob(rec._chunks, { type: rec.mimeType || S.mime || 'audio/webm' }), rec._vadMs || 0);
      }
      rec._chunks = [];
    };
    try { rec.start(250); } catch (e) { console.warn('[Wake] Không khởi động được recorder:', e); return; }
    S.rec = rec;
    S.recStart = now();
  }

  /** Dừng recorder hiện tại (onBlob ≠ null → giữ bản ghi và trao Blob) rồi mở recorder mới. */
  function restartRecorder(onBlob, vadMs) {
    var old = S.rec;
    S.rec = null;
    if (old && old.state !== 'inactive') {
      old._keep = !!onBlob;
      old._vadMs = vadMs;
      old._onBlob = onBlob || null;
      try { old.stop(); } catch (e) {}
    }
    if (S.enabled) startRecorder();
  }

  // ═══════════════════════════════════════════════════════════════════════════
  //  SPEECHRECOGNITION — nhận wake word + câu hỏi ngay trên máy
  // ═══════════════════════════════════════════════════════════════════════════
  function srClass() { return window.SpeechRecognition || window.webkitSpeechRecognition || null; }

  function stopSR() {
    if (S.srTimer) { clearTimeout(S.srTimer); S.srTimer = null; }
    var r = S.sr;
    S.sr = null;
    S.srOn = false;
    S.srReadyAt = 0;
    if (r) { r.onend = null; r.onresult = null; r.onerror = null; r.onstart = null; try { r.abort(); } catch (e) {} }
  }

  function scheduleSR(ms) {
    if (S.srTimer) clearTimeout(S.srTimer);
    S.srTimer = setTimeout(function () { S.srTimer = null; startSR(); }, Math.max(0, ms || 0));
  }

  /** Bật SpeechRecognition (chỉ ở chế độ "sr", mic đang bật, không có TTS / tạm dừng). */
  function startSR() {
    var R = srClass();
    if (!R || S.mode !== 'sr' || !S.enabled || S.srOn) return;
    if (ttsBusy() || externallyBusy()) { scheduleSR(400); return; }
    var wait = S.srIgnoreUntil - now();
    if (wait > 0) { scheduleSR(wait); return; }
    var r;
    try {
      r = new R();
      r.lang = S.hooks.lang || 'vi-VN';
      r.continuous = true;
      r.interimResults = true;
      r.maxAlternatives = 1;
      r.onstart = function () { S.srReadyAt = now(); };
      r.onresult = onSRResult;
      r.onerror = onSRError;
      r.onend = function () {
        S.srOn = false; S.sr = null; S.srReadyAt = 0;
        if (S.mode === 'sr' && S.enabled) scheduleSR(250);
      };
      r.start();
      S.sr = r;
      S.srOn = true;
    } catch (e) {
      console.info('[Wake] SpeechRecognition không khởi động được → dùng đường dự phòng (VAD)');
      fallbackToVad(false);
    }
  }

  /** Lỗi nghiêm trọng của SpeechRecognition → chuyển sang luồng VAD (vẫn hội thoại bình thường). */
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
    if (S.enabled && !S.busy) setRestingState();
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
   *  • ngoài phiên: chỉ tìm wake word; không có → bỏ qua, KHÔNG gửi gì
   *  • có wake word / trong phiên: câu chốt → gửi văn bản; chỉ gọi tên → chào; "im đi" → dừng đọc;
   *    "tạm biệt / thôi" → chào ngắn và đóng phiên.
   */
  function handleTranscript(text, isFinal) {
    // Đang lặng lẽ nhờ server tìm wake word trong bản ghi âm, mà nhận dạng đã nghe thấy tên → bỏ yêu cầu đó
    if (S.busy && S.quiet && detectWake(text).found) { abortPending(); S.busy = false; S.quiet = false; }
    if (S.busy || S.forceAudio) {                                     // đang chờ AI trả lời
      if (isFinal && (isStop(text) || isExit(text))) {
        var exit = isExit(text);
        stopSpeaking();
        if (exit) closeConversation('exit');
      }
      return;
    }
    var m = detectWake(text);
    if (!S.conv.open) {
      if (!m.found) return;                                           // nói vu vơ → im lặng
      triggerWake();
    } else if (m.found && now() - S.wakeAt > CFG.wakeLockMs) {
      S.wakeAt = now();                                               // gọi tên lại giữa phiên
    }
    if (m.found) text = m.remainder;
    if (!isFinal) return;

    var q = String(text || '').trim(), n = countWords(q);
    if (S.uttSrLate && (S.vadPending || S.inUtter)) return;          // nhận dạng lỡ đầu câu → dùng bản ghi âm
    if (!n) { S.turnConsumed = true; if (m.found) greet(); return; }  // chỉ gọi tên → chào, chờ câu hỏi
    if (isStop(q)) { S.turnConsumed = true; stopSpeaking(); return; }
    if (isExit(q)) {
      S.turnConsumed = true;
      endConversation(true);
      return;
    }
    if (n >= 2 || !S.vadPending) {
      var wait = S.lastInterimAt ? Math.round(now() - S.lastInterimAt) : 0;
      sendText(q, wait);
    } else {
      S.pendingSrText = q;                                            // 1 từ: chờ VAD chốt câu
    }
  }

  // ═══════════════════════════════════════════════════════════════════════════
  //  VÒNG ĐO ÂM LƯỢNG (VAD) — phân câu, ngắt lời, đường âm thanh, hết giờ phiên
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
    // synthStuck: Chrome báo "speaking" mãi sau khi watchdog đã huỷ → không tin cờ đó nữa
    return S.ttsActive || (!S.synthStuck && !!(window.speechSynthesis && window.speechSynthesis.speaking));
  }

  /** TTS (của mình hoặc của dashboard) vừa dừng: nghỉ ngắn, bỏ đoạn ghi lẫn tiếng máy, bật lại nhận dạng. */
  function onTtsEnded() {
    S.ttsEndAt = now();
    S.srIgnoreUntil = S.ttsEndAt + CFG.srCooldownMs;
    S.wakeShownUntil = 0;                                 // nút mic về trạng thái nghe ngay, không giữ chữ cũ
    touchConversation();                                  // đọc xong → phiên tính lại từ đầu
    restartRecorder(null);
    stopSR();
    if (S.mode === 'sr') scheduleSR(CFG.srCooldownMs);
  }

  function tick() {
    if (!S.enabled || !S.analyser) return;
    // AudioContext bị trình duyệt tạm dừng → không đo được âm lượng, nhưng vẫn phải đếm giờ phiên
    // và giữ SpeechRecognition chạy (trước đây return luôn ở đây → phiên không bao giờ hết giờ).
    var suspended = !!(S.ctx && S.ctx.state === 'suspended');
    var level = suspended ? 0 : rms(), t = now(), frame = CFG.frameMs;

    if (S.mode === 'vad' && S.srRetryAt && t > S.srRetryAt && srClass() && navigator.onLine !== false) {
      S.srRetryAt = 0;
      S.mode = 'sr';
      scheduleSR(0);
    }

    if (ttsBusy()) {
      if (S.srOn) stopSR();                     // dừng nhận dạng NGAY khi máy bắt đầu nói
      if (!S.ttsActive) S.extTts = true;        // TTS của dashboard (lời nhắc, trả lời chat)
      touchConversation();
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

    if (externallyBusy()) {
      if (S.srOn) stopSR();
      touchConversation();                      // dùng mic thủ công không làm hết phiên
      if (S.state !== 'paused') setState('paused');
      return;
    }
    if (S.mode === 'sr' && !S.srOn && !S.srTimer) scheduleSR(0);
    if (S.busy) { touchConversation(); return; }
    if (t - S.ttsEndAt < CFG.cooldownMs || t < S.ignoreVadUntil) return;

    if (!S.inUtter) {
      if (S.conv.open && t > S.conv.until) closeConversation('timeout');
      if (level < S.noise * 2.5) S.noise = Math.min(0.05, Math.max(0.002, S.noise * 0.96 + level * 0.04));
      var thr = Math.max(0.015, S.noise * 3);
      if (level > thr) {
        S.speechMs += frame;
        if (S.speechMs >= CFG.startMs) startUtterance(t);
      } else {
        S.speechMs = 0;
        if (t - S.recStart > CFG.prerollMs) restartRecorder(null);
        if (t >= S.wakeShownUntil) setRestingState();
      }
      return;
    }

    touchConversation();
    var thrEnd = Math.max(0.012, S.noise * 2.2);
    S.silenceMs = level > thrEnd ? 0 : S.silenceMs + frame;
    var dur = t - S.uttStart;
    if (S.silenceMs >= CFG.endSilenceMs || dur > CFG.maxUtterMs) endUtterance(dur);
  }

  /** Bắt đầu một câu nói. Ghi nhớ NGAY LÚC NÀY câu có thuộc phiên không và nhận dạng có kịp nghe không. */
  function startUtterance(t) {
    S.inUtter = true;
    S.uttStart = t - S.speechMs;
    S.silenceMs = 0;
    S.vadPending = true;
    S.turnConsumed = false;
    S.pendingSrText = '';
    S.uttInConv = S.conv.open;
    // Nhận dạng chưa chạy kịp khi câu bắt đầu (vừa khởi động lại sau onend / sau TTS) → nó sẽ lỡ
    // đầu câu, kể cả wake word ngoài phiên → câu này phải đi đường âm thanh.
    S.uttSrLate = S.mode === 'sr' && (!S.srReadyAt || S.srReadyAt > S.uttStart - 150);
    touchConversation();                                // đang nói → gia hạn phiên
    if (S.mode === 'vad' || S.conv.open) setState('recording');
  }

  /** Kết thúc một câu nói: quyết định gửi âm thanh hay chờ văn bản, hay bỏ (ngoài phiên). */
  function endUtterance(dur) {
    var vadMs = S.silenceMs, forced = S.forceAudio, srLate = S.uttSrLate;
    var wakeInUtter = S.wakeAt >= S.uttStart - 500;
    var inConv = S.uttInConv || S.conv.open;
    S.inUtter = false;
    S.speechMs = 0;
    S.vadPending = false;
    S.forceAudio = false;
    S.uttSrLate = false;
    if (dur - S.silenceMs < CFG.minUtterMs) { restartRecorder(null); return; }

    if (S.mode === 'vad') {                       // ── đường dự phòng: server lo wake word ──
      var ctl = beginRequest();
      restartRecorder(function (blob, ms) { sendAudio(blob, ms, false, inConv, ctl); }, vadMs);
      return;
    }
    if (!inConv && !forced) {
      // Ngoài phiên, bình thường không gửi gì. Riêng câu ngắn mà nhận dạng đang khởi động lại đúng lúc
      // bắt đầu nói (wake word có thể bị lỡ) → gửi bản ghi âm, server tự tìm wake word (lặng lẽ, không đổi nút).
      if (srLate && dur <= CFG.srLateMaxMs) {
        var ctlW = beginRequest(true);
        restartRecorder(function (blob, ms) { sendAudio(blob, ms, false, false, ctlW); }, vadMs);
        return;
      }
      restartRecorder(null);
      return;
    }
    if (S.turnConsumed && !forced && !srLate) { restartRecorder(null); return; }   // văn bản đã gửi

    if (forced || srLate) {                       // nhận dạng lỡ đầu câu → gửi bản ghi âm đầy đủ ngay
      S.turnConsumed = true;
      var ctl2 = beginRequest();
      restartRecorder(function (blob, ms) { sendAudio(blob, ms, true, true, ctl2); }, vadMs);
      return;
    }
    // Chờ một chút xem SpeechRecognition có trả văn bản (nhanh hơn) không; không có → gửi âm thanh
    restartRecorder(function (blob, ms) {
      setTimeout(function () {
        if (S.busy || S.turnConsumed) return;
        if (S.pendingSrText) { var q = S.pendingSrText; S.pendingSrText = ''; sendText(q, ms); return; }
        S.turnConsumed = true;
        sendAudio(blob, ms, wakeInUtter || inConv, true, beginRequest());
      }, CFG.graceMs);
    }, vadMs);
  }

  /** Ngắt lời: người dùng nói to khi máy đang đọc → dừng đọc, huỷ request, nghe ngay. */
  function bargeIn() {
    dbg('ngắt lời — dừng TTS');
    cancelSpeech();
    abortPending();
    S.busy = false;
    S.ttsEndAt = 0;
    S.srIgnoreUntil = 0;
    restartRecorder(null);            // bỏ phần ghi lẫn tiếng TTS
    if (!S.conv.open) { S.loudMs = 0; if (S.mode === 'sr') scheduleSR(0); return; }   // ngoài phiên: chỉ dừng đọc
    touchConversation();
    S.inUtter = true;
    S.uttStart = now() - CFG.bargeMs;
    S.silenceMs = 0;
    S.vadPending = true;
    S.turnConsumed = false;
    S.uttInConv = true;
    S.uttSrLate = false;
    S.forceAudio = S.mode === 'sr';   // đầu câu bị lỡ khi nhận dạng đang tắt → dùng bản ghi âm đầy đủ
    setState('recording');
    if (S.mode === 'sr') scheduleSR(0);
  }

  /** "Im đi / dừng đọc": huỷ đọc + huỷ request; phiên VẪN MỞ để hỏi tiếp. */
  function stopSpeaking() {
    cancelSpeech();
    abortPending();
    S.busy = false;
    onTtsEnded();
    setRestingState();
    if (S.hooks.onStop) { try { S.hooks.onStop(); } catch (e) {} }
  }

  /** "Tạm biệt / thôi / dừng lại": đóng phiên ngay (câu sau phải gọi tên lại), chào ngắn. */
  function endConversation(sayBye) {
    cancelSpeech();
    abortPending();
    S.busy = false;
    closeConversation('exit');
    setState('listening');
    if (sayBye) {
      var b = pick(BYES);
      if (S.hooks.onReply) { try { S.hooks.onReply(b); } catch (e) {} }
      say(b, null);
    }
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
  /** quiet=true: kiểm tra wake word bằng âm thanh ngoài phiên → không hiện "Đang nghĩ…". */
  function beginRequest(quiet) {
    abortPending();
    S.abort = new AbortController();
    S.busy = true;
    S.quiet = !!quiet;
    S.turnConsumed = true;
    if (!quiet) setState('thinking');
    return S.abort;
  }

  function apiBase() { return S.hooks.apiBase || ''; }

  /** Đường nhanh: trình duyệt đã có văn bản → /api/voice/ask (không Whisper). Luôn thuộc phiên. */
  function sendText(text, waitMs) {
    var ctl = beginRequest(), t0 = now();
    var body = {
      text: text, conversation: true, followup: true, session_id: S.sessionId, skip_wake: true,
      read_math: !!(S.hooks.readMath && S.hooks.readMath()), wait_ms: waitMs || 0
    };
    dbg('gửi văn bản →', text);
    fetch(apiBase() + '/api/voice/ask', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      credentials: 'same-origin', signal: ctl.signal
    }).then(readJson)
      .then(function (res) { if (S.abort !== ctl) return; S.abort = null; handleTurn(res, now() - t0, true, 'văn bản'); })
      .catch(function (err) { onRequestError(err, ctl, true); });
  }

  /**
   * Đường âm thanh → /api/voice/turn.
   * skipWake: trình duyệt đã nghe thấy wake word (X-Skip-Wake). inConv: câu thuộc phiên (X-Conversation).
   */
  function sendAudio(blob, vadMs, skipWake, inConv, ctl) {
    if (S.abort !== ctl) return;                          // đã bị huỷ (ngắt lời / dừng) khi đang ghi
    if (!blob || blob.size < 300) { S.abort = null; S.busy = false; setRestingState(); return; }
    var t0 = now();
    var headers = {
      'Content-Type': blob.type || 'audio/webm',
      'X-Session-Id': S.sessionId,
      'X-Client-Timing': String(Math.round(vadMs || 0))
    };
    if (inConv) { headers['X-Conversation'] = '1'; headers['X-Followup'] = '1'; }   // X-Followup: tên cũ
    if (skipWake) headers['X-Skip-Wake'] = '1';
    if (S.hooks.readMath && S.hooks.readMath()) headers['X-Read-Math'] = '1';
    dbg('gửi âm thanh →', Math.round(blob.size / 1024) + ' KB', headers);
    fetch(apiBase() + '/api/voice/turn', {
      method: 'POST', headers: headers, body: blob, credentials: 'same-origin', signal: ctl.signal
    }).then(readJson)
      .then(function (res) { if (S.abort !== ctl) return; S.abort = null; handleTurn(res, now() - t0, inConv || skipWake, 'âm thanh'); })
      .catch(function (err) { onRequestError(err, ctl, inConv || skipWake); });
  }

  function readJson(r) {
    return r.json().catch(function () { return { success: false, error: '' }; }).then(function (j) {
      if (!r.ok && j && j.success === undefined) j.success = false;
      return j;
    });
  }

  function onRequestError(err, ctl, inConv) {
    if (S.abort === ctl) S.abort = null; else if (err && err.name === 'AbortError') return;
    if (err && err.name === 'AbortError') return;                     // bị huỷ chủ động (ngắt lời / dừng)
    console.warn('[Wake] Lỗi mạng:', err && err.message);
    S.busy = S.quiet = false;
    if (inConv && S.conv.open) { say(SORRY_NET, touchConversation); return; }   // không nuốt câu hỏi
    setState('offline');
    setTimeout(function () { if (S.state === 'offline') setRestingState(); }, 4000);
  }

  /** Câu trả lời của server cho một lượt. sentInConv: lượt này thuộc phiên → không bao giờ im lặng. */
  function handleTurn(res, netMs, sentInConv, channel) {
    S.busy = S.quiet = false;
    res = res || { success: false };
    dbg('lượt', { text: res.text, intent: res.intent, action: res.action, reply: res.reply,
                  ms: Math.round(netMs), server: res.timings, conversation: res.conversation });
    if (res.action === 'stop_speaking') { stopSpeaking(); return; }
    var inConv = sentInConv || S.conv.open;
    if (!res.success || res.intent === 'none' || (!res.reply && !res.action)) {
      if (inConv) {                                                   // trong phiên: xin lỗi, nghe tiếp
        var sorry = res.error || SORRY;
        if (S.hooks.onReply) { try { S.hooks.onReply(sorry); } catch (e) {} }
        say(sorry, touchConversation);
      } else {
        setRestingState();                                            // không có wake word → im lặng
      }
      return;
    }
    var t = now();
    // Chống xử lý trùng chỉ áp dụng NGOÀI phiên: trong phiên, hỏi lại đúng câu cũ vẫn phải được trả lời
    if (!inConv && res.text && res.text === S.lastText && t - S.lastTextAt < CFG.wakeLockMs) { setRestingState(); return; }
    S.lastText = res.text || '';
    S.lastTextAt = t;

    if (res.action === 'end_conversation' || res.conversation === false) closeConversation('exit');
    else {
      if (!S.conv.open && res.is_wake_word) {                         // đường dự phòng: server nghe thấy tên
        chime();
        if (S.hooks.onWake) { try { S.hooks.onWake(); } catch (e) {} }
      }
      openConversation(res.conversation_idle_sec || res.followup_window_sec || 0);
      S.conv.turns++;
    }

    var m = res.timings || {};
    var entry = { lúc: new Date().toLocaleTimeString('vi-VN'), kênh: channel, ý_định: res.intent,
                  chờ_nói_xong_ms: m.vad_ms || 0, stt_ms: m.stt_ms || 0, llm_ms: m.llm_ms || 0,
                  server_ms: m.total_ms || 0, mạng_ms: Math.max(0, Math.round(netMs - (m.total_ms || 0))),
                  tts_ms: null, tổng_ms: null };

    if (res.text && S.hooks.onUserText) S.hooks.onUserText(res.text);
    if (res.action && S.hooks.onAction) {
      try { S.hooks.onAction(res.action, res.action_data || {}); } catch (e) { console.warn(e); }
    }
    var reply = res.reply || (res.intent === 'question' ? SORRY : '');
    if (reply && S.hooks.onReply) S.hooks.onReply(reply);

    var replyAt = now();
    say(res.reply_speech || reply, touchConversation, function () {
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
      setRestingState();
      return;
    }
    stopSR();                                    // chống tự nghe: tắt nhận dạng TRƯỚC khi máy nói
    var chunks = splitSentences(text);
    chunks.forEach(function (c, i) {
      S.ttsQueue.push({ text: c, onStart: i === 0 ? onStart : null, onDone: i === chunks.length - 1 ? onDone : null });
    });
    if (!S.ttsActive) nextUtterance();
  }

  /**
   * Đọc đoạn kế tiếp trong hàng đợi. retryItem: đoạn vừa bị kẹt, đọc lại đúng 1 lần.
   * Watchdog: Chrome đôi khi không gọi onstart (speak ngay sau cancel, giọng online chậm) hoặc
   * không bao giờ gọi onend (giọng Google cắt ngang câu dài) → trước đây ttsActive kẹt = true,
   * nhận dạng không bao giờ bật lại → trợ lý "điếc" tới khi tải lại trang.
   */
  function nextUtterance(retryItem) {
    var item = retryItem || S.ttsQueue.shift();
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
    var finished = false, started = false, watchdog = null;
    function settle() {
      finished = true;
      if (watchdog) { clearTimeout(watchdog); watchdog = null; }
      u.onstart = u.onend = u.onerror = null;
      if (S.currentUtter === u) S.currentUtter = null;
    }
    function done() {
      if (finished) return;
      settle();
      if (item.onDone) item.onDone();
      if (S.ttsActive) nextUtterance();
    }
    function stuck() {
      if (finished || !S.ttsActive) return;
      settle();
      try { window.speechSynthesis.cancel(); } catch (e) {}
      setTimeout(function () {                // cancel xong mà vẫn báo "speaking" → cờ đó hỏng
        S.synthStuck = !!(window.speechSynthesis && window.speechSynthesis.speaking);
      }, 300);
      if (!started && !item.retried) {
        item.retried = true;
        dbg('TTS chưa phát → đọc lại một lần');
        setTimeout(function () { if (S.ttsActive) nextUtterance(item); }, 150);
        return;
      }
      dbg('TTS kẹt → bỏ qua đoạn này, nghe tiếp');
      if (item.onStart) { var f0 = item.onStart; item.onStart = null; f0(); }
      if (item.onDone) item.onDone();
      if (S.ttsActive) nextUtterance();
    }
    u.onstart = function () {
      started = true;
      S.synthStuck = false;
      setState('speaking');
      if (item.onStart) { var f = item.onStart; item.onStart = null; f(); }
      if (watchdog) clearTimeout(watchdog);
      watchdog = setTimeout(stuck, 4000 + item.text.length * CFG.ttsMsPerChar);
    };
    u.onend = done;
    u.onerror = done;
    watchdog = setTimeout(stuck, CFG.ttsStartMs);
    try { window.speechSynthesis.resume(); window.speechSynthesis.speak(u); } catch (e) { done(); }
  }

  // ═══════════════════════════════════════════════════════════════════════════
  //  BẬT / TẮT
  // ═══════════════════════════════════════════════════════════════════════════
  /** Chỉ mở micro khi người dùng bấm bật (hoặc đã bật trước đó và quyền mic còn hiệu lực). */
  function enable() {
    if (S.enabled) return Promise.resolve(true);
    if (S.starting) return S.starting;          // đang xin quyền mic → không mở 2 luồng
    if (!window.isSecureContext || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setState('error', '', micErrorText(null));
      return Promise.resolve(false);
    }
    if (!window.MediaRecorder) {
      setState('error', 'Không ghi âm được', 'Trình duyệt chưa hỗ trợ ghi âm, bạn dùng Chrome, Edge hoặc Safari mới nhất nhé.');
      return Promise.resolve(false);
    }
    setState('starting');
    S.starting = navigator.mediaDevices.getUserMedia({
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
      S.starting = null;
      setState('listening');
      return true;
    }).catch(function (err) {
      console.warn('[Wake] Không bật được mic:', err && err.name);
      S.starting = null;
      setState('error', '', micErrorText(err));
      return false;
    });
    return S.starting;
  }

  function disable() {
    closeConversation('off');
    S.enabled = false;
    stopSR();
    abortPending();
    cancelSpeech();
    if (S.timer) { clearInterval(S.timer); S.timer = null; }
    if (S.rec && S.rec.state !== 'inactive') { S.rec._keep = false; try { S.rec.stop(); } catch (e) {} }
    S.rec = null;
    if (S.stream) S.stream.getTracks().forEach(function (t) { t.stop(); });
    S.stream = null;
    if (S.ctx) { try { S.ctx.close(); } catch (e) {} }
    S.ctx = S.analyser = null;
    S.inUtter = S.busy = false;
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
      setRestingState();
      if (S.mode === 'vad' && srClass()) { S.srRetryAt = 0; S.mode = 'sr'; scheduleSR(0); }
    });
    if (DEBUG) console.info('[Wake] Chế độ gỡ lỗi bật (?debug=1): in từng lượt hội thoại ra console');
    setState('off');
    // Tự bật lại nếu lần trước người dùng đã bật VÀ quyền mic đã được cấp sẵn.
    // NGUYÊN NHÂN GỐC lỗi "gọi được nhưng im lặng": trước đây bật ngay khi tải trang, lúc trang chưa có
    // thao tác nào → Chrome giữ AudioContext ở trạng thái suspended (không chuông, tick() đứng im)
    // và chặn speechSynthesis.speak (không đọc câu trả lời). Giờ chờ cú chạm / phím đầu tiên.
    if (store('pg_wake_on') === '1' && navigator.permissions && navigator.permissions.query) {
      navigator.permissions.query({ name: 'microphone' }).then(function (p) {
        if (p.state !== 'granted' || S.enabled) return;
        var ua = navigator.userActivation;
        if (!ua || ua.hasBeenActive) { enable(); return; }
        setState('off', 'Chạm để bật mic',
                 'Chạm vào trang hoặc nhấn phím bất kỳ để bật lại trợ lý giọng nói (trình duyệt chặn âm thanh trước thao tác đầu tiên)');
        var evs = ['pointerdown', 'keydown'];
        var go = function () {
          evs.forEach(function (ev) { document.removeEventListener(ev, go, true); });
          if (!S.enabled && store('pg_wake_on') === '1') enable();
        };
        evs.forEach(function (ev) { document.addEventListener(ev, go, true); });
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
      touchConversation();
      restartRecorder(null);
      if (S.mode === 'sr') scheduleSR(CFG.srCooldownMs);
    },
    speak: function (text) { say(text, null); },
    stop: stopSpeaking,
    endConversation: function () { endConversation(false); setRestingState(); },
    get state() { return S.state; },
    get mode() { return S.mode; },
    get conversation() {
      return { open: S.conv.open, turns: S.conv.turns,
               remaining_ms: S.conv.open ? Math.max(0, Math.round(S.conv.until - now())) : 0 };
    },
    /** Đang hội thoại / chờ AI / đang đọc → dashboard hoãn lời nhắc tư thế để không cắt ngang. */
    get talking() { return S.enabled && (S.conv.open || S.busy || S.ttsActive); },
    get metrics() { return metricsSummary(); },
    _detectWake: detectWake,
    _isStop: isStop,
    _isExit: isExit,
    _cfg: CFG
  };
})();
