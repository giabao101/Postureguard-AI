/**
 * pgmode.js — hai chế độ hoạt động + kết quả phiên học (tab Hẹn giờ)
 *   Chế độ 1 "hardware": chỉ ESP32 + cảm biến, không có camera.
 *   Chế độ 2 "software": camera + AI.
 * Dashboard gọi pgOnStats(d) mỗi bản tin trạng thái; phần còn lại tự lo.
 * Dùng các hàm chung của dashboard: sv(), setPill(), setScore(), addHist().
 */
(function(){
'use strict';
function $(id){ return document.getElementById(id); }
function esc(x){ return String(x == null ? '' : x).replace(/[&<>"']/g, function(c){
  return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]; }); }
function ls(k, v){ try{ if(v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); }catch(e){} return null; }
function post(url, body){
  return fetch(url, {method:'POST', credentials:'same-origin', headers:{'Content-Type':'application/json'},
                     body: JSON.stringify(body)}).then(function(r){ return r.json(); });
}

/* ═══ CHẾ ĐỘ ═══════════════════════════════════════════════════════════════ */
var mode = null, holdUntil = 0, lastRestore = 0;

function applyMode(m){
  if(m === mode) return;
  mode = m;
  document.body.setAttribute('data-mode', m);
  ['hardware', 'software'].forEach(function(k){
    var b = $(k === 'hardware' ? 'modeBtnHw' : 'modeBtnSw');
    if(b){ b.setAttribute('aria-checked', k === m ? 'true' : 'false'); b.tabIndex = k === m ? 0 : -1; }
  });
  var hw = m === 'hardware';
  setPill('mpill', hw ? 'p-g' : 'p-a', hw ? '📟 Phần cứng' : '🎥 Phần mềm');
  var ic = document.querySelector('#tab-live .tab-ic'); if(ic) ic.textContent = hw ? '📟' : '🎥';
  var tl = $('tab-live'); if(tl) tl.title = hw ? 'Số liệu cảm biến ESP32 trực tiếp' : 'Camera trực tiếp + mô hình 3D để đối chiếu';
}
function closeAsk(){ var a = $('modeAsk'); if(a) a.hidden = true; }
function showAsk(){
  var a = $('modeAsk'); if(!a || !a.hidden) return;
  a.hidden = false;
  var b = a.querySelector('button'); if(b) b.focus();
}
window.pgSetMode = function(m){
  applyMode(m); closeAsk(); ls('pg_mode', m);
  holdUntil = Date.now() + 3000;                       // bản tin cũ đang trên đường về → đừng lật lại
  if(m === 'hardware' && window.PGCam) PGCam.stop();
  post('/api/mode', {mode: m}).catch(function(){ holdUntil = 0; });
};
function syncMode(d){
  if(!('system_mode' in d)) return applyMode('software');            // server cũ
  if(d.system_mode){
    if(Date.now() > holdUntil || d.system_mode === mode){ applyMode(d.system_mode); ls('pg_mode', d.system_mode); }
    closeAsk();
    return;
  }
  var saved = ls('pg_mode');                                          // server vừa khởi động lại, quên chế độ
  if(saved === 'hardware' || saved === 'software'){
    applyMode(saved);
    if(Date.now() - lastRestore > 4000){ lastRestore = Date.now(); post('/api/mode', {mode: saved}).catch(function(){}); }
  }else if(Date.now() > holdUntil){
    applyMode('software'); showAsk();
  }
}

/* ═══ MÀN HÌNH CHẾ ĐỘ 1 (ESP32 + CẢM BIẾN) ═════════════════════════════════ */
var STATUS = {KHONG_NGUOI:'Không có người', NO_PERSON:'Không có người', VAT_CAN:'Vật che cảm biến', NGHIENG_TRAI:'Nghiêng trái',
  NGHIENG_PHAI:'Nghiêng phải', CUI_GAP:'Cúi quá gần', NGOI_XA:'Ngồi quá xa', CHUAN:'Chuẩn', GOOD_POSTURE:'Chuẩn',
  BINH_THUONG:'Tạm được', KHOI_DONG:'Đang khởi động'};
var lastAlertSeq;

function renderSensor(d){
  var s = d.sensor || {}, on = !!s.connected && !s.stale;
  sv('ard-p', on ? (s.port || 'ESP32').replace('ESP32-', 'ESP32 · ') : 'Chưa kết nối');
  setPill('apill', on ? 'p-a' : 'pill', on ? 'ESP32 OK' : 'ESP32 chưa nối');
  sv('sn-d', on && s.distance_cm > 0 ? s.distance_cm : '--');
  sv('sn-s', on ? s.score : '--');
  sv('sn-st', on ? (STATUS[s.status] || s.status) : '--');
  sv('sn-ir', on ? (s.ir_left ? 'có vật' : 'trống') + ' | ' + (s.ir_right ? 'có vật' : 'trống') : '-- | --');
  if(d.alert && d.alert.seq !== lastAlertSeq){
    if(mode === 'hardware' && lastAlertSeq !== undefined && d.alert.kind === 'warning') addHist(d.alert.text);
    lastAlertSeq = d.alert.seq;
  }else if(!d.alert && lastAlertSeq === undefined) lastAlertSeq = 0;
  if(mode !== 'hardware') return;

  var h = d.hardware || {}, none = s.status === 'KHONG_NGUOI' || s.status === 'NO_PERSON', held = h.bad_hold_sec || 0;
  var stage = !on ? 'off' : none ? 'none' : h.stage || 'ok';
  setPill('spill', stage === 'alert' ? 'p-r' : on && !none ? 'p-g' : 'pill',
    {off:'Chờ ESP32', none:'Không có người', ok:'Tốt', attention:'Cần chú ý', alert:'SAI TƯ THẾ'}[stage]);
  sv('ft-st', on ? 'ESP32 đang canh tư thế' : 'Chờ ESP32...');
  if(on) setScore(s.score);
  sv('h-al', h.alerts || 0);
  var guide = $('hwGuide'); if(guide) guide.hidden = on;
  sv('hwId', (d.device && d.device.id) || '--');

  // hình minh hoạ: 5,4 px mỗi cm, gốc x = 60
  // nghiêng ra khỏi tia siêu âm (IR vẫn thấy, đo ≥ 80 cm) → vẽ người ở chỗ ngồi bình thường
  var far = on && !none && !(s.distance_cm > 0 && s.distance_cm < 80);
  var fig = $('hwFig'), cm = far ? 22 : on && s.distance_cm > 0 ? Math.max(4, Math.min(84, s.distance_cm)) : 84, x = 60 + cm * 5.4;
  if(fig){
    var tilt = on && s.ir_left && !s.ir_right ? -12 : on && s.ir_right && !s.ir_left ? 12 : 0;
    fig.style.transform = 'translate(' + x + 'px,0) rotate(' + tilt + 'deg)';
    fig.setAttribute('class', 'hw-fig ' + (!on || none ? 'ghost' : stage === 'alert' ? 'bad' : held > 0 ? 'warn' : 'ok'));
  }
  var beam = $('hwBeam'); if(beam){ beam.setAttribute('x2', x - 22); beam.style.opacity = on && !none ? 1 : 0; }
  var lb = $('hwCm');
  if(lb){ lb.textContent = !on ? 'Chưa có tín hiệu' : none ? 'Không có người'
                       : s.distance_cm >= 80 ? 'Ngoài tầm siêu âm' : s.distance_cm + ' cm';
          lb.setAttribute('x', on && !none ? (46 + x) / 2 : 280); }
  [['hwIrL', s.ir_left], ['hwIrR', s.ir_right]].forEach(function(a){ var e = $(a[0]); if(e){ e.classList.toggle('hit', on && !!a[1]); e.classList.toggle('off', !on); } });

  var ab = $('hwAb'), T = {
    off: ['ab ab-warn', '📡', 'Chưa có tín hiệu từ ESP32', 'ESP32 vẫn tự canh và tự bíp dù không có mạng'],
    none: ['ab ab-ok', '🪑', 'Không có người ngồi', 'Cảm biến đang chờ'],
    ok: ['ab ab-ok', '✅', held > 0 ? 'Đang theo dõi' : 'Tư thế tốt', held > 0 ? (h.text || '') : 'Cảm biến không phát hiện lỗi'],
    attention: ['ab ab-warn', '👀', 'Cần chú ý', (h.text || '') + ' (' + Math.floor(held) + ' giây)'],
    alert: ['ab ab-bad', '⚠️', 'Sai tư thế!', (h.text || '') + ' (' + Math.floor(held) + ' giây)']}[stage];
  if(ab){ if(ab.className !== T[0]) ab.className = T[0]; sv('hwAbIc', T[1]); sv('hwAbT', T[2]); sv('hwAbS', T[3]); }
  var at = h.attention_sec || 5, al = h.alert_hold_sec || 15, bar = $('hwHold'), tick = $('hwTick');
  if(bar){ bar.style.width = Math.min(100, held / al * 100) + '%'; bar.className = stage; }
  if(tick) tick.style.left = Math.min(100, at / al * 100) + '%';
  sv('hwHoldL', Math.floor(held) + ' giây'); sv('hwAt', at + ' s: chú ý'); sv('hwAl', al + ' s: cảnh báo');
}

/* ═══ PHIÊN HỌC (tab Hẹn giờ) ══════════════════════════════════════════════ */
var DARK = {ink:'#e4f2ff', muted:'#7fa6c0', grid:'rgba(255,255,255,.09)', a:'#338ced', b:'#e76624', bg:'#071122'},
    LIGHT = {ink:'#191919', muted:'#555', grid:'#e3e6ea', a:'#257de0', b:'#f47230', bg:'#ffffff'};
var store = {sessions: [], reports: [], compare: null}, lastId, live = null, drawnAt = 0, marked = {};

function dur(sec){
  sec = Math.max(0, Math.round(sec || 0));
  if(sec < 60) return sec + ' giây';
  var m = Math.round(sec / 60);
  return m < 60 ? m + ' phút' : Math.floor(m / 60) + ' giờ' + (m % 60 ? ' ' + m % 60 + ' phút' : '');
}
function mins(sec){ var m = sec / 60; return m < 10 ? Math.round(m * 10) / 10 : Math.round(m); }
function hm(ts){ return new Date(ts * 1000).toLocaleTimeString('vi-VN', {hour:'2-digit', minute:'2-digit'}); }
function txt(x, y, s, o){ o = o || {};
  return '<text x="' + x + '" y="' + y + '" font-family="Arial,sans-serif" font-size="' + (o.size || 12) + '" fill="' + o.fill
    + '" text-anchor="' + (o.at || 'middle') + '"' + (o.bold ? ' font-weight="700"' : '') + '>' + esc(s) + '</text>'; }

/* Điểm tư thế theo từng phút của một phiên — trả về nội dung SVG khung 480×220 */
function lineSvg(s, th){
  var pts = (s && s.timeline) || [], L = 34, R = 18, T = 20, B = 34, W = 480, H = 220, pw = W - L - R, ph = H - T - B, o = '';
  for(var k = 0; k <= 5; k++){
    var y = T + ph - ph * k / 5;
    o += '<line x1="' + L + '" x2="' + (W - R) + '" y1="' + y + '" y2="' + y + '" stroke="' + th.grid + '"/>'
      + txt(L - 6, y + 4, k * 20, {fill: th.muted, at: 'end', size: 11});
  }
  if(!pts.length) return o + txt(W / 2, H / 2 - 4, 'Chưa có số liệu trong phiên', {fill: th.muted, size: 13});
  var last = Math.max(1, pts[pts.length - 1][0]);
  var P = pts.map(function(p){ return {m: p[0], v: p[1], x: pts.length === 1 ? L + pw / 2 : L + 10 + (pw - 20) * p[0] / last,
                                       y: T + ph - ph * Math.max(0, Math.min(100, p[1])) / 100}; });
  var seg = '';
  P.forEach(function(p, i){ seg += (i && p.m - P[i - 1].m <= 1 ? 'L' : 'M') + p.x.toFixed(1) + ',' + p.y.toFixed(1); });   // vắng mặt → đứt đoạn
  o += '<path d="' + seg + '" fill="none" stroke="' + th.a + '" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>';
  var lo = P.reduce(function(a, b){ return b.v < a.v ? b : a; }), hi = P.reduce(function(a, b){ return b.v > a.v ? b : a; });
  var all = P.length <= 10;
  P.forEach(function(p, i){
    var key = p === lo || p === hi || i === 0 || i === P.length - 1;
    if(all || key){
      o += '<circle cx="' + p.x.toFixed(1) + '" cy="' + p.y.toFixed(1) + '" r="4" fill="' + th.a + '" stroke="' + th.bg + '" stroke-width="2"/>'
        + txt(p.x.toFixed(1), (p.y < T + 14 ? p.y + 18 : p.y - 9).toFixed(1), p.v, {fill: th.ink, bold: 1});
    }
    if(all || i === 0 || i === P.length - 1) o += txt(p.x.toFixed(1), H - 14, 'phút ' + (p.m + 1), {fill: th.muted, size: all && P.length > 7 ? 9 : 11});
  });
  return o;
}
/* Các phiên gần đây: cột chồng phút (tư thế tốt + cần chú ý), số lần cảnh báo ghi dưới chân cột */
function barSvg(list, th){
  var L = 34, R = 10, T = 22, B = 46, W = 480, H = 220, pw = W - L - R, ph = H - T - B, o = '';
  var rows = list.slice(0, 8).reverse();
  var top = Math.max.apply(null, rows.map(function(s){ return s.elapsed_sec / 60; }).concat([4]));
  var step = 1; [1, 2, 5, 10, 20, 50, 100, 200, 500].some(function(v){ step = v; return v * 4 >= top; });
  var max = step * 4;
  for(var k = 0; k <= 4; k++){
    var y = T + ph - ph * k / 4;
    o += '<line x1="' + L + '" x2="' + (W - R) + '" y1="' + y + '" y2="' + y + '" stroke="' + th.grid + '"/>'
      + txt(L - 6, y + 4, step * k, {fill: th.muted, at: 'end', size: 11});
  }
  if(!rows.length) return o + txt(W / 2, H / 2 - 4, 'Chưa có phiên nào', {fill: th.muted, size: 13});
  var sw = pw / Math.max(rows.length, 3), bw = Math.min(46, sw * .55);
  rows.forEach(function(s, i){
    var x = L + sw * i + (sw - bw) / 2, cx = x + bw / 2, hb = ph * Math.min(s.attention_sec, s.elapsed_sec) / 60 / max,
        ht = ph * s.elapsed_sec / 60 / max, base = T + ph;
    o += '<rect x="' + x.toFixed(1) + '" y="' + (base - ht + hb).toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + Math.max(0, ht - hb).toFixed(1) + '" fill="' + th.a + '"/>';
    if(hb > 0) o += '<rect x="' + x.toFixed(1) + '" y="' + (base - ht).toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + Math.max(1, hb - 2).toFixed(1) + '" fill="' + th.b + '"/>';
    o += txt(cx.toFixed(1), (base - ht - 6).toFixed(1), mins(s.elapsed_sec) + "'" + (s.attention_sec ? ' (' + mins(s.attention_sec) + "')" : ''), {fill: th.ink, bold: 1})
      + txt(cx.toFixed(1), H - 28, 'P' + (i + 1), {fill: th.ink, size: 12}) + txt(cx.toFixed(1), H - 12, s.alerts + ' cảnh báo', {fill: th.muted, size: rows.length > 6 ? 9 : 10});
  });
  return o;
}
function shown(){ return live || store.sessions[0] || null; }
function trendText(){
  var c = store.compare; if(live || !c) return '';
  var diff = 'tư thế cần chú ý chiếm ' + c.now_pct + '% thời gian ngồi, phiên trước ' + c.prev_pct + '%';
  return {better:'📈 Có cải thiện so với phiên trước: ', worse:'📉 Chưa tốt bằng phiên trước: ', same:'➡️ Tương đương phiên trước: '}[c.trend] + diff + '.';
}
function renderSession(force){
  var s = shown();
  sv('ss-when', live ? '● Đang ghi' : s ? hm(s.started) + ' – ' + hm(s.ended) : 'Chưa có phiên nào');
  sv('ss-time', s ? dur(s.elapsed_sec) : '--');
  sv('ss-alerts', s ? s.alerts : '--');
  sv('ss-top', s ? (s.top_error || 'Không có') : '--');
  sv('ss-att', s ? dur(s.attention_sec) : '--');
  sv('ss-trend', trendText() || (s ? '' : 'Đặt giờ rồi bấm Bắt đầu. Hết giờ, kết quả phiên học hiện ở đây.'));
  if(!force && Date.now() - drawnAt < 5000) return;
  drawnAt = Date.now();
  var a = $('ss-c1'), b = $('ss-c2');
  if(a) a.innerHTML = lineSvg(s, DARK);
  if(b) b.innerHTML = barSvg(store.sessions, DARK);
  var png = $('ss-png'); if(png) png.disabled = !s;
  renderAlerts(s);
}
function loadSessions(){
  return fetch('/api/sessions', {credentials:'same-origin'}).then(function(r){ return r.ok ? r.json() : null; }).then(function(d){
    if(!d || !d.success) return;
    store = {sessions: d.sessions || [], reports: d.false_reports || [], compare: d.compare};
    renderSession(true);
  }).catch(function(){});
}
function onSession(d){
  var has = d.session !== undefined;
  ['ssCard', 'frCard'].forEach(function(id){ var e = $(id); if(e) e.hidden = !has; });
  var st = $('timer-state'), br = d.break_check;
  if(st){
    var t = br ? (br.reminders ? '☕ Bạn vẫn còn ngồi — nghỉ giải lao nhé (đã nhắc ' + br.reminders + ' lần)' : '⏰ Hết giờ — đang kiểm tra bạn còn ngồi không…') : '';
    st.hidden = !t; sv('timer-state', t);
  }
  if(!has) return;
  var was = live; live = d.session.active ? d.session : null;
  if(lastId === undefined || d.session.last_id !== lastId || (was && !live)){ lastId = d.session.last_id; loadSessions(); }
  if(live) renderSession(!was);
}

/* ── Ảnh đồ thị nền trắng để chèn vào bài báo cáo ─────────────────────────── */
function reportSvg(s, list){
  var th = LIGHT, W = 1020, H = 580, o = '<svg xmlns="http://www.w3.org/2000/svg" width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '">'
    + '<rect width="100%" height="100%" fill="#fff"/>' + txt(30, 44, 'Kết quả phiên học', {fill: th.ink, at: 'start', size: 26, bold: 1})
    + txt(30, 68, new Date(s.started * 1000).toLocaleDateString('vi-VN') + ' · ' + hm(s.started) + ' – ' + hm(s.ended)
          + (s.avg_score == null ? '' : ' · điểm tư thế trung bình ' + s.avg_score + '/100'), {fill: th.muted, at: 'start', size: 14});
  [['Thời gian học', dur(s.elapsed_sec)], ['Số lần cảnh báo', s.alerts], ['Tư thế cần cải thiện nhiều nhất', s.top_error || 'Không có'],
   ['Thời gian tư thế cần chú ý', dur(s.attention_sec)]].forEach(function(t, i){
    var x = 30 + i * 242;
    o += '<rect x="' + x + '" y="88" width="230" height="84" rx="10" fill="#f4f7fb" stroke="#d9e2ec"/>'
      + txt(x + 14, 114, t[0], {fill: th.muted, at: 'start', size: 13}) + txt(x + 14, 150, t[1], {fill: th.ink, at: 'start', size: 22, bold: 1});
  });
  o += txt(30, 214, 'Điểm tư thế theo phút (0–100)', {fill: th.ink, at: 'start', size: 15, bold: 1})
    + '<g transform="translate(20,226)">' + lineSvg(s, th) + '</g>'
    + txt(530, 214, 'Các phiên gần đây (phút)', {fill: th.ink, at: 'start', size: 15, bold: 1})
    + '<g transform="translate(520,226)">' + barSvg(list, th) + '</g>'
    + '<rect x="554" y="470" width="12" height="12" fill="' + th.a + '"/>' + txt(572, 481, 'Tư thế tốt', {fill: th.ink, at: 'start', size: 13})
    + '<rect x="654" y="470" width="12" height="12" fill="' + th.b + '"/>' + txt(672, 481, 'Tư thế cần chú ý (số trong ngoặc)', {fill: th.ink, at: 'start', size: 13});
  if(s.errors && s.errors.length)
    o += txt(30, 481, 'Lỗi nhiều nhất: ' + s.errors.slice(0, 3).map(function(e){ return e.name + ' ' + dur(e.sec); }).join(' · '), {fill: th.ink, at: 'start', size: 13});
  var c = store.compare;
  if(c && !live) o += txt(30, 530, trendText().replace(/^\S+\s/, ''), {fill: th.ink, at: 'start', size: 14});
  return o + '</svg>';
}
window.pgSessionPng = function(){
  var s = shown(); if(!s) return;
  var img = new Image(), url = URL.createObjectURL(new Blob([reportSvg(s, store.sessions)], {type: 'image/svg+xml;charset=utf-8'}));
  img.onload = function(){
    var c = document.createElement('canvas'); c.width = 2040; c.height = 1160;
    c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
    URL.revokeObjectURL(url);
    c.toBlob(function(b){
      var a = document.createElement('a'); a.href = URL.createObjectURL(b); a.download = 'ket-qua-phien-hoc.png';
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function(){ URL.revokeObjectURL(a.href); }, 2000);
    }, 'image/png');
  };
  img.src = url;
};

