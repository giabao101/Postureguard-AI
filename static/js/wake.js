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
 *   Trạng thái: off · needperm · starting · listening · wake · recording · thinking · speaking
 *               · followup · paused · offline · error
 *
 * TỰ BẬT KHI VÀO TRANG (không cần bấm nút mic) — autoStart():
 *   quyền micro 'granted' → enable() ngay;  'prompt'/không rõ → dải nhắc + bật ở thao tác ĐẦU TIÊN bất kỳ
 *   (pointerdown / touchstart / keydown / scroll, passive, một lần);  'denied' → dải nhắc cách cho phép;
 *   KHÔNG có nút tắt: trợ lý luôn sẵn sàng mỗi khi vào trang (pill mic chỉ hiển thị trạng thái; chạm vào
 *   chỉ để bật khi chưa chạy được, ví dụ còn thiếu quyền micro).
 *   Trình duyệt chặn chuông + giọng đọc tới khi trang có một thao tác → vẫn nghe và trả lời bằng chữ,
 *   nhắc "chạm một lần", câu bị chặn được đọc lại ngay ở lần chạm đó.
 * Tab ẩn → pause('hidden'); mic khung chat → pause('manual-mic') (dừng recorder + huỷ lượt đang chờ).
 *   Trong phiên: KHÔNG cần lặp wake word; mỗi lượt xong và mỗi khi bắt đầu nói đều gia hạn phiên.
 *   Ngoài phiên: không có wake word → KHÔNG gửi gì lên server (trừ khi nhận dạng đang khởi động lại
 *   đúng lúc người dùng bắt đầu nói — khi đó gửi bản ghi âm để server tìm wake word, không bỏ lỡ).
 *
 * HAI CHẾ ĐỘ NGHE (tự chọn):
 * ① "sr" — có SpeechRecognition (Chrome/Edge desktop & Android): nhận wake word ngay trên máy,
 *    câu hỏi đã thành chữ → /api/voice/ask (bỏ Whisper). Câu mà nhận dạng bị lỡ đầu (ví dụ nói
 *    ngay khi máy vừa đọc xong) → gửi bản ghi âm đầy đủ tới /api/voice/turn (X-Skip-Wake).
 * ② "vad" — dự phòng (Safari iOS, Firefox, SpeechRecognition bị chặn not-allowed / service-not-allowed,
 *    hoặc hỏng 5 lần liên tiếp): VAD năng lượng → /api/voice/turn, server tìm wake word;
 *    trong phiên gửi kèm "X-Conversation: 1" (quyết định lúc BẮT ĐẦU nói, không phải lúc gửi).
 *    Nhận dạng tự dừng → bật lại ngay; lỗi liên tiếp → lùi 300 ms → 1 s → 3 s.
 *
 * Chống tự nghe: tắt nhận dạng khi TTS phát, bỏ kết quả nghe được trong lúc đó, bật lại sau ~1,3 s.
 * TTS kẹt (Chrome không gọi onstart/onend) → watchdog tự huỷ, nghe tiếp — không bao giờ treo ở "Đang trả lời".
 * HÀNG ĐỢI GIỌNG ĐỌC DÙNG CHUNG: trả lời trợ lý, trả lời chat, cảnh báo tư thế (ưu tiên: chèn sau câu
 *   đang đọc, hoãn ≤ 2 s nếu người dùng đang nói) → không cắt lời nhau, không tự nghe chính mình.
 * Ngắt lời: to hơn nhiễu nền ×3,5 trong ≥ 250 ms → huỷ TTS + huỷ request (AbortController) → nghe.
 * Không bao giờ nuốt câu hỏi trong phiên: server không hiểu / lỗi / mạng rớt → nói câu xin lỗi ngắn.
 * Ngoài phiên, server báo near_wake (Whisper nghe "sin chào") → "chưa nghe rõ, gọi lại nhé".
 * Gỡ lỗi: ?debug=1 → console in từng lượt {text, intent, action, ms}, p50/p95 và mỗi lần đổi trạng thái:
 *   quyền micro, engine (SR/VAD), lần wake gần nhất, lỗi gần nhất, số lượt (PGWake.debugInfo()).
 *
 * API: PGWake.init(hooks), enable(), activate() (= enable, không bao giờ tắt), disable() (chỉ nội bộ/test),
 *      pause(lý_do), resume(lý_do),
 *      speak(text | [{text, lang}], {priority:'alert', ignoreMute, onDone}), stop(), endConversation(),
 *      debugInfo(), state, mode, enabled, conversation, talking, metrics, _detectWake(text)
 * hooks: pill, pillText, onWake(), onConversation(open, lý_do), onState(state, text, hint), onBanner(kind, text),
 *        onUserText(t), onReply(t), onAction(a, data), onStop(), pickVoice(lang), readMath(), isMuted(), lang, apiBase
 */