/* ── Ghi lại cảnh báo sai ─────────────────────────────────────────────────── */
function renderAlerts(s){
  var box = $('fr-alerts'), list = $('fr-list');
  if(box){
    var al = (s && s.alert_list || []).slice(-8).reverse();
    var html = al.length ? al.map(function(a){
      var k = a.ts + '|' + a.text, done = marked[k] || store.reports.some(function(r){ return Math.round(r.ts) === a.ts && r.text === a.text; });
      return '<div class="fr-row"><span class="fr-t">' + hm(a.ts) + '</span><span class="fr-x">' + esc(a.text) + '</span>' + (done
        ? '<span class="fr-ok">✓ Đã ghi</span>'
        : '<button type="button" class="wr-btn" data-k="wrong" data-ts="' + a.ts + '" data-x="' + esc(a.text) + '">Nhận diện sai</button>'
          + '<button type="button" class="wr-btn" data-k="unfair" data-ts="' + a.ts + '" data-x="' + esc(a.text) + '">Không hợp lý</button>') + '</div>';
    }).join('') : '<div class="wr-empty">Phiên này chưa có cảnh báo nào.</div>';
    if(box._h !== html){ box._h = html; box.innerHTML = html; }
  }
  if(list){
    var h2 = store.reports.length ? '<div class="fr-h">Đã ghi ' + store.reports.length + (store.reports.length === 20 ? '+' : '') + ' tình huống</div>' + store.reports.slice(0, 6).map(function(r){
      return '<div class="fr-row"><span class="fr-t">' + hm(r.ts) + '</span><span class="fr-x"><b>' + esc(r.kind_name) + ':</b> ' + esc(r.text) + '</span></div>'; }).join('') : '';
    if(list._h !== h2){ list._h = h2; list.innerHTML = h2; }
  }
}
function report(kind, text, ts){
  return post('/api/false-report', {kind: kind, text: text, ts: ts}).then(function(d){
    if(!d.success) return false;
    if(ts) marked[ts + '|' + text] = 1;
    return loadSessions().then(function(){ return true; });
  }).catch(function(){ return false; });
}
window.pgReportFalse = function(){
  var i = $('fr-text'), v = (i && i.value || '').trim(); if(!v){ if(i) i.focus(); return; }
  report('other', v).then(function(ok){ if(ok) i.value = ''; });
};
document.addEventListener('click', function(e){
  var b = e.target.closest && e.target.closest('#fr-alerts button'); if(!b) return;
  b.disabled = true;
  report(b.getAttribute('data-k'), b.getAttribute('data-x'), +b.getAttribute('data-ts')).then(function(ok){ if(!ok) b.disabled = false; });
});
document.addEventListener('keydown', function(e){
  if(e.target.id === 'fr-text' && e.key === 'Enter') return window.pgReportFalse();
  var bar = e.target.closest && e.target.closest('#modeBar');
  if(bar && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')){
    e.preventDefault();
    var m = mode === 'hardware' ? 'software' : 'hardware';
    window.pgSetMode(m); $(m === 'hardware' ? 'modeBtnHw' : 'modeBtnSw').focus();
  }
});

window.pgOnStats = function(d){ syncMode(d); renderSensor(d); onSession(d); };
var first = ls('pg_mode');
if(first === 'hardware' || first === 'software'){
  if(document.body) document.body.setAttribute('data-mode', first);
}
})();