(function () {
  'use strict';

  var CFG = {
    frameMs: 30,          // chu kỳ đo âm lượng
    startMs: 120,         // nói liên tục bao lâu thì coi là bắt đầu câu
    endSilenceMs: 700,    // im lặng bao lâu thì coi là nói xong
    maxUtterMs: 9000,     // câu dài nhất
    minUtterMs: 600,      // câu ngắn hơn → không gửi (tiếng ho, gõ bàn, thở — Whisper sẽ "ảo giác")
    gateLoudFrames: 8,    // câu phải có ≥ 8 khung (30 ms) vượt ngưỡng nói mới gửi
    gateRmsFactor: 1.6,   // và RMS trung bình phần có tiếng ≥ nhiễu nền × 1,6
    gainMin: 1.5, gainMax: 4.0,   // khuếch đại tự động (chỉ chỉnh khi đang nói) — giới hạn để không rè
    gainTarget: 0.09,     // RMS mục tiêu sau khuếch đại (0,06–0,12)
    gainEveryMs: 300,
    recBitrate: 128000,   // MediaRecorder audioBitsPerSecond
    wavRate: 16000,       // gửi Whisper: WAV 16 kHz mono đã cắt khoảng lặng đầu/cuối
    trimPadMs: 150,
    weakHintMs: 8000,     // 8 s không bắt được câu nào mà vẫn có tiếng nhỏ → gợi ý micro yếu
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
    srRetryMs: 60000,     // SpeechRecognition hỏng liên tục → dùng VAD, thử lại sau 60 giây
    srBackoffMs: [300, 1000, 3000],   // bật lại nhận dạng sau khi nó dừng: lùi dần khi lỗi liên tiếp
    srMaxFails: 5,        // lỗi liên tiếp tối đa trước khi chuyển sang VAD
    srQuickFailMs: 1500,  // phiên nhận dạng chết sớm hơn chừng này → tính là lỗi
    alertDeferMs: 2000,   // cảnh báo tư thế chờ tối đa chừng này nếu người dùng đang nói dở
    vadStartMin: 0.012, vadStartFactor: 2.2,   // bắt đầu nói: max(0,012; nhiễu × 2,2) — đo SAU khuếch đại
    vadEndMin: 0.010, vadEndFactor: 1.8,       // kết thúc nói: max(0,010; nhiễu × 1,8)
    vadCalibMs: 1500,     // 1,5 s đầu sau khi bật mic: đo nhiễu nền, chưa bắt câu nói
    deafSpeechMs: 5000,   // VAD nghe thấy nói ≥ 5 s mà SpeechRecognition không ra chữ nào → nó "điếc" → VAD
    deadMicMs: 5000,      // tín hiệu micro phẳng tuyệt đối 5 s → micro không gửi âm thanh
    vadWakeMaxMs: 4500,   // ngoài phiên (VAD): câu dài hơn không thể là "Xin chào…" → không gửi
    vadWakeGapMs: 2500,   // ngoài phiên (VAD): tối đa 1 lần gửi tìm wake word mỗi 2,5 s
    pttMinMs: 350,        // chạm-giữ-để-nói: giữ ngắn hơn → bỏ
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
  var SORRY_SHORT = 'Mình chưa nghe rõ, bạn nói lại giúp mình nhé.';
  var SORRY_WAKE = 'Mình chưa nghe rõ, bạn gọi "Xin chào" lại giúp mình nhé.';

  // Chữ trên nút mic (nút tự cắt "…" khi hẹp); giải thích dài nằm trong title.
  var STATE_TEXT = {
    off: 'Đang khởi động trợ lý…',
    needperm: 'Cần quyền micro (chạm để bật)',
    starting: 'Đang bật mic…',
    listening: 'Đang nghe — nói Xin chào',
    wake: 'Đang nghe…',
    followup: 'Đang hội thoại',
    recording: 'Đang nghe bạn…',
    thinking: 'Đang nghĩ…',
    speaking: 'Đang trả lời',
    paused: 'Tạm dừng',
    offline: 'Mất mạng',
    error: 'Lỗi micro'
  };
  var STATE_HINT = {
    off: 'Trợ lý giọng nói chưa chạy — chạm để bật',
    needperm: 'Chạm vào bất kỳ đâu trên trang để cho phép micro và bật trợ lý giọng nói',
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
    off: 'pill', needperm: 'pill p-a', starting: 'pill p-a', listening: 'pill p-g', wake: 'pill p-g p-conv', followup: 'pill p-g p-conv',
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
    srFails: 0, srErr: '', srResults: 0, uttResults: 0, deafMs: 0, preferSR: true,
    // điện thoại / chẩn đoán micro
    mobile: false, ios: false, calibUntil: 0, suspMs: 0, lastResume: 0, flatMs: 0, micDead: false,
    trackEnded: false, levelNow: 0, lastWakeSendAt: -Infinity, dropped: 0, ptt: null,
    net: { mime: '', bytes: 0, wait_ms: null, http: null, intent: null, rms: null, sec: null, text: null },
    // tín hiệu micro: khuếch đại + nén, thống kê câu, gợi ý micro yếu
    gainNode: null, gainVal: 1.5, recStream: null, agcSum: 0, agcN: 0, agcAt: 0,
    uttLoud: 0, uttSum: 0, uttN: 0, tailSum: 0, tailN: 0, lastUttRms: null,
    weakMs: 0, lastUttAt: 0, lastWeakHint: -Infinity, micLabel: '', micRate: null,
    // tự bật / chẩn đoán (?debug=1)
    armed: false, permState: 'chưa hỏi', audioBlocked: false, blockedText: '',
    lastWakeAt: null, lastError: '', banner: '',
    // hàng đợi giọng đọc dùng chung (trả lời + cảnh báo tư thế)
    ttsGroup: 0, currentGroup: 0,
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
      pill.title = label + ' — ' + hint;              // thanh hẹp chỉ còn icon → chữ đầy đủ ở tooltip
    }
    if (txt && txt.textContent !== label) txt.textContent = label;
    if (S.hooks.onState) { try { S.hooks.onState(st, label, hint); } catch (e) {} }
    if (DEBUG && st !== 'followup') dbg('trạng thái →', st, debugInfo());
  }

  /** Thông tin chẩn đoán (?debug=1 in ra mỗi lần đổi trạng thái; PGWake.debugInfo() gọi tay). */
  function debugInfo() {
    var sum = metricsSummary();
    return { quyền_micro: S.permState, engine: !S.enabled ? 'tắt' : (S.ptt ? 'PTT' : (S.mode === 'sr' ? 'SR' : 'VAD')),
             thiết_bị: S.ios ? 'iOS' : (S.mobile ? 'điện thoại' : 'máy tính'), audio_ctx: S.ctx ? S.ctx.state : null,
             mime: S.mime || '(mặc định)', âm_lượng: +S.levelNow.toFixed(4),
             ngưỡng: +thrStart().toFixed(4), micro: S.micLabel || '(mặc định)', sample_rate: S.micRate,
             gain: +S.gainVal.toFixed(2), rms_câu: S.lastUttRms == null ? null : +S.lastUttRms.toFixed(4),
             giây_gửi: S.net.sec, gửi_byte: S.net.bytes,
             chờ_ms: S.net.wait_ms, http: S.net.http, ý_định: S.net.intent, transcript: S.net.text,
             câu_bỏ_qua: S.dropped,
             trạng_thái: S.state, phiên_mở: S.conv.open, số_lượt: S.metrics.length,
             wake_gần_nhất: S.lastWakeAt, lỗi_gần_nhất: S.lastError || null, nhận_dạng_lỗi_liên_tiếp: S.srFails,
             âm_thanh_bị_chặn: S.audioBlocked, p50_ms: sum.p50_ms, p95_ms: sum.p95_ms };
  }

  /**
   * Dải nhắc một dòng đầu trang (dashboard vẽ qua hook onBanner). kind:
   *   'arm'    — chưa cấp quyền: chạm bất kỳ đâu để bật
   *   'denied' — trình duyệt chặn micro
   *   'audio'  — đã nghe được nhưng trình duyệt chặn âm thanh tới khi có một lần chạm
   *   ''       — ẩn
   */
  var BANNER_TEXT = {
    arm: 'Chạm vào bất kỳ đâu để bật trợ lý giọng nói',
    denied: 'Trình duyệt đang chặn micro — bấm biểu tượng ổ khoá cạnh địa chỉ trang để cho phép',
    audio: 'Chạm vào trang một lần để nghe chuông và giọng trả lời của trợ lý',
    tap: 'Chạm vào màn hình một lần để trợ lý nghe được bạn (trình duyệt đang tạm dừng âm thanh)',
    dead: 'Không nghe thấy micro — bấm "Thử lại" (iPhone: Safari ngắt micro khi khoá máy / chuyển ứng dụng / tiết kiệm pin)'
  };
  function banner(kind) {
    if (S.banner === kind) return;
    S.banner = kind;
    if (S.hooks.onBanner) { try { S.hooks.onBanner(kind, kind ? BANNER_TEXT[kind] : ''); } catch (e) {} }
  }

  /** Trình duyệt chặn âm thanh khi trang chưa có thao tác nào → nhắc chạm một lần, giữ câu để đọc lại. */
  function noteAudioBlocked(text) {
    S.audioBlocked = true;
    if (text) S.blockedText = text;
    S.lastError = 'Trình duyệt chặn âm thanh (chưa có thao tác trên trang)';
    banner('audio');
  }

  /** Thao tác đầu tiên của người dùng: mở khoá AudioContext + đọc lại câu vừa bị chặn. */
  function unlockAudio() {
    if (S.ctx && S.ctx.state !== 'running') { try { S.ctx.resume(); } catch (e) {} }
    if (!S.audioBlocked) return;
    S.audioBlocked = false;
    if (S.banner === 'audio') banner('');
    var t = S.blockedText;
    S.blockedText = '';
    if (t) say(t, touchConversation);
  }

  /** Trạng thái lúc rảnh: trong phiên → "Hỏi tiếp đi" + đếm ngược; ngoài phiên → chờ wake word. */
  function setRestingState() {
    if (S.micDead) return;                              // giữ thông báo "Không nghe thấy micro"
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
    var sum = metricsSummary();
    dbg('độ trễ lượt (' + entry.kênh + ', mục tiêu < 1500 ms):', entry,
        '| p50 =', sum.p50_ms, 'ms, p95 =', sum.p95_ms, 'ms');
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
    // iOS/Safari ghi tốt nhất bằng audio/mp4 (webm không có hoặc mới có); trình duyệt khác: webm (mp4 phân
    // mảnh của Chrome khó giải mã hơn) → ogg. Server đọc đuôi file theo Content-Type (api_common.audio_ext).
    var types = S.ios ? ['audio/mp4', 'audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus']
                      : ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'];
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
    S.lastWakeAt = new Date().toLocaleTimeString('vi-VN');
    // Trang chưa có thao tác nào → trình duyệt chặn chuông + giọng đọc: nhắc chạm một lần
    var ua = navigator.userActivation;
    if ((ua && !ua.hasBeenActive) || (S.ctx && S.ctx.state === 'suspended')) noteAudioBlocked('');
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
    rec = newRecorder();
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
      var startedAt = now();
      S.srErr = '';
      r.onstart = function () { S.srReadyAt = now(); };
      r.onresult = onSRResult;
      r.onerror = onSRError;
      r.onend = function () {
        S.srOn = false; S.sr = null; S.srReadyAt = 0;
        if (S.mode !== 'sr' || !S.enabled) return;
        // Chrome tự kết thúc phiên nhận dạng định kỳ → bật lại ngay. Kết thúc vì lỗi hoặc chết sớm
        // (< srQuickFailMs) → lùi dần 300 ms → 1 s → 3 s; 5 lần liên tiếp → dùng VAD, 60 s sau thử lại.
        var failed = !!S.srErr || now() - startedAt < CFG.srQuickFailMs;
        S.srFails = failed ? S.srFails + 1 : 0;
        if (S.srFails >= CFG.srMaxFails) {
          console.info('[Wake] SpeechRecognition hỏng ' + S.srFails + ' lần liên tiếp (' + (S.srErr || 'tự dừng') +
                       ') → dùng đường dự phòng VAD, sẽ thử lại sau');
          S.srFails = 0;
          fallbackToVad(true);
          return;
        }
        scheduleSR(failed ? CFG.srBackoffMs[Math.min(S.srFails - 1, CFG.srBackoffMs.length - 1)] : CFG.srBackoffMs[0]);
      };
      r.start();
      S.sr = r;
      S.srOn = true;
    } catch (e) {
      console.info('[Wake] SpeechRecognition không khởi động được → dùng đường dự phòng (VAD)');
      fallbackToVad(false);
    }
  }

  /**
   * Lỗi SpeechRecognition. 'no-speech' / 'aborted' là bình thường (onend tự bật lại, không tính lỗi).
   * CHỈ 'not-allowed' / 'service-not-allowed' dừng hẳn nhận dạng → VAD. Lỗi khác (network,
   * audio-capture…) → onend thử lại có backoff.
   */
  function onSRError(e) {
    var err = (e && e.error) || '';
    if (err === 'no-speech' || err === 'aborted') return;
    S.srErr = err || 'lỗi lạ';
    S.lastError = 'SpeechRecognition: ' + S.srErr;
    dbg('SpeechRecognition lỗi', S.srErr);
    if (err === 'not-allowed' || err === 'service-not-allowed') {
      console.info('[Wake] SpeechRecognition bị chặn ("' + err + '") → dùng đường dự phòng (VAD + server)');
      fallbackToVad(false);
    }
  }

  function fallbackToVad(retryLater) {
    stopSR();
    S.mode = 'vad';
    if (!retryLater) S.preferSR = false;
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
    S.srFails = 0;                                                    // nhận dạng đang chạy tốt
    S.srResults++;
    S.deafMs = 0;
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
    // NGUYÊN NHÂN GỐC (điện thoại): AudioContext tạo lúc chưa có thao tác chạm ở trạng thái 'suspended'
    // (iOS còn có 'interrupted' sau khi đọc) → analyser trả 0 → VAD không bao giờ thấy tiếng nói.
    // Giờ: thử resume() mỗi giây, quá 1,5 s vẫn chưa chạy → nhắc chạm màn hình.
    var t = now(), frame = CFG.frameMs;
    var running = !!(S.ctx && S.ctx.state === 'running');
    if (S.ctx && !running) {
      if (t - S.lastResume > 1000) { S.lastResume = t; try { S.ctx.resume(); } catch (e) {} }
      S.suspMs += frame;
      if (S.suspMs > 1500 && S.mode === 'vad' && !S.micDead) banner('tap');
    } else if (S.suspMs) {
      S.suspMs = 0;
      if (S.banner === 'tap') banner('');
      S.calibUntil = Math.max(S.calibUntil, t + 600);   // vừa chạy lại → đo lại nhiễu nền chút ít
    }
    var level = running ? rms() : 0;
    S.levelNow = level;
    // Micro "chết": tín hiệu phẳng tuyệt đối (micro thật luôn có nhiễu) 5 s → báo + nút thử lại,
    // không treo "Đang nghe" vô hạn. Có tín hiệu lại → tự hết.
    if (running && !externallyBusy() && !ttsBusy()) {
      if (level < 1e-5) S.flatMs += frame;
      else if (S.flatMs || S.micDead) {
        S.flatMs = 0;
        if (S.micDead && !S.trackEnded) { S.micDead = false; if (S.banner === 'dead') banner(''); setRestingState(); }
      }
      if (S.flatMs >= CFG.deadMicMs && !S.micDead) markMicDead('Micro không gửi âm thanh (tín hiệu phẳng 5 giây)');
    }
    if (S.micDead) return;

    if (S.mode === 'vad' && S.preferSR && S.srRetryAt && t > S.srRetryAt && srClass() && navigator.onLine !== false) {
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
      if (S.state !== 'paused' && !S.ptt) setState('paused');     // đang chạm-giữ-để-nói: giữ "Đang ghi"
      return;
    }
    if (S.mode === 'sr' && !S.srOn && !S.srTimer) scheduleSR(0);
    if (S.busy) { touchConversation(); return; }
    if (t - S.ttsEndAt < CFG.cooldownMs || t < S.ignoreVadUntil) return;

    if (!S.inUtter) {
      if (S.conv.open && t > S.conv.until) closeConversation('timeout');
      if (t < S.calibUntil) {                    // hiệu chỉnh nhiễu nền (không bắt câu nói)
        // bỏ qua tiếng to (người đang nói lúc đo) → nhiễu nền không bị đẩy lên làm "điếc" VAD
        if (running && level < Math.max(0.02, S.noise * 4)) S.noise = Math.min(0.05, Math.max(0.001, S.noise * 0.85 + level * 0.15));
        S.speechMs = 0;
        return;
      }
      if (level < S.noise * 2.5) S.noise = Math.min(0.05, Math.max(0.001, S.noise * 0.96 + level * 0.04));
      var thr = thrStart();                     // tương đối theo nhiễu nền, có sàn tối thiểu
      if (level > thr) {
        S.speechMs += frame;
        if (S.speechMs >= CFG.startMs) startUtterance(t, level);
      } else {
        S.speechMs = 0;
        // tiếng nhỏ hơn ngưỡng kéo dài mà 8 s không bắt được câu nào → gợi ý micro yếu (1 lần / phút)
        if (level > S.noise * 1.5) S.weakMs += frame; else S.weakMs = Math.max(0, S.weakMs - frame / 4);
        if (S.weakMs >= 2500 && t - S.lastUttAt > CFG.weakHintMs && t - S.lastWeakHint > 60000) {
          S.lastWeakHint = t; S.weakMs = 0;
          hint('Micro yếu — vào ⚙️ chọn micro khác hoặc nói gần hơn');
        }
        if (t - S.recStart > CFG.prerollMs) restartRecorder(null);
        if (t >= S.wakeShownUntil) setRestingState();
      }
      return;
    }

    touchConversation();
    autoGain(level, t);
    var te = thrEndVal();
    if (level > te) {
      S.silenceMs = 0;
      S.uttSum += S.tailSum + level; S.uttN += S.tailN + 1;   // khoảng lặng giữa câu tính vào câu
      S.tailSum = S.tailN = 0;
      if (level > thrStart()) S.uttLoud++;
    } else {
      S.silenceMs += frame;
      S.tailSum += level; S.tailN++;              // đuôi im lặng: KHÔNG tính vào RMS câu
    }
    var dur = t - S.uttStart;
    if (S.silenceMs >= CFG.endSilenceMs || dur > CFG.maxUtterMs) endUtterance(dur);
  }

  /** Bắt đầu một câu nói. Ghi nhớ NGAY LÚC NÀY câu có thuộc phiên không và nhận dạng có kịp nghe không. */
  function startUtterance(t, level) {
    S.inUtter = true;
    var k = Math.max(1, Math.round(S.speechMs / CFG.frameMs));   // các khung đã vượt ngưỡng lúc bắt đầu
    S.uttLoud = k; S.uttN = k; S.uttSum = (level || 0) * k; S.tailSum = S.tailN = 0;
    S.lastUttAt = t; S.weakMs = 0;
    S.uttStart = t - S.speechMs;
    S.silenceMs = 0;
    S.vadPending = true;
    S.turnConsumed = false;
    S.pendingSrText = '';
    S.uttInConv = S.conv.open;
    S.uttResults = S.srResults;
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
    var uttResultsAtStart = S.uttResults;
    // CỔNG CHẶN AUDIO RÁC (lớp 1 chống "ảo giác" Whisper): đủ dài, đủ khung có tiếng, đủ năng lượng —
    // nếu không, đó là thở / gõ phím / quạt → không gửi gì, chỉ báo "Chưa nghe thấy giọng nói".
    var speechMs = dur - S.silenceMs, avgRms = S.uttN ? S.uttSum / S.uttN : 0;
    S.lastUttRms = avgRms;
    if (speechMs < CFG.minUtterMs || S.uttLoud < CFG.gateLoudFrames || avgRms < S.noise * CFG.gateRmsFactor) {
      S.dropped++;
      dbg('bỏ câu không đủ tiếng nói', { ms: Math.round(speechMs), khung_to: S.uttLoud, rms: +avgRms.toFixed(4) });
      restartRecorder(null);
      if (inConv || S.mode === 'vad') noVoice();
      return;
    }

    // SpeechRecognition "điếc" (Android: micro đang bị chính trang giữ; mạng / quyền): VAD nghe thấy
    // người nói mà nhận dạng không ra một chữ nào, cộng dồn ≥ 5 s → chuyển hẳn sang VAD, câu này gửi luôn.
    if (S.mode === 'sr' && !srLate && !forced) {
      S.deafMs = S.srResults === S.uttResults ? S.deafMs + (dur - S.silenceMs) : 0;
      if (S.deafMs >= CFG.deafSpeechMs) {
        console.info('[Wake] SpeechRecognition không ra chữ dù có người nói ' + Math.round(S.deafMs / 1000) +
                     ' s → dùng VAD + server');
        S.lastError = 'SpeechRecognition không trả kết quả → đã chuyển sang VAD';
        S.deafMs = 0;
        fallbackToVad(true);
        S.lastWakeSendAt = -Infinity;
      }
    }

    if (S.mode === 'vad') {                       // ── VAD: server lo wake word ──
      var tEnd = now();
      if (!inConv) {
        // Ngoài phiên chỉ gửi câu NGẮN (wake word) và thưa (≤ 1 lần / 2,5 s) → nói chuyện vu vơ không thành
        // hàng loạt request rác; trong phiên thì câu nào cũng gửi.
        if (dur > CFG.vadWakeMaxMs || tEnd - S.lastWakeSendAt < CFG.vadWakeGapMs) {
          S.dropped++;
          restartRecorder(null);
          setRestingState();
          return;
        }
        S.lastWakeSendAt = tEnd;
      }
      var ctl = beginRequest(!inConv);             // tìm wake word: không hiện "Đang nghĩ…"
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
        // NGUYÊN NHÂN GỐC "Hãy subscribe cho kênh…" trên laptop: trước đây SR không ra chữ nào (thực ra là
        // không ai nói — VAD bắt tiếng gõ phím / quạt) thì vẫn gửi đoạn ghi âm gần im lặng cho Whisper.
        // SR nhận dạng tốt mà không nghe ra một chữ → không có tiếng nói → KHÔNG gửi.
        if (S.srResults === uttResultsAtStart) { S.dropped++; noVoice(); return; }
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
    // Cắt khoảng gần im lặng đầu/cuối + đổi sang WAV 16 kHz (giải mã được thì làm, không thì gửi nguyên)
    prepareAudio(blob).then(function (p) {
      if (S.abort !== ctl) return;
      if (p.empty) {                                      // cả bản ghi không có đoạn nào ra tiếng nói
        S.abort = null; S.busy = S.quiet = false;
        S.dropped++;
        noVoice();
        return;
      }
      sendPrepared(p.blob, vadMs, skipWake, inConv, ctl, p.sec);
    });
  }

  function sendPrepared(blob, vadMs, skipWake, inConv, ctl, sec) {
    S.net = { mime: (blob && blob.type) || S.mime, bytes: blob ? blob.size : 0, wait_ms: null, http: null,
              intent: null, rms: S.lastUttRms, sec: sec == null ? null : +sec.toFixed(2), text: null };
    if (!blob || blob.size < 300) {
      // thiếu dữ liệu (recorder chưa kịp ghi / micro không thu) → báo rõ, trong phiên thì xin lỗi
      S.abort = null; S.busy = S.quiet = false;
      S.lastError = 'Bản ghi quá ngắn (' + (blob ? blob.size : 0) + ' byte) — micro có thể không thu được tiếng';
      dbg(S.lastError);
      if (inConv) { if (S.hooks.onReply) { try { S.hooks.onReply(SORRY_SHORT); } catch (e) {} } say(SORRY_SHORT, touchConversation); }
      else setRestingState();
      return;
    }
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
    var post = function () {
      return fetch(apiBase() + '/api/voice/turn', {
        method: 'POST', headers: headers, body: blob, credentials: 'same-origin', signal: ctl.signal
      });
    };
    post().catch(function (err) {                    // lỗi mạng (không phải bị huỷ) → thử lại đúng 1 lần
      if (err && err.name === 'AbortError') throw err;
      dbg('gửi âm thanh lỗi mạng → thử lại 1 lần');
      return post();
    }).then(function (r) { S.net.http = r.status; return readJson(r); })
      .then(function (res) {
        S.net.wait_ms = Math.round(now() - t0);
        S.net.intent = res && res.intent;
        if (DEBUG) S.net.text = (res && res.text) || '';        // lời nhận về: CHỈ hiện ở chế độ gỡ lỗi
        if (S.abort !== ctl) return;
        S.abort = null;
        handleTurn(res, now() - t0, inConv || skipWake, 'âm thanh');
      })
      .catch(function (err) {
        if (!(err && err.name === 'AbortError')) S.lastError = 'Gửi âm thanh lỗi: ' + ((err && err.message) || err);
        onRequestError(err, ctl, inConv || skipWake);
      });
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
      } else if (res.near_wake) {
        // Ngoài phiên, Whisper nghe GẦN giống tên gọi ("sin chào") → người dùng đã gọi mà nghe sai:
        // xin lỗi ngắn thay vì nuốt lượt (câu nói vu vơ khác vẫn im lặng)
        if (S.hooks.onReply) { try { S.hooks.onReply(SORRY_WAKE); } catch (e) {} }
        say(SORRY_WAKE, null);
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

  /**
   * Hàng đợi giọng đọc DÙNG CHUNG cho trả lời của trợ lý, trả lời chat và cảnh báo tư thế.
   * text: chuỗi, hoặc mảng đoạn [{text, lang:'vi'|'en'}] (đọc song ngữ).
   * opts.priority === 'alert': chèn ngay SAU câu đang đọc dở (không cắt lời), TRƯỚC các câu chờ khác.
   * opts.ignoreMute: bỏ qua nút tắt giọng đọc của khung chat (lời nhắc tư thế có công tắc riêng).
   * Mọi câu đều đi qua đây nên cơ chế chống tự nghe (tắt nhận dạng khi đọc, chờ 1,3 s) áp dụng cho tất cả.
   */
  function say(text, onDone, onStart, opts) {
    opts = opts || {};
    var parts = (Array.isArray(text) ? text : [{ text: text }])
      .filter(function (p) { return p && p.text && String(p.text).trim(); });
    var muted = !opts.ignoreMute && S.hooks.isMuted && S.hooks.isMuted();
    if (!parts.length || muted || !window.speechSynthesis) {
      if (onStart) onStart();
      if (onDone) onDone();
      S.ttsEndAt = now();
      setRestingState();
      return;
    }
    stopSR();                                    // chống tự nghe: tắt nhận dạng TRƯỚC khi máy nói
    var group = ++S.ttsGroup, chunks = [];
    parts.forEach(function (p) {
      splitSentences(p.text).forEach(function (c) { chunks.push({ text: c, lang: p.lang || '' }); });
    });
    var items = chunks.map(function (c, i) {
      return { text: c.text, lang: c.lang, group: group, alert: opts.priority === 'alert',
               onStart: i === 0 ? onStart : null, onDone: i === chunks.length - 1 ? onDone : null };
    });
    if (opts.priority === 'alert') {
      var at = 0;                                // sau phần còn lại của câu đang đọc, trước câu khác
      while (at < S.ttsQueue.length && S.ttsQueue[at].group === S.currentGroup) at++;
      S.ttsQueue.splice.apply(S.ttsQueue, [at, 0].concat(items));
    } else {
      S.ttsQueue = S.ttsQueue.concat(items);
    }
    if (!S.ttsActive) nextUtterance();
  }

  /**
   * Cảnh báo tư thế: KHÔNG cắt lời người dùng — đang nói dở (VAD đang ghi / vừa có kết quả nhận dạng
   * tạm) thì hoãn, tối đa CFG.alertDeferMs, rồi chèn vào hàng đợi với ưu tiên cao.
   */
  function speakAlert(text, opts) {
    var t0 = now();
    (function attempt() {
      var userTalking = S.inUtter || (S.lastInterimAt && now() - S.lastInterimAt < 700);
      if (userTalking && now() - t0 < CFG.alertDeferMs) { setTimeout(attempt, 200); return; }
      say(text, opts && opts.onDone, null, { priority: 'alert', ignoreMute: true });
    })();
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
      S.currentGroup = 0;
      onTtsEnded();
      return;
    }
    S.ttsActive = true;
    S.currentGroup = item.group;
    var u = new SpeechSynthesisUtterance(item.text);
    var isVi = item.lang ? item.lang === 'vi' :
      (/[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]/i.test(item.text) ||
       !/\b(the|is|are|you|and)\b/i.test(item.text));
    u.lang = isVi ? 'vi-VN' : 'en-US';
    var v = S.hooks.pickVoice ? S.hooks.pickVoice(isVi ? 'vi' : 'en') : null;
    if (v) u.voice = v;
    u.rate = item.alert ? 1.0 : 1.05;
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
    u.onerror = function (e) {
      // Chrome chặn giọng đọc khi trang chưa có thao tác nào → giữ câu, đọc lại ở lần chạm đầu tiên
      if (e && e.error === 'not-allowed') noteAudioBlocked(item.text);
      done();
    };
    watchdog = setTimeout(stuck, CFG.ttsStartMs);
    try { window.speechSynthesis.resume(); window.speechSynthesis.speak(u); } catch (e) { done(); }
  }

  // ═══════════════════════════════════════════════════════════════════════════
  //  BẬT / TẮT
  // ═══════════════════════════════════════════════════════════════════════════
  function enable() {
    if (S.enabled) return Promise.resolve(true);
    if (S.starting) return S.starting;          // đang xin quyền mic → không mở 2 luồng
    disarm();
    if (!window.isSecureContext || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      S.lastError = micErrorText(null);
      setState('error', '', S.lastError);
      return Promise.resolve(false);
    }
    if (!window.MediaRecorder) {
      S.lastError = 'Trình duyệt chưa hỗ trợ ghi âm';
      setState('error', 'Không ghi âm được', 'Trình duyệt chưa hỗ trợ ghi âm, bạn dùng Chrome, Edge hoặc Safari mới nhất nhé.');
      return Promise.resolve(false);
    }
    setState('starting');
    S.starting = openMic().then(function (stream) {
      S.stream = stream;
      S.permState = 'granted';
      (stream.getAudioTracks ? stream.getAudioTracks() : []).forEach(function (tr) {
        // iOS ngắt micro khi khoá máy / chuyển ứng dụng / tiết kiệm pin → báo, quay lại trang tự bật lại
        tr.onended = function () {
          if (S.stream === stream) markMicDead('Trình duyệt đã ngắt micro (khoá màn hình, chuyển ứng dụng hoặc tiết kiệm pin)', true);
        };
      });
      var Ctx = window.AudioContext || window.webkitAudioContext;
      S.ctx = new Ctx();
      buildGraph(stream);
      if (S.ctx.state === 'suspended') S.ctx.resume();
      S.mime = pickMime();
      S.enabled = true;
      S.srFails = 0;
      // Điện thoại: SpeechRecognition không dùng chung micro với getUserMedia/MediaRecorder của trang
      // (Android: không ra chữ; iOS: dừng liên tục) → dùng VAD + Whisper. Máy tính: SR (nhanh hơn).
      S.preferSR = !!srClass() && !S.mobile;
      S.mode = S.preferSR ? 'sr' : 'vad';
      S.noise = 0.01;
      S.calibUntil = now() + CFG.vadCalibMs;
      S.flatMs = S.suspMs = S.deafMs = 0;
      S.micDead = S.trackEnded = false;
      if (!externallyBusy()) startRecorder();
      S.timer = setInterval(tick, CFG.frameMs);
      if (S.mode === 'sr') startSR();
      else console.info('[Wake] ' + (S.mobile ? 'Điện thoại' : 'Trình duyệt không có SpeechRecognition') +
                        ' → nghe bằng VAD + server (mime ' + (S.mime || 'mặc định') + ')');
      S.starting = null;
      if (S.banner !== 'audio') banner('');
      setState('listening');
      return true;
    }).catch(function (err) {
      console.warn('[Wake] Không bật được mic:', err && err.name);
      S.starting = null;
      S.lastError = micErrorText(err);
      var n = (err && err.name) || '';
      if (n === 'NotAllowedError' || n === 'SecurityError' || n === 'PermissionDeniedError') {
        S.permState = 'denied';
        banner('denied');
        setState('error', 'Cần quyền micro', S.lastError);
      } else {
        setState('error', '', S.lastError);
      }
      return false;
    });
    return S.starting;
  }

  /** Tắt hẳn micro — chỉ dùng nội bộ / test: người dùng KHÔNG có nút tắt trợ lý. */
  function disable() {
    closeConversation('off');
    disarm();
    S.enabled = false;
    stopSR();
    abortPending();
    cancelSpeech();
    if (S.timer) { clearInterval(S.timer); S.timer = null; }
    stopRecorder();
    if (S.stream) S.stream.getTracks().forEach(function (t) { t.stop(); });
    S.stream = null;
    if (S.ctx) { try { S.ctx.close(); } catch (e) {} }
    S.ctx = S.analyser = null;
    S.inUtter = S.busy = S.quiet = false;
    setState('off');
  }

  function stopRecorder() {
    var old = S.rec;
    S.rec = null;
    if (old && old.state !== 'inactive') { old._keep = false; try { old.stop(); } catch (e) {} }
  }

  // ── TỰ BẬT KHI VÀO TRANG (không cần bấm nút mic) ──────────────────────────────
  function armEvents() {        // tạo lúc dùng (không chạm `document` khi nạp file → chạy được trong test Node)
    return [[document, 'pointerdown'], [document, 'touchstart'], [document, 'keydown'], [window, 'scroll']];
  }
  function onFirstInteraction() {
    disarm();
    if (!S.enabled) enable();
  }
  /** Chưa có quyền micro: chờ thao tác ĐẦU TIÊN bất kỳ trên trang (chỉ một lần) rồi bật. */
  function arm() {
    if (S.armed || S.enabled) return;
    S.armed = true;
    armEvents().forEach(function (p) { p[0].addEventListener(p[1], onFirstInteraction, { passive: true, capture: true }); });
    setState('needperm');
    banner('arm');
  }
  function disarm() {
    if (!S.armed) return;
    S.armed = false;
    armEvents().forEach(function (p) { p[0].removeEventListener(p[1], onFirstInteraction, { passive: true, capture: true }); });
  }
  /**
   * Quyền micro: 'granted' → bật NGAY (không chờ bấm); 'prompt' / không rõ → chờ một chạm bất kỳ;
   * 'denied' → dải nhắc cách cho phép. Luôn chạy mỗi lần vào trang (không có trạng thái "đã tắt").
   */
  function autoStart() {
    var q = (navigator.permissions && navigator.permissions.query)
      ? navigator.permissions.query({ name: 'microphone' }).then(function (p) {
          p.onchange = function () {                     // người dùng đổi quyền trong cài đặt trình duyệt
            S.permState = p.state;
            if (p.state === 'granted' && !S.enabled) enable();
          };
          return p.state;
        }).catch(function () { return 'không rõ'; })
      : Promise.resolve('không rõ');
    q.then(function (st) {
      S.permState = st;
      if (S.enabled || S.starting) return;
      if (st === 'granted') { enable(); return; }
      if (st === 'denied') {
        S.lastError = micErrorText({ name: 'NotAllowedError' });
        banner('denied');
        setState('error', 'Cần quyền micro', S.lastError);
        return;
      }
      arm();
    });
  }

  function init(hooks) {
    S.hooks = hooks || {};
    var ua = (navigator.userAgent || '');
    S.ios = /iPhone|iPad|iPod/i.test(ua) || (/Macintosh/.test(ua) && (navigator.maxTouchPoints || 0) > 1);
    S.mobile = S.ios || /Android|Mobi/i.test(ua);
    if (DEBUG) debugPanel();
    var pill = $(S.hooks.pill || 'wpill'), txt = $(S.hooks.pillText || 'wpt');
    if (pill) {
      pill.style.cursor = 'pointer';
      pill.setAttribute('role', 'button');
      pill.setAttribute('tabindex', '0');
      pill.title = 'Trợ lý giọng nói — luôn sẵn sàng, nói "Xin chào" để gọi';
      pill.addEventListener('click', activate);          // chỉ BẬT (khi chưa chạy), không bao giờ tắt
      pill.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); activate(); } });
    }
    if (txt) txt.setAttribute('aria-live', 'polite');   // trình đọc màn hình báo trạng thái
    // Thao tác bất kỳ: mở khoá AudioContext (iOS/Safari, Chrome) + đọc lại câu bị chặn
    ['pointerdown', 'touchend', 'keydown', 'click'].forEach(function (ev) {
      document.addEventListener(ev, unlockAudio, { passive: true, capture: true });
    });
    window.addEventListener('offline', function () { if (S.enabled) setState('offline'); });
    window.addEventListener('online', function () {
      if (!S.enabled) return;
      setRestingState();
      if (S.mode === 'vad' && S.preferSR && srClass()) { S.srRetryAt = 0; S.mode = 'sr'; scheduleSR(0); }
    });
    // Tab ẩn → tạm dừng nghe (trình duyệt cũng tự dừng nhận dạng); quay lại → nghe tiếp
    document.addEventListener('visibilitychange', function () {
      if (document.hidden) pause('hidden'); else resume('hidden');
    });
    if (DEBUG) console.info('[Wake] Chế độ gỡ lỗi bật (?debug=1): in từng lượt hội thoại + trạng thái ra console');
    setState('off');
    autoStart();
  }

  /** Chạm pill mic / nút "Bật trợ lý": bật nếu chưa chạy (thiếu quyền, lỗi). KHÔNG có thao tác tắt. */
  function activate() { return S.micDead ? retry() : (S.enabled ? Promise.resolve(true) : enable()); }

  /**
   * Tạm dừng nghe vì lý do `why` ('manual-mic' = đang dùng mic của khung chat, 'hidden' = tab ẩn).
   * Dừng nhận dạng + recorder (không bao giờ có 2 luồng cùng ghi âm), huỷ lượt đang chờ server.
   */
  function pause(why) {
    S.pauses[why || 'x'] = true;
    stopSR();
    stopRecorder();
    S.inUtter = S.vadPending = false;
    S.speechMs = 0;
    if (why === 'manual-mic') { abortPending(); S.busy = S.quiet = false; }
  }

  function resume(why) {
    S.pauses[why || 'x'] = false;
    if (why === 'hidden' && S.micDead && S.trackEnded) { retry(); return; }   // iOS ngắt micro lúc ẩn tab
    if (!S.enabled || externallyBusy()) return;
    S.ttsEndAt = now();
    touchConversation();
    restartRecorder(null);
    if (S.mode === 'sr') { S.srFails = 0; scheduleSR(CFG.srCooldownMs); }
    setRestingState();
  }

  // ═══════════════════════════════════════════════════════════════════════════
  //  CHẤT LƯỢNG MICRO: chọn thiết bị, constraint, khuếch đại + nén, cắt khoảng lặng, WAV
  // ═══════════════════════════════════════════════════════════════════════════
  function lsGet(k) { try { return localStorage.getItem(k) || ''; } catch (e) { return ''; } }
  function lsSet(k, v) { try { if (v) localStorage.setItem(k, v); else localStorage.removeItem(k); } catch (e) {} }
  function thrStart() { return Math.max(CFG.vadStartMin, S.noise * CFG.vadStartFactor); }
  function thrEndVal() { return Math.max(CFG.vadEndMin, S.noise * CFG.vadEndFactor); }

  function isPermError(e) {
    var n = (e && e.name) || '';
    return n === 'NotAllowedError' || n === 'SecurityError' || n === 'PermissionDeniedError';
  }
  /**
   * Xin micro: thiết bị đã chọn (localStorage 'pg_mic_device') + khử vọng / khử ồn / tự cân âm lượng,
   * mono, 48 kHz. Không được (OverconstrainedError, micro đã rút…) → bỏ sampleRate → bỏ thiết bị đã chọn
   * → {audio:true}. Lỗi quyền thì báo luôn, không thử tiếp.
   */
  function openMic() {
    var dev = lsGet('pg_mic_device');
    var c = function (withDev, withRate) {
      var a = { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 };
      if (withRate) a.sampleRate = 48000;
      if (withDev && dev) a.deviceId = { exact: dev };
      return { audio: a };
    };
    var gum = function (cons) { return navigator.mediaDevices.getUserMedia(cons); };
    return gum(c(true, true))
      .catch(function (e) { if (isPermError(e)) throw e; return gum(c(true, false)); })
      .catch(function (e) {
        if (isPermError(e)) throw e;
        if (dev) { lsSet('pg_mic_device', ''); S.lastError = 'Micro đã chọn không dùng được → dùng micro mặc định'; }
        return gum({ audio: true });
      });
  }

  /**
   * micro → GainNode (tự động 1,5–4×) → DynamicsCompressor (−24 dB, 3:1, 3 ms / 250 ms) → [đo VAD]
   *                                                                   └→ MediaStreamDestination → MediaRecorder
   * Giọng nhỏ / xa (điện thoại) được nâng lên mà không vỡ tiếng. Thiếu API (trình duyệt cũ) → nối thẳng.
   */
  function buildGraph(stream) {
    var ctx = S.ctx, src = ctx.createMediaStreamSource(stream);
    S.analyser = ctx.createAnalyser();
    S.analyser.fftSize = 1024;
    S.buf = new Float32Array(S.analyser.fftSize);
    S.gainNode = null;
    S.recStream = null;
    S.gainVal = S.mobile ? 2.5 : CFG.gainMin;
    if (ctx.createGain && ctx.createDynamicsCompressor && ctx.createMediaStreamDestination) {
      var g = ctx.createGain(), comp = ctx.createDynamicsCompressor(), dest = ctx.createMediaStreamDestination();
      g.gain.value = S.gainVal;
      comp.threshold.value = -24;
      comp.knee.value = 12;
      comp.ratio.value = 3;
      comp.attack.value = 0.003;
      comp.release.value = 0.25;
      src.connect(g); g.connect(comp); comp.connect(S.analyser); comp.connect(dest);
      S.gainNode = g;
      S.recStream = dest.stream;
    } else {
      src.connect(S.analyser);
    }
    var tr = stream.getAudioTracks ? stream.getAudioTracks()[0] : null;
    var st = tr && tr.getSettings ? tr.getSettings() : {};
    S.micLabel = (tr && tr.label) || '';
    S.micRate = st.sampleRate || ctx.sampleRate || null;
    S.micId = st.deviceId || '';
  }

  /** Khuếch đại tự động mỗi 300 ms — CHỈ khi đang nói (không kéo nhiễu nền lên lúc im lặng). */
  function autoGain(level, t) {
    if (!S.gainNode) return;
    S.agcSum += level; S.agcN++;
    if (t - S.agcAt < CFG.gainEveryMs) return;
    var avg = S.agcSum / S.agcN;
    S.agcSum = S.agcN = 0; S.agcAt = t;
    if (avg < 1e-4) return;
    var raw = avg / S.gainVal;                       // mức trước khuếch đại (xấp xỉ)
    var want = Math.max(CFG.gainMin, Math.min(CFG.gainMax, CFG.gainTarget / raw));
    S.gainVal += (want - S.gainVal) * 0.5;
    try { S.gainNode.gain.setTargetAtTime(S.gainVal, S.ctx.currentTime, 0.1); }
    catch (e) { S.gainNode.gain.value = S.gainVal; }
  }

  /** Luồng để ghi âm: đã khuếch đại + nén nếu AudioContext đang chạy (bị treo thì luồng đó im lặng). */
  function recSource() {
    return (S.recStream && S.ctx && S.ctx.state === 'running') ? S.recStream : S.stream;
  }

  function newRecorder() {
    var opts = { audioBitsPerSecond: CFG.recBitrate };
    if (S.mime) opts.mimeType = S.mime;
    try { return new MediaRecorder(recSource(), opts); }
    catch (e) { try { return new MediaRecorder(recSource()); } catch (e2) { return new MediaRecorder(S.stream); } }
  }

  /** Câu không có tiếng nói thật → không gửi; báo nhẹ trên nút mic 1,5 s. */
  function noVoice() {
    S.wakeShownUntil = now() + 1500;
    setState(S.conv.open ? 'followup' : 'listening', 'Chưa nghe thấy giọng nói',
             'Chưa nghe thấy giọng nói rõ ràng — nói to hơn hoặc lại gần micro (đoạn này không gửi đi)');
  }

  function hint(text) {
    dbg('gợi ý:', text);
    if (S.hooks.onHint) { try { S.hooks.onHint(text); } catch (e) {} }
  }

  /**
   * Bản ghi → cắt khoảng gần im lặng đầu/cuối (theo năng lượng khung 20 ms, đệm 150 ms) → WAV 16 kHz mono.
   * {empty:true}: không có đoạn nào ra tiếng nói. Không giải mã được (trình duyệt / định dạng) → gửi nguyên.
   */
  function prepareAudio(blob) {
    var Ctx = window.AudioContext || window.webkitAudioContext;
    var ctx = S.ctx || S.decodeCtx || (Ctx ? (S.decodeCtx = new Ctx()) : null);   // giải mã được cả khi đang treo
    if (!blob || !ctx || !ctx.decodeAudioData || !blob.arrayBuffer) return Promise.resolve({ blob: blob });
    return blob.arrayBuffer().then(function (buf) {
      return new Promise(function (res, rej) {
        var p = ctx.decodeAudioData(buf, res, rej);
        if (p && p.then) p.then(res, rej);
      });
    }).then(function (ab) {
      var ch = ab.getChannelData(0), sr = ab.sampleRate, win = Math.max(1, Math.round(sr * 0.02));
      var frames = Math.floor(ch.length / win), rmsArr = new Float32Array(frames), peak = 0, i, j;
      for (i = 0; i < frames; i++) {
        var sum = 0;
        for (j = i * win; j < (i + 1) * win; j++) sum += ch[j] * ch[j];
        rmsArr[i] = Math.sqrt(sum / win);
        if (rmsArr[i] > peak) peak = rmsArr[i];
      }
      var thr = Math.max(0.004, peak * 0.12), first = -1, last = -1;
      for (i = 0; i < frames; i++) if (rmsArr[i] > thr) { if (first < 0) first = i; last = i; }
      if (first < 0 || peak < 0.003) return { empty: true };
      var pad = Math.round(CFG.trimPadMs / 20);
      var a = Math.max(0, first - pad) * win, b = Math.min(ch.length, (last + 1 + pad) * win);
      if ((b - a) / sr < 0.25) return { empty: true };
      var out = resample(ch.subarray(a, b), sr, CFG.wavRate);
      return { blob: encodeWav(out, CFG.wavRate), sec: out.length / CFG.wavRate };
    }).catch(function () { return { blob: blob }; });
  }

  function resample(data, from, to) {
    if (from === to) return data;
    var n = Math.floor(data.length * to / from), out = new Float32Array(n), r = from / to;
    for (var i = 0; i < n; i++) {
      var x = i * r, k = Math.floor(x), f = x - k;
      out[i] = data[k] * (1 - f) + (data[Math.min(k + 1, data.length - 1)] || 0) * f;
    }
    return out;
  }

  function encodeWav(samples, rate) {
    var buf = new ArrayBuffer(44 + samples.length * 2), v = new DataView(buf), i;
    var w = function (o, str) { for (var q = 0; q < str.length; q++) v.setUint8(o + q, str.charCodeAt(q)); };
    w(0, 'RIFF'); v.setUint32(4, 36 + samples.length * 2, true); w(8, 'WAVE'); w(12, 'fmt ');
    v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
    v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
    w(36, 'data'); v.setUint32(40, samples.length * 2, true);
    for (i = 0; i < samples.length; i++) {
      var x = Math.max(-1, Math.min(1, samples[i]));
      v.setInt16(44 + i * 2, x < 0 ? x * 0x8000 : x * 0x7fff, true);
    }
    return new Blob([buf], { type: 'audio/wav' });
  }

  /** Danh sách micro (tên chỉ có sau khi đã cấp quyền). */
  function listMics() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) return Promise.resolve({ mics: [], current: '' });
    return navigator.mediaDevices.enumerateDevices().then(function (ds) {
      var mics = ds.filter(function (d) { return d.kind === 'audioinput'; }).map(function (d, i) {
        return { id: d.deviceId, label: d.label || ('Micro ' + (i + 1)) };
      });
      return { mics: mics, current: lsGet('pg_mic_device') || S.micId || '' };
    }).catch(function () { return { mics: [], current: '' }; });
  }

  /** Đổi micro: lưu lại và khởi động lại luồng ngay (không cần tải lại trang). '' = mặc định. */
  function setMic(id) {
    lsSet('pg_mic_device', id || '');
    return retry();
  }


  // ═══════════════════════════════════════════════════════════════════════════
  //  MICRO "CHẾT", THỬ LẠI, CHẠM-GIỮ-ĐỂ-NÓI, NÓI THỬ, BẢNG DEBUG
  // ═══════════════════════════════════════════════════════════════════════════
  /** Không treo "Đang nghe" vô hạn: báo rõ + dải nhắc có nút "Thử lại". */
  function markMicDead(why, trackEnded) {
    S.micDead = true;
    S.trackEnded = !!trackEnded;
    S.lastError = why;
    dbg('micro không hoạt động:', why);
    banner('dead');
    setState('error', 'Không nghe thấy micro — chạm để thử lại', why);
  }

  /** Thử lại từ đầu: tắt hẳn micro rồi xin lại (nút "Thử lại", chạm pill khi đang lỗi). */
  function retry() {
    if (S.enabled) disable();
    S.micDead = false;
    S.trackEnded = false;
    if (S.banner === 'dead' || S.banner === 'tap') banner('');
    return enable();
  }

  /**
   * CHẠM-GIỮ-ĐỂ-NÓI (phương án chắc chắn trên điện thoại, độc lập với mic khung chat):
   * giữ → ghi âm bằng luồng micro của trợ lý; thả → gửi /api/voice/turn với X-Conversation: 1 +
   * X-Skip-Wake: 1 (không cần gọi tên), mở phiên để hỏi tiếp.
   */
  function pttStart() {
    if (S.ptt) return;
    var go = function () {
      if (!S.enabled || !S.stream || S.ptt) return;
      cancelSpeech();
      abortPending();
      S.busy = S.quiet = false;
      pause('ptt');
      if (S.ctx && S.ctx.state !== 'running') { try { S.ctx.resume(); } catch (e) {} }
      var rec;
      rec = newRecorder();
      var chunks = [];
      rec.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
      S.ptt = { rec: rec, chunks: chunks, start: now() };
      try { rec.start(250); } catch (e) { S.ptt = null; resume('ptt'); S.lastError = 'Không ghi âm được: ' + e; return; }
      setState('recording', 'Đang ghi — thả để gửi', 'Chạm giữ để nói, thả tay để gửi câu hỏi');
    };
    if (S.enabled) go(); else enable().then(function (ok) { if (ok) go(); });
  }

  function pttStop() {
    var p = S.ptt;
    if (!p) return;
    S.ptt = null;
    var held = now() - p.start;
    p.rec.onstop = function () {                 // chờ onstop → đủ mọi chunk (kể cả phần cuối)
      if (held < CFG.pttMinMs) {
        resume('ptt');
        setState('listening', 'Giữ lâu hơn một chút', 'Chạm GIỮ nút trong lúc nói, nói xong mới thả tay');
        return;
      }
      var blob = new Blob(p.chunks, { type: p.rec.mimeType || S.mime || 'audio/webm' });
      var ctl = beginRequest();
      resume('ptt');
      openConversation(0);
      setState('thinking');
      sendAudio(blob, 0, true, true, ctl);
    };
    try { p.rec.stop(); } catch (e) { resume('ptt'); }
  }

  /** Nói thử: đo âm lượng `ms` (mặc định 3 s); onLevel(mức, lớn_nhất) mỗi 100 ms. */
  function micTest(onLevel, ms) {
    ms = ms || 3000;
    var run = function () {
      return new Promise(function (resolve) {
        if (S.ctx && S.ctx.state !== 'running') { try { S.ctx.resume(); } catch (e) {} }
        var t0 = now(), max = 0, sum = 0, n = 0;
        var iv = setInterval(function () {
          var lv = (S.analyser && S.ctx && S.ctx.state === 'running') ? rms() : 0;
          max = Math.max(max, lv); sum += lv; n++;
          if (onLevel) { try { onLevel(lv, max); } catch (e) {} }
          if (now() - t0 >= ms) {
            clearInterval(iv);
            resolve({ max: max, avg: n ? sum / n : 0, threshold: thrStart(),
                      ctx: S.ctx ? S.ctx.state : null, engine: debugInfo().engine });
          }
        }, 100);
      });
    };
    return S.enabled ? run() : enable().then(function (ok) {
      return ok ? run() : { max: 0, avg: 0, threshold: CFG.vadStartMin, error: S.lastError };
    });
  }

  /** ?debug=1: bảng nhỏ trên trang (chụp màn hình gửi khi báo lỗi). */
  function debugPanel() {
    if (!document.body || document.getElementById('pgWakeDebug')) return;
    var d = document.createElement('pre');
    d.id = 'pgWakeDebug';
    d.style.cssText = 'position:fixed;left:6px;top:100px;z-index:100000;max-width:min(92vw,360px);margin:0;' +
      'padding:6px 8px;font:10px/1.35 monospace;color:#bff;background:rgba(0,0,0,.78);border-radius:6px;' +
      'pointer-events:none;white-space:pre-wrap';
    document.body.appendChild(d);
    setInterval(function () {
      var info = debugInfo(), lines = [];
      for (var k in info) lines.push(k + ': ' + (info[k] === null ? '—' : info[k]));
      d.textContent = '[Trợ lý · debug]\n' + lines.join('\n');
    }, 500);
  }

  window.PGWake = {
    init: init, enable: enable, activate: activate, toggle: activate, disable: disable,   // toggle: tên cũ, giờ chỉ bật
    retry: retry, pttStart: pttStart, pttStop: pttStop, micTest: micTest, listMics: listMics, setMic: setMic,
    /** Mức âm lượng hiện tại 0–1 (thanh âm lượng ở Voice HUD). */
    get level() { return Math.min(1, S.levelNow / 0.15); },
    pause: pause, resume: resume,
    /** speak(text | [{text, lang}], {priority:'alert', ignoreMute, onDone}) — hàng đợi giọng đọc dùng chung */
    speak: function (text, opts) {
      opts = opts || {};
      if (opts.priority === 'alert') speakAlert(text, opts);
      else say(text, opts.onDone || null, null, opts);
    },
    stop: stopSpeaking,
    endConversation: function () { endConversation(false); setRestingState(); },
    debugInfo: debugInfo,
    get state() { return S.state; },
    get mode() { return S.mode; },
    get enabled() { return S.enabled; },
    get conversation() {
      return { open: S.conv.open, turns: S.conv.turns,
               remaining_ms: S.conv.open ? Math.max(0, Math.round(S.conv.until - now())) : 0 };
    },
    /** Đang hội thoại / chờ AI / đang đọc. */
    get talking() { return S.enabled && (S.conv.open || S.busy || S.ttsActive); },
    get metrics() { return metricsSummary(); },
    _detectWake: detectWake,
    _prepareAudio: prepareAudio,
    _isStop: isStop,
    _isExit: isExit,
    _cfg: CFG
  };
})();
