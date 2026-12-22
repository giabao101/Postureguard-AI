"""
dashboard_html.py — Giao diện web PostureGuard (tách khỏi app_hybrid.py)
Dùng chung cho app_hybrid.py (chạy local) và cloud_server.py (Render).
"""

DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0,viewport-fit=cover">
<meta name="theme-color" content="#040c18">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="PostureGuard">
<link rel="manifest" href="/manifest.webmanifest">
<script>
/* ── ỨNG DỤNG ANDROID (APK WebView): app cấp hai cầu nối PGApp + PGTts trước khi trang chạy.
   WebView không có speechSynthesis → dựng lại bằng giọng đọc Android; WebView không tải được blob: → chuyển file sang app lưu. */
(function(){
  if(!window.PGApp) return;
  window.__pgAndroidApp = true;
  document.documentElement.classList.add('in-android');
  document.addEventListener('DOMContentLoaded', function(){ document.body.classList.add('is-app'); });
  var blobs = {}, make = URL.createObjectURL, drop = URL.revokeObjectURL;
  URL.createObjectURL = function(b){ var u = make.call(URL, b); if(b instanceof Blob) blobs[u] = b; return u; };
  URL.revokeObjectURL = function(u){ setTimeout(function(){ delete blobs[u]; }, 5000); return drop.call(URL, u); };
  var click = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function(){
    var b = this.download && blobs[this.href];
    if(!b) return click.call(this);
    var name = this.download, r = new FileReader();
    r.onload = function(){ PGApp.saveFile(name, b.type || '', String(r.result).split(',')[1] || ''); };
    r.readAsDataURL(b);
  };
  if(window.speechSynthesis || !window.PGTts) return;
  var seq = 0, live = {}, voices = [];
  function load(){
    try{ voices = JSON.parse(PGTts.voices()).map(function(v, i){
      return {name: v.name, lang: v.lang, voiceURI: v.name, localService: v.local !== false, default: i === 0};
    }); }catch(e){ voices = []; }
  }
  function U(text){ this.text = text || ''; this.lang = ''; this.voice = null; this.rate = 1; this.pitch = 1; this.volume = 1;
    this.onstart = this.onend = this.onerror = this.onpause = this.onresume = this.onboundary = this.onmark = null; }
  U.prototype.addEventListener = function(n, f){ this['on' + n] = f; };
  U.prototype.removeEventListener = function(n){ this['on' + n] = null; };
  function fire(id, ev){
    var u = live[id]; if(!u) return;
    var e = {type: ev, utterance: u, charIndex: 0, elapsedTime: 0,
             error: ev === 'canceled' ? 'canceled' : (ev === 'error' ? 'synthesis-failed' : undefined)};
    if(ev === 'start'){ try{ u.onstart && u.onstart(e); }catch(x){} return; }
    delete live[id];
    ss.speaking = Object.keys(live).length > 0;
    try{ (ev === 'end' ? u.onend : u.onerror) && (ev === 'end' ? u.onend(e) : u.onerror(e)); }catch(x){}
  }
  var ss = {
    speaking: false, pending: false, paused: false, onvoiceschanged: null,
    getVoices: function(){ if(!voices.length) load(); return voices.slice(); },
    speak: function(u){
      var id = 'u' + (++seq); live[id] = u; ss.speaking = true;
      PGTts.speak(id, String(u.text || ''), u.lang || '', u.voice ? u.voice.name : '',
                  +u.rate || 1, +u.pitch || 1, u.volume == null ? 1 : +u.volume);
    },
    cancel: function(){ PGTts.cancel(); Object.keys(live).forEach(function(id){ fire(id, 'canceled'); }); },
    pause: function(){}, resume: function(){},
    addEventListener: function(n, f){ if(n === 'voiceschanged') ss.onvoiceschanged = f; },
    removeEventListener: function(){}
  };
  window.__pgTtsEv = fire;
  window.__pgTtsVoices = function(){ load(); try{ ss.onvoiceschanged && ss.onvoiceschanged({type: 'voiceschanged'}); }catch(x){} };
  window.speechSynthesis = ss;
  window.SpeechSynthesisUtterance = U;
})();
</script>
<link rel="icon" href="/static/icons/icon-192.png" type="image/png">
<link rel="apple-touch-icon" href="/static/icons/apple-touch-icon.png">
<title>PostureGuard AI</title>
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;500;600;700&family=Space+Mono:ital,wght@0,400;0,700&display=swap" rel="stylesheet" media="print" onload="this.media='all'">
<!-- Phông chữ tải nền (không chặn trang hiện ra); KaTeX tải khi mở khung chat (_loadMath); three.js khi khung 3D vào màn hình.
     Đã bỏ Vanta (nền sóng), GSAP và VanillaTilt — thay bằng CSS nhẹ. -->
<script type="module" src="/static/js/browsercam.js"></script>
<style>
:root{
  --bg:   #040c18;  --bg2: #071122;  --bg3: #0a1830;
  --bd:   #172840;  --bd2: #1e3350;
  --c1:   #00e5ff;  --c2: #00ff88;
  --c3:   #ff4d6d;  --c4:  #ffb347;
  --tx:   #e4f2ff;  --txm: #5d8aa8;  --txf: #253d54;
  --sans: 'Space Grotesk',sans-serif;
  --mono: 'Space Mono',monospace;
  --r:    14px;
  --viz-1: #338ced;  --viz-2: #e76624;   /* màu dữ liệu biểu đồ (đã kiểm tra mù màu + tương phản trên nền tối) */
}
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
body{font-family:var(--sans);background:var(--bg);color:var(--tx);overflow-x:hidden;min-height:100vh}
a{text-decoration:none;color:inherit}
/* PRELOADER */
#pre{position:fixed;inset:0;z-index:10000;background:var(--bg);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:20px;transition:opacity .5s}
.pre-spin{width:64px;height:64px;border:3px solid var(--bd2);border-top-color:var(--c2);border-right-color:var(--c1);border-radius:50%;animation:spin 1s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}
.pre-bar{width:200px;height:2px;background:var(--bd);border-radius:99px;overflow:hidden}
.pre-fill{height:100%;background:linear-gradient(90deg,var(--c2),var(--c1));width:0%;transition:width .07s}
.pre-txt{font:11px/1 var(--mono);color:var(--txm);letter-spacing:.18em}
/* NAV — luôn cao 56px, không cuộn ngang: 4 mục chính + đồng hồ + nút ⚙️ (menu gọn cho phần còn lại) */
nav{position:fixed;top:0;left:0;right:0;height:56px;z-index:1000;display:flex;align-items:center;justify-content:space-between;gap:12px;padding:0 18px;overflow:visible;background:rgba(4,12,24,.95);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border-bottom:1px solid var(--bd)}
.logo{display:flex;align-items:center;gap:10px;min-width:0;flex-shrink:0}
.logo-ic{width:34px;height:34px;border-radius:9px;background:linear-gradient(135deg,rgba(0,229,255,.15),rgba(0,255,136,.25));border:1px solid rgba(0,229,255,.5);display:flex;align-items:center;justify-content:center;color:var(--c1);flex-shrink:0;box-shadow:0 0 14px rgba(0,229,255,.3)}
.logo-ic:hover{box-shadow:0 0 20px rgba(0,229,255,.6);transform:scale(1.04)}
.logo-n{font:800 13px/1.2 var(--sans);letter-spacing:.02em;background:linear-gradient(135deg,var(--tx) 30%,var(--c1) 100%);-webkit-background-clip:text;-webkit-text-fill-color:transparent;white-space:nowrap}
.logo-s{font:10px/1.3 var(--mono);color:var(--txm);letter-spacing:.02em;white-space:nowrap}
.nav-r{display:flex;align-items:center;gap:6px;flex-wrap:nowrap;justify-content:flex-end;flex:1 1 auto;min-width:0}
.nav-r>.pill{min-width:0}
#cpt{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.nav-more{position:relative;flex-shrink:0}
.nav-gear{position:relative;width:34px;height:34px;border-radius:10px;border:1px solid var(--bd2);background:rgba(10,24,48,.6);color:var(--tx);font-size:15px;line-height:1;cursor:pointer;display:flex;align-items:center;justify-content:center;transition:border-color .2s,box-shadow .2s}
.nav-gear:hover,.nav-gear[aria-expanded="true"]{border-color:rgba(0,229,255,.55);box-shadow:0 0 12px rgba(0,229,255,.25)}
.nav-gear:focus-visible,.nav-menu .pill:focus-visible,.nav-menu button:focus-visible{outline:2px solid var(--c1);outline-offset:2px}
.nav-menu{position:absolute;top:calc(100% + 10px);right:0;width:min(280px,calc(100vw - 24px));max-height:calc(100vh - 80px);overflow-y:auto;overscroll-behavior:contain;padding:8px;border-radius:14px;background:rgba(7,17,34,.98);border:1px solid var(--bd2);box-shadow:0 18px 40px rgba(0,0,0,.55);display:flex;flex-direction:column;gap:6px;z-index:1001}
.nav-menu[hidden]{display:none}
.nav-menu-h{font:700 9px/1 var(--mono);letter-spacing:.14em;color:var(--txm);padding:6px 4px 2px;text-transform:uppercase}
.nav-menu-sec{display:flex;flex-direction:column;gap:6px}
.nav-menu-sec:empty,.nav-menu-sec:empty+.nav-menu-h{display:none}
.nav-menu .pill,.nav-menu #voice-badge,.nav-menu #ard-reset{width:100%;min-height:44px;padding:0 12px;border-radius:10px;font-size:12px;justify-content:flex-start;gap:8px;box-shadow:none}
/* DẢI NHẮC GIỌNG ĐỌC — trình duyệt chặn giọng đọc tới khi trang có một thao tác; đẩy nội dung xuống (không che) */
#ttsBanner{position:fixed;top:56px;left:0;right:0;z-index:999;height:36px;display:flex;align-items:center;justify-content:center;gap:10px;padding:0 12px;background:rgba(255,179,71,.12);border-bottom:1px solid rgba(255,179,71,.35);color:var(--c4);font:600 12px/1 var(--sans);cursor:pointer;backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px)}
#ttsBanner[hidden]{display:none}
#ttsBannerText{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
body.tts-banner-on #hero{padding-top:106px}
.nav-menu .nav-item{width:100%;min-height:44px;padding:0 12px;border-radius:10px;border:1px solid var(--bd2);background:rgba(255,255,255,.04);color:var(--tx);font:700 11px/1.2 var(--mono);display:flex;align-items:center;gap:8px;cursor:pointer;text-align:left}
.nav-menu .nav-item[aria-pressed="true"]{border-color:rgba(0,255,136,.4);color:var(--c2);background:rgba(0,255,136,.07)}
.nav-ic{display:none}
/* THANH TRÊN ĐIỆN THOẠI ≤ 640px: pill camera chỉ còn 🖥 + chấm màu → logo không bị đè, không tràn ở 320–414px */
@media(max-width:640px){
  #cpt{display:none}
  .nav-ic{display:inline}
  #cpill{min-width:40px;max-width:none;padding:0 9px;gap:5px;justify-content:center}
}
.pill{padding:4px 9px;border-radius:99px;font:700 10px/1 var(--mono);display:flex;align-items:center;gap:5px;border:1px solid var(--bd2);color:var(--txm);background:rgba(10,24,48,.6);backdrop-filter:blur(8px);white-space:nowrap;transition:all .25s;box-shadow:0 2px 6px rgba(0,0,0,.2);flex-shrink:0}
.p-g{border-color:rgba(0,255,136,.4);color:var(--c2);background:rgba(0,255,136,.09);box-shadow:0 0 10px rgba(0,255,136,.2)}
.p-r{border-color:rgba(255,77,109,.45);color:var(--c3);background:rgba(255,77,109,.1);animation:brd 1.8s ease-in-out infinite;box-shadow:0 0 12px rgba(255,77,109,.25)}
@keyframes brd{0%,100%{border-color:rgba(255,77,109,.35);box-shadow:0 0 8px rgba(255,77,109,.2)}50%{border-color:rgba(255,77,109,.8);box-shadow:0 0 16px rgba(255,77,109,.45)}}
.p-a{border-color:rgba(255,179,71,.4);color:var(--c4);background:rgba(255,179,71,.09);box-shadow:0 0 10px rgba(255,179,71,.2)}
.pill-manual{border-color:rgba(255,77,109,.4);color:#ff8fa3;background:rgba(255,77,109,.08)}
.bk{width:6px;height:6px;border-radius:50%;background:currentColor;box-shadow:0 0 8px currentColor;animation:bk 1.4s ease-in-out infinite;flex-shrink:0}
@keyframes bk{0%,100%{opacity:1;transform:scale(1)}50%{opacity:.3;transform:scale(.75)}}
#clk{font:700 11px/1 var(--mono);color:var(--c1);background:rgba(0,229,255,.06);border:1px solid rgba(0,229,255,.2);padding:4px 8px;border-radius:7px;letter-spacing:.04em;white-space:nowrap;flex-shrink:0}
/* VOICE BADGE */
#voice-badge{font:700 10px/1 var(--mono);padding:4px 10px;border-radius:99px;border:1px solid rgba(0,229,255,.35);color:var(--c1);background:rgba(0,229,255,.08);cursor:pointer;transition:all .25s;display:flex;align-items:center;gap:5px;white-space:nowrap;flex-shrink:0;text-align:left}
#voice-badge:hover{background:rgba(0,229,255,.18);box-shadow:0 0 12px rgba(0,229,255,.35)}
#ard-reset{font:700 10px/1 var(--mono);padding:4px 10px;border-radius:99px;border:1px solid var(--bd2);color:var(--txm);background:rgba(255,255,255,.04);cursor:pointer;transition:all .25s;display:flex;align-items:center;gap:5px;white-space:nowrap;flex-shrink:0;text-align:left}
#ard-reset:hover{border-color:var(--c4);color:var(--c4);background:rgba(255,179,71,.1);box-shadow:0 0 10px rgba(255,179,71,.25)}
/* HERO */
#hero{position:relative;padding:70px 16px 18px;min-height:155px;overflow:hidden;display:flex;align-items:center;justify-content:center}
#vbg{position:absolute;inset:0}
.hero-in{position:relative;z-index:1;text-align:center;padding:0 12px;max-width:900px}
.h-title{font-size:clamp(22px,3.2vw,38px);font-weight:800;line-height:1.2;letter-spacing:-.02em;background:linear-gradient(135deg,var(--c1) 0%,var(--c2) 50%,#ffffff 100%);-webkit-background-clip:text;-webkit-text-fill-color:transparent;text-shadow:0 0 24px rgba(0,229,255,.2);margin-bottom:4px}
.h-sts{display:flex;gap:16px;justify-content:center;margin-top:10px;flex-wrap:wrap}
.h-sts > div{background:rgba(7,17,34,.75);border:1px solid rgba(30,51,80,.8);padding:6px 16px;border-radius:10px;backdrop-filter:blur(8px);box-shadow:0 4px 14px rgba(0,0,0,.3);min-width:90px}
.hsi-n{font:800 20px/1 var(--mono);background:linear-gradient(135deg,var(--c1),var(--c2));-webkit-background-clip:text;-webkit-text-fill-color:transparent}
.hsi-l{font:700 9px/1 var(--mono);color:rgba(255,255,255,.45);margin-top:3px;letter-spacing:.08em}
/* MAIN WRAP */
.wrap{max-width:1400px;margin:0 auto;padding:14px 18px 24px}
/* CARDS */
.card{background:var(--bg2);border:1px solid var(--bd);border-radius:var(--r);overflow:hidden;transition:border-color .3s,box-shadow .3s}
.card:hover{border-color:rgba(0,229,255,.12);box-shadow:0 6px 24px rgba(0,0,0,.4)}
.ch{padding:10px 15px;border-bottom:1px solid var(--bd);display:flex;align-items:center;justify-content:space-between;min-height:38px}
.cht{font:700 10px/1 var(--mono);letter-spacing:.07em;display:flex;align-items:center;gap:6px}
.dt-open{font:700 11px/1 var(--mono);color:var(--c1);text-decoration:none;padding:6px 9px;border:1px solid rgba(0,229,255,.45);border-radius:999px;background:rgba(0,229,255,.08);white-space:nowrap}
.dt-open:hover{background:rgba(0,229,255,.18)}
.chs{font:11px/1 var(--mono);color:var(--txm)}
/* GRID LAYOUTS */
.g2{display:grid;gap:12px}
.g2-16{grid-template-columns:1.6fr 1fr}
.g2-eq{grid-template-columns:1fr 1fr}
.g4{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
.g3{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
/* THANH TAB DASHBOARD — dính dưới thanh trên cùng, kính mờ; mỗi tab một phần */
.tabbar{position:sticky;top:64px;z-index:50;display:flex;gap:4px;padding:5px;margin:0 0 12px;border-radius:16px;
  background:rgba(10,24,48,.62);border:1px solid var(--bd2);backdrop-filter:blur(14px) saturate(140%);
  -webkit-backdrop-filter:blur(14px) saturate(140%);box-shadow:0 8px 24px rgba(0,0,0,.35)}
body.tts-banner-on .tabbar{top:100px}
.tab{flex:1 1 0;min-width:0;min-height:42px;display:flex;align-items:center;justify-content:center;gap:7px;padding:0 10px;
  border:0;border-radius:12px;background:transparent;color:var(--txm);font:600 13px/1 var(--sans);cursor:pointer;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;transition:background .2s,color .2s,box-shadow .2s}
.tab:hover{color:var(--tx);background:rgba(255,255,255,.04)}
.tab[aria-selected="true"]{color:var(--tx);background:linear-gradient(180deg,rgba(0,229,255,.17),rgba(0,229,255,.05));
  box-shadow:inset 0 0 0 1px rgba(0,229,255,.38),0 0 18px rgba(0,229,255,.12)}
.tab:focus-visible{outline:2px solid var(--c1);outline-offset:2px}
.tab-ic{font-size:15px;line-height:1}
.tab-pane[hidden]{display:none}
.tab-pane{animation:pgTabIn .25s ease}
@keyframes pgTabIn{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}
@media (prefers-reduced-motion: reduce){.tab-pane{animation:none}}
/* HAI CHẾ ĐỘ — body[data-mode]: phần tử .m-hw chỉ hiện ở chế độ 1, .m-sw chỉ hiện ở chế độ 2 */
body:not([data-mode="hardware"]) .m-hw{display:none!important}
body[data-mode="hardware"] .m-sw,body[data-mode="hardware"] #cpill{display:none!important}
.modebar{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:0 0 12px}
.mode-card{display:flex;align-items:center;gap:13px;min-height:68px;padding:11px 16px;border-radius:16px;cursor:pointer;text-align:left;
  color:var(--txm);font-family:var(--sans);border:1px solid rgba(255,255,255,.1);
  background:linear-gradient(150deg,rgba(255,255,255,.07),rgba(255,255,255,.015));backdrop-filter:blur(14px) saturate(140%);
  -webkit-backdrop-filter:blur(14px) saturate(140%);box-shadow:inset 0 1px 0 rgba(255,255,255,.08);transition:border-color .2s,background .2s,box-shadow .2s}
.mode-card:hover{border-color:rgba(255,255,255,.22);color:var(--tx)}
.mode-card:focus-visible{outline:2px solid var(--c1);outline-offset:2px}
.mode-card b{display:block;font-size:15px;line-height:1.25;color:var(--tx)}
.mode-card small{display:block;margin-top:3px;font-size:12px;line-height:1.35;color:#8fb3cc}
.mode-ic{font-size:25px;line-height:1;flex-shrink:0}
.mode-card{--mc:0,229,255}
.mode-card[data-mode="hardware"]{--mc:0,255,136}
.mode-card[aria-checked="true"]{border-color:rgba(var(--mc),.6);background:linear-gradient(150deg,rgba(var(--mc),.17),rgba(var(--mc),.04));
  box-shadow:inset 0 1px 0 rgba(255,255,255,.14),0 0 22px rgba(var(--mc),.13)}
#modeAsk{position:fixed;inset:0;z-index:100001;display:flex;align-items:center;justify-content:center;padding:18px;overflow:auto;
  background:rgba(2,6,14,.8);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px)}
#modeAsk[hidden]{display:none}
.ma-box{width:100%;max-width:720px;margin:auto}
.ma-box h2{font:700 22px/1.25 var(--sans);text-align:center;margin-bottom:6px}
.ma-box>p{text-align:center;font:14px/1.5 var(--sans);color:#8fb3cc;margin-bottom:18px}
.ma-grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.ma-grid .mode-card{flex-direction:column;align-items:flex-start;padding:20px;border-color:rgba(var(--mc),.35)}
.ma-grid .mode-card:hover{border-color:rgba(var(--mc),.75);box-shadow:0 0 26px rgba(var(--mc),.18)}
.ma-grid .mode-card b{font-size:18px}
.ma-grid .mode-card small{font-size:13.5px;line-height:1.55;margin-top:8px}
.hw-scene{padding:10px 12px 2px}
.hw-scene svg{display:block;width:100%;height:auto}
.hw-scene text{font:600 13px var(--sans);fill:#8fb3cc}
#hwCm{font-size:17px;fill:var(--tx);paint-order:stroke;stroke:var(--bg2);stroke-width:5px}
.hw-fig{transition:transform .5s ease,opacity .3s;transform-box:view-box;transform-origin:0 168px;fill:var(--c2)}
.hw-fig.warn{fill:var(--c4)}.hw-fig.bad{fill:var(--c3)}.hw-fig.ghost{fill:#5d8aa8;opacity:.25}
.hw-leg{display:flex;gap:14px;flex-wrap:wrap;padding:0 14px 10px;font:12px/1.4 var(--sans);color:#8fb3cc}
.hw-leg i,.hw-ir i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;vertical-align:-1px}
.hw-ir{display:flex;gap:8px;padding:0 12px 10px}
.hw-ir span{flex:1;padding:9px 12px;border-radius:10px;border:1px solid var(--bd);background:var(--bg3);font:600 13px/1.2 var(--sans);color:#8fb3cc}
.hw-ir i{background:var(--c2);border-radius:50%}
.hw-ir .off i{background:#3d5a72}.hw-ir .hit{border-color:rgba(255,77,109,.5);color:var(--tx)}.hw-ir .hit i{background:var(--c3)}
.hw-hold{padding:4px 14px 14px}
.hw-hold-h{display:flex;justify-content:space-between;font:600 13px/1.3 var(--sans);color:#8fb3cc;margin-bottom:7px}
.hw-hold-h b{color:var(--tx)}
.hw-track{position:relative;height:10px;border-radius:99px;background:var(--bg3);border:1px solid var(--bd);overflow:hidden}
#hwHold{display:block;height:100%;width:0;background:var(--c2);transition:width .4s linear,background .3s}
#hwHold.attention{background:var(--c4)}#hwHold.alert{background:var(--c3)}
#hwTick{position:absolute;top:0;bottom:0;width:2px;background:rgba(255,255,255,.55)}
.hw-hold-f{display:flex;justify-content:space-between;font:12px/1 var(--sans);color:#8fb3cc;margin-top:7px}
.hw-guide{margin:0 12px 12px;padding:12px 14px;border-radius:12px;border:1px solid var(--bd2);background:rgba(255,255,255,.025);font:13px/1.6 var(--sans);color:#8fb3cc}
.hw-guide[hidden]{display:none}
.hw-guide b{color:var(--tx)}.hw-guide ol{padding-left:18px;margin-top:4px}
.hw-guide code{font:700 13px/1 var(--mono);color:var(--c1)}
.hw-info{display:grid;grid-template-columns:1fr 1fr;gap:7px;padding:0 12px 12px}
.hw-info div{padding:9px 12px;border-radius:9px;border:1px solid var(--bd);background:var(--bg3);font:12px/1.35 var(--sans);color:#8fb3cc}
.hw-info b{display:block;color:var(--tx);font-size:13px}
/* KẾT QUẢ PHIÊN HỌC + GHI CẢNH BÁO SAI (tab Hẹn giờ) */
.timer-state{margin:0 12px 12px;padding:10px 14px;border-radius:10px;border:1px solid rgba(255,179,71,.4);background:rgba(255,179,71,.08);font:600 14px/1.4 var(--sans);text-align:center}
.timer-state[hidden],#ssCard[hidden],#frCard[hidden]{display:none}
.ss-tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
.ss-t{padding:14px;border-radius:12px;border:1px solid var(--bd);background:var(--bg3)}
.ss-t span{display:block;font:12.5px/1.35 var(--sans);color:#8fb3cc;margin-bottom:7px}
.ss-t b{font:700 20px/1.2 var(--sans);color:var(--tx)}
.ss-trend{font:14px/1.5 var(--sans);color:var(--tx)}.ss-trend:empty{display:none}
.fr-p{font:13px/1.5 var(--sans);color:#8fb3cc}
.fr-row{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:9px 2px;border-bottom:1px solid var(--bd);font:13.5px/1.4 var(--sans)}
.fr-t{font:700 12px/1 var(--mono);color:#8fb3cc}.fr-x{flex:1;min-width:170px}.fr-ok{color:var(--c2);font-weight:600}
.fr-h{font:600 13px/1 var(--sans);color:#8fb3cc;padding:8px 2px 2px}
.fr-add{display:flex;gap:8px}
.fr-add input{flex:1;min-width:0;min-height:40px;padding:8px 12px;border-radius:12px;color:var(--tx);font:14px/1.2 var(--sans);border:1px solid rgba(255,255,255,.14);
  background:linear-gradient(135deg,rgba(255,255,255,.08),rgba(255,255,255,.02));outline:none}
.fr-add input:focus{border-color:rgba(0,229,255,.6);box-shadow:0 0 0 3px rgba(0,229,255,.14)}
@media(max-width:640px){
  .mode-card{padding:11px 12px;gap:9px;min-height:62px}
  .mode-card b{font-size:14px}.mode-card small{font-size:11px}.mode-ic{font-size:20px}
  .ma-grid{grid-template-columns:1fr}.ma-grid .mode-card{padding:16px}
  .ss-tiles{grid-template-columns:1fr 1fr}.ss-t{padding:12px}.ss-t b{font-size:17px}
  .hw-scene text{font-size:19px}#hwCm{font-size:24px}
}
.live-pair{margin-bottom:12px;align-items:start}
.live-row{margin-bottom:12px;align-items:start}
.tab-pane > .card{margin-bottom:12px}
/* CAMERA */
.cam-w{position:relative;background:#000;aspect-ratio:16/9;overflow:hidden}
.cam-w img{width:100%;height:100%;object-fit:cover;display:block}
/* Camera của trình duyệt: video + skeleton lật gương như soi gương (điểm khớp tính trên ảnh gốc) */
#bcv,#bcc{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;transform:scaleX(-1);display:none}
#bcc{z-index:3;pointer-events:none}
.bcmsg{position:absolute;left:50%;bottom:12px;transform:translateX(-50%);z-index:5;max-width:92%;padding:8px 12px;border-radius:10px;font:600 12px/1.4 var(--sans);text-align:center;background:rgba(4,12,24,.85);border:1px solid var(--bd2);color:var(--tx)}
.bcmsg-warn{border-color:rgba(255,77,109,.5);color:#ffb3c0}
.bcbtn{margin-left:8px;padding:5px 10px;border:0;border-radius:8px;cursor:pointer;font:700 12px/1 var(--sans);color:#040c18;background:linear-gradient(135deg,var(--c2),var(--c1))}
.cam-ov{position:absolute;top:7px;left:7px;display:flex;flex-direction:column;gap:4px;z-index:4}
.cam-ovr{position:absolute;top:7px;right:7px;display:flex;flex-direction:column;gap:4px;z-index:4}
.tag{font:10px/1 var(--mono);padding:3px 7px;border-radius:5px;backdrop-filter:blur(8px);display:flex;align-items:center;gap:4px}
.tag-g{background:rgba(0,255,136,.12);border:1px solid rgba(0,255,136,.4);color:var(--c2)}
.tag-b{background:rgba(0,229,255,.08);border:1px solid rgba(0,229,255,.35);color:var(--c1)}
.tag-r{background:rgba(255,77,109,.15);border:1px solid rgba(255,77,109,.5);color:var(--c3)}
.tag-d{background:rgba(0,0,0,.4);border:1px solid var(--bd);color:var(--txm)}
/* ALERT BANNER */
.ab{margin:9px 12px;border-radius:10px;padding:10px 13px;display:flex;align-items:center;gap:10px;transition:all .4s}
.ab-ok{background:rgba(0,255,136,.06);border:1px solid rgba(0,255,136,.25)}
.ab-bad{background:rgba(255,77,109,.07);border:1px solid rgba(255,77,109,.4);animation:abp 2s ease-in-out infinite}
.ab-warn{background:rgba(255,179,71,.07);border:1px solid rgba(255,179,71,.4)}
@keyframes abp{0%,100%{border-color:rgba(255,77,109,.35)}50%{border-color:rgba(255,77,109,.7)}}
.ab-ic{font-size:19px;flex-shrink:0}
.ab-t{font:700 13px/1 var(--sans);margin-bottom:3px}
.ab-s{font:12px/1.4 var(--sans);color:var(--txm)}
/* CAM CONTROLS */
.ctr{display:flex;gap:8px;padding:10px 12px;flex-wrap:wrap}
.ctr .btn-on,.ctr .btn-off{flex:1;min-width:110px}
@media(max-width:380px){
  .ctr .lg-navbar{flex:1 1 100%;order:-1;margin-bottom:2px}
}
.btn-on{flex:1;padding:9px 12px;border:none;border-radius:9px;background:linear-gradient(135deg,var(--c2),var(--c1));color:#040c18;font:700 12px/1 var(--sans);cursor:pointer;display:flex;align-items:center;justify-content:center;gap:5px;transition:transform .12s cubic-bezier(0.34, 1.56, 0.64, 1),opacity .2s,box-shadow .2s;opacity:0.5;touch-action:manipulation;-webkit-tap-highlight-color:transparent;user-select:none;-webkit-user-select:none}
.btn-on:hover{transform:translateY(-1px);box-shadow:0 5px 16px rgba(0,229,255,.22)}
.btn-on:active,.btn-on.btn-pressed{transform:scale(0.86)!important}
.btn-on.active{opacity:1;cursor:pointer}
.btn-off{flex:1;padding:9px 12px;border:1px solid var(--bd);border-radius:9px;background:transparent;color:var(--txm);font:600 12px/1 var(--sans);cursor:pointer;display:flex;align-items:center;justify-content:center;gap:5px;transition:transform .12s cubic-bezier(0.34, 1.56, 0.64, 1),opacity .2s,border-color .2s;opacity:0.5;touch-action:manipulation;-webkit-tap-highlight-color:transparent;user-select:none;-webkit-user-select:none}
.btn-off:hover{border-color:var(--c3);color:var(--c3)}
.btn-off:active,.btn-off.btn-pressed{transform:scale(0.86)!important}
.btn-off.active{opacity:1;cursor:pointer}
.btn-manual{flex:1;padding:9px 12px;border:none;border-radius:9px;background:linear-gradient(135deg,#ff4d6d,#dc2626);color:#fff;font:700 12px/1 var(--sans);cursor:pointer;display:flex;align-items:center;justify-content:center;gap:5px;transition:transform .12s cubic-bezier(0.34, 1.56, 0.64, 1),box-shadow .2s;touch-action:manipulation;-webkit-tap-highlight-color:transparent;user-select:none;-webkit-user-select:none}
.btn-manual:hover{transform:translateY(-1px);box-shadow:0 5px 16px rgba(255,77,109,.3)}
.btn-manual:active,.btn-manual.btn-pressed{transform:scale(0.86)!important}
/* SCORE RING */
.sr-w{display:flex;flex-direction:column;align-items:center;padding:14px}
.sr{position:relative;width:96px;height:96px}
.sr svg{transform:rotate(-90deg)}
.sr circle{transition:stroke-dashoffset 1.1s ease,stroke .5s}
.sr-num{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center}
.sr-n{font:800 25px/1 var(--mono)}
.sr-l{font:9px/1 var(--mono);color:var(--txm);letter-spacing:.08em;margin-top:2px}
.sr-sub{font:11px/1 var(--mono);color:var(--txm);margin-top:8px;letter-spacing:.04em}
/* STATS */
.sg{display:grid;grid-template-columns:1fr 1fr;gap:7px;padding:10px 12px}
.sc2{background:var(--bg3);border:1px solid var(--bd);border-radius:9px;padding:10px 12px}
.sn{font:800 19px/1 var(--mono);background:linear-gradient(135deg,var(--c1),var(--c2));-webkit-background-clip:text;-webkit-text-fill-color:transparent;letter-spacing:-.03em}
.sl{font:11px/1.3 var(--sans);color:var(--txm);margin-top:3px}
/* SENSOR */
.sns{display:grid;grid-template-columns:1fr 1fr;gap:7px;padding:10px 12px}
.snc{background:var(--bg3);border:1px solid var(--bd);border-radius:9px;padding:10px;text-align:center}
.snn{font:700 17px/1 var(--mono);margin-bottom:3px}
.snl{font:10px/1 var(--mono);color:var(--txm);letter-spacing:.06em}
.d-bar{height:4px;background:var(--bd);border-radius:99px;margin:8px 12px;overflow:hidden}
.d-fill{height:100%;border-radius:99px;background:linear-gradient(90deg,var(--c2),var(--c1));transition:width .85s ease}
/* TIMER */
.timer-display{font:700 32px/1 var(--mono);color:var(--c1);text-align:center;padding:10px 0}
.timer-input-group{display:flex;gap:8px;align-items:center;padding:8px 12px;flex-wrap:wrap}
.timer-input-group input{width:60px;padding:6px 8px;border-radius:6px;border:1px solid var(--bd);background:var(--bg3);color:var(--tx);font:600 14px/1 var(--mono);text-align:center}
.timer-input-group span{color:var(--txm);font:12px/1 var(--mono)}
.btn-timer-start{flex:1;padding:8px 12px;border:none;border-radius:9px;background:linear-gradient(135deg,#00e5ff,#00ff88);color:#040c18;font:700 12px/1 var(--sans);cursor:pointer;min-width:80px}
.btn-timer-stop{flex:1;padding:8px 12px;border:1px solid var(--bd);border-radius:9px;background:transparent;color:var(--txm);font:600 12px/1 var(--sans);cursor:pointer;min-width:80px}
.btn-timer-stop:hover{border-color:var(--c3);color:var(--c3)}
/* HISTORY */
.hist{padding:10px;display:flex;flex-direction:column;gap:6px;max-height:170px;overflow-y:auto}
.hist::-webkit-scrollbar{width:3px}
.hist::-webkit-scrollbar-thumb{background:var(--bd);border-radius:99px}
.hi{background:var(--bg3);border:1px solid var(--bd);border-radius:8px;padding:8px 11px;display:flex;align-items:center;gap:8px;font-size:12px}
.hi-r{color:var(--txm);flex:1;line-height:1.3}
.hi-t{font:10px/1 var(--mono);color:var(--txf);white-space:nowrap}

/* ── CHATBOT STYLES ─────────────────────────────────────────── */
.chat-hd-ic{width:24px;height:24px;border-radius:7px;background:linear-gradient(135deg,var(--c1),var(--c2));display:inline-flex;align-items:center;justify-content:center;font-size:12px;box-shadow:0 0 10px rgba(0,229,255,.45);flex-shrink:0;vertical-align:-6px;margin-right:6px}
.chat-status-dot{width:6px;height:6px;border-radius:50%;background:var(--c2);box-shadow:0 0 6px var(--c2);display:inline-block;margin-right:5px;animation:bk 1.6s ease-in-out infinite}
#chat-log{scroll-behavior:smooth}
.chat-row{display:flex;gap:8px;align-items:flex-end;max-width:100%}
.chat-row.user{flex-direction:row-reverse}
.chat-av{width:22px;height:22px;border-radius:7px;flex-shrink:0;display:flex;align-items:center;justify-content:center;font-size:11px;margin-bottom:2px}
.chat-av-bot{background:linear-gradient(135deg,var(--c1),var(--c2));box-shadow:0 0 8px rgba(0,229,255,.35)}
.chat-av-user{background:var(--bg3);border:1px solid var(--bd);color:var(--c1)}
.chat-bcol{display:flex;flex-direction:column;max-width:82%}
.chat-row.user .chat-bcol{align-items:flex-end}
.chat-bubble{font:12.5px/1.55 var(--sans);border-radius:13px;padding:9px 12px;animation:chatIn .32s cubic-bezier(.2,.9,.3,1);word-wrap:break-word;white-space:pre-wrap}
@keyframes chatIn{from{opacity:0;transform:translateY(8px) scale(.98)}to{opacity:1;transform:translateY(0) scale(1)}}
.chat-bubble-bot{background:var(--bg3);border:1px solid var(--bd);color:var(--tx);border-bottom-left-radius:4px}
.chat-bubble-user{background:linear-gradient(135deg,rgba(0,229,255,.24),rgba(0,255,136,.15));border:1px solid rgba(0,229,255,.3);color:var(--tx);border-bottom-right-radius:4px}
.chat-time{font:9px/1 var(--mono);color:var(--txf);margin-top:4px;padding:0 2px}
.chat-typing-row{display:flex;gap:8px;align-items:flex-end}
.chat-typing{display:flex;gap:4px;padding:11px 13px;background:var(--bg3);border:1px solid var(--bd);border-radius:13px;border-bottom-left-radius:4px}
.chat-typing span{width:5px;height:5px;border-radius:50%;background:var(--c1);opacity:.5;animation:typingB 1.1s ease-in-out infinite}
.chat-typing span:nth-child(2){animation-delay:.15s}
.chat-typing span:nth-child(3){animation-delay:.3s}
@keyframes typingB{0%,60%,100%{transform:translateY(0);opacity:.35}30%{transform:translateY(-4px);opacity:1}}
.chat-chips{display:flex;gap:6px;flex-wrap:wrap;padding:2px 12px 10px}
.chat-chip.on{border-color:var(--c2);color:var(--c2);background:rgba(0,255,136,.1)}
/* Báo cáo tư thế */
.wr-body{padding:12px 14px;display:flex;flex-direction:column;gap:10px}
.wr-bar{display:flex;gap:8px;align-items:flex-end;flex-wrap:wrap}
/* Ô chọn kiểu liquid glass (thay giao diện <select> gốc; <select> vẫn giữ giá trị + sự kiện change) */
.gsel{position:relative;display:block}
.gsel>select{position:absolute;inset:0;opacity:0;pointer-events:none}
.gsel-btn{display:flex;align-items:center;justify-content:space-between;gap:10px;width:100%;min-height:36px;padding:8px 12px;
  border-radius:12px;color:var(--tx);font:13px/1.2 var(--sans);text-align:left;cursor:pointer;
  background:linear-gradient(135deg,rgba(255,255,255,.11),rgba(255,255,255,.03) 55%,rgba(0,229,255,.05));
  border:1px solid rgba(255,255,255,.15);backdrop-filter:blur(14px) saturate(160%);-webkit-backdrop-filter:blur(14px) saturate(160%);
  box-shadow:inset 0 1px 0 rgba(255,255,255,.22),inset 0 -1px 0 rgba(0,0,0,.25),0 6px 18px rgba(0,0,0,.28);
  transition:border-color .2s,box-shadow .2s,background .2s}
.gsel-btn:hover{border-color:rgba(0,229,255,.45)}
.gsel-btn:focus-visible,.gsel.open .gsel-btn{outline:none;border-color:rgba(0,229,255,.6);
  box-shadow:inset 0 1px 0 rgba(255,255,255,.25),0 0 0 3px rgba(0,229,255,.14),0 8px 22px rgba(0,0,0,.32)}
.gsel-val{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.gsel-val.ph{color:var(--txm)}
.gsel-chev{flex-shrink:0;width:10px;height:10px;border-right:2px solid var(--c1);border-bottom:2px solid var(--c1);
  transform:translateY(-3px) rotate(45deg);transition:transform .25s;opacity:.85}
.gsel.open .gsel-chev{transform:translateY(2px) rotate(225deg)}
.gsel-panel{position:fixed;z-index:9000;display:flex;flex-direction:column;padding:6px;border-radius:16px;
  background:linear-gradient(160deg,rgba(30,58,88,.62),rgba(8,18,34,.72));border:1px solid rgba(255,255,255,.18);
  backdrop-filter:blur(24px) saturate(180%);-webkit-backdrop-filter:blur(24px) saturate(180%);
  box-shadow:inset 0 1px 0 rgba(255,255,255,.28),0 22px 48px rgba(0,0,0,.5),0 0 30px rgba(0,229,255,.1);
  opacity:0;transform:translateY(-6px) scale(.97);transform-origin:top center;pointer-events:none;
  transition:opacity .18s ease,transform .22s cubic-bezier(.2,.9,.3,1.2)}
/* Danh sách cuộn KHÔNG có thanh cuộn: mép trên/dưới mờ dần khi còn nội dung */
.gsel-list{overflow-y:auto;overscroll-behavior:contain;scrollbar-width:none;-ms-overflow-style:none;min-height:0}
.gsel-list::-webkit-scrollbar{display:none}
.gsel-list.fade-b{-webkit-mask-image:linear-gradient(#000 calc(100% - 34px),transparent);mask-image:linear-gradient(#000 calc(100% - 34px),transparent)}
.gsel-list.fade-t{-webkit-mask-image:linear-gradient(transparent,#000 34px);mask-image:linear-gradient(transparent,#000 34px)}
.gsel-list.fade-t.fade-b{-webkit-mask-image:linear-gradient(transparent,#000 34px,#000 calc(100% - 34px),transparent);
  mask-image:linear-gradient(transparent,#000 34px,#000 calc(100% - 34px),transparent)}
/* Dạng lưới (data-cols): mỗi lựa chọn là một nút bo tròn, hiện hết một lần */
.gsel-list.grid{display:grid;gap:6px;padding:2px}
.gsel-list.grid .gsel-opt{justify-content:center;margin:0;padding:10px 6px;border-radius:12px;text-align:center;
  border:1px solid rgba(255,255,255,.08);background:rgba(255,255,255,.035)}
.gsel-list.grid .gsel-opt.act{border-color:rgba(0,229,255,.45);background:rgba(0,229,255,.1)}
.gsel-list.grid .gsel-opt[aria-selected="true"]{border-color:rgba(0,255,136,.55);
  box-shadow:inset 0 1px 0 rgba(255,255,255,.2),0 0 14px rgba(0,255,136,.18)}
.gsel-list.grid .gsel-opt[aria-selected="true"]::after{display:none}
.gsel-panel.up{transform-origin:bottom center;transform:translateY(6px) scale(.97)}
.gsel-panel.show{opacity:1;transform:none;pointer-events:auto}
.gsel-opt{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:9px 12px;margin:2px 0;border-radius:11px;
  color:var(--tx);font:13px/1.3 var(--sans);cursor:pointer;transition:background .15s}
.gsel-opt:hover,.gsel-opt.act{background:rgba(255,255,255,.08)}
.gsel-opt[aria-selected="true"]{background:linear-gradient(90deg,rgba(0,229,255,.24),rgba(0,255,136,.12));color:#fff;
  box-shadow:inset 0 1px 0 rgba(255,255,255,.18)}
.gsel-opt[aria-selected="true"]::after{content:'';width:5px;height:10px;border-right:2px solid var(--c2);border-bottom:2px solid var(--c2);
  transform:rotate(45deg) translate(-2px,-2px)}
.gsel-opt.ph{color:var(--txm)}
@media (prefers-reduced-motion:reduce){.gsel-panel,.gsel-chev{transition:none}}
.wr-btn{background:rgba(0,229,255,.1);border:1px solid rgba(0,229,255,.45);color:var(--c1);border-radius:8px;padding:8px 12px;font:600 12px/1 var(--mono);cursor:pointer;white-space:nowrap}
.wr-btn:disabled{opacity:.5;cursor:wait}
.wr-stats{display:flex;gap:6px;flex-wrap:wrap}
.wr-stat{font:11px/1 var(--mono);padding:6px 9px;border-radius:99px;border:1px solid var(--bd);color:var(--txm)}
.wr-stat b{color:var(--c1);font-weight:700}
.wr-charts{position:relative;display:flex;flex-direction:column;gap:10px}
.wr-fig{margin:0;padding:10px 12px 6px;border-radius:12px;background:rgba(255,255,255,.025);border:1px solid var(--bd)}
.wr-fig figcaption{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;font:600 12px/1.3 var(--sans);color:var(--tx);margin-bottom:4px}
.wr-leg{display:inline-flex;align-items:center;gap:6px;font:11px/1 var(--mono);color:var(--txm)}
.wr-sw{display:inline-block;width:10px;height:10px;border-radius:3px;margin-left:6px}
.wr-sw1{background:var(--viz-1)}.wr-sw2{background:var(--viz-2)}
.wr-fig svg{display:block;width:100%;height:auto;overflow:visible}
.wr-fig svg text{font:10px var(--mono);fill:var(--txm)}
.wr-fig .g{stroke:rgba(255,255,255,.07);stroke-width:1}
.wr-fig .b{stroke:rgba(255,255,255,.2);stroke-width:1}
.wr-fig .hit{fill:transparent;cursor:crosshair}
.wr-fig .hit:hover,.wr-fig .hit.on{fill:rgba(255,255,255,.05)}
.wr-empty{font:12px/1.5 var(--sans);color:var(--txm);padding:6px 2px}
@media(min-width:1024px){                               /* màn hình rộng: 2 biểu đồ / hàng, không kéo cao quá cỡ */
  .wr-charts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));align-items:start}
  .wr-charts > .wr-empty{grid-column:1/-1;order:-1}
}
.wr-table summary{cursor:pointer;font:11px/1 var(--mono);color:var(--txm);padding:4px 2px}
.wr-table table{width:100%;border-collapse:collapse;margin-top:6px;font:11px/1.4 var(--mono);color:var(--tx)}
.wr-table th,.wr-table td{padding:5px 6px;border-bottom:1px solid var(--bd);text-align:right}
.wr-table th:first-child,.wr-table td:first-child{text-align:left}
.wr-table th{color:var(--txm);font-weight:700}
.wr-tip{position:absolute;z-index:5;pointer-events:none;min-width:150px;padding:8px 10px;border-radius:10px;background:rgba(7,17,34,.96);border:1px solid var(--bd2);box-shadow:0 8px 24px rgba(0,0,0,.45);font:11px/1.55 var(--mono);color:var(--tx);white-space:nowrap}
.wr-tip b{color:var(--tx)}
.wr-tip i{display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:5px}
a.wr-btn{display:inline-flex;align-items:center;text-decoration:none}
.wr-text{white-space:pre-wrap;font:13.5px/1.6 var(--sans,system-ui);color:var(--tx);max-height:420px;overflow:auto;padding-right:4px}
/* Ôn tập trắc nghiệm trong khung chat */
.qz{border:1px solid rgba(0,229,255,.35);border-radius:12px;padding:10px 12px;background:rgba(0,229,255,.05);display:flex;flex-direction:column;gap:10px;max-width:100%}
.qz-h{font:700 12px/1.3 var(--mono);color:var(--c1)}
.qz-q{font:13.5px/1.5 var(--sans,system-ui);color:var(--tx)}
.qz-o{display:block;width:100%;text-align:left;margin-top:5px;padding:7px 9px;border-radius:8px;border:1px solid var(--bd);background:rgba(255,255,255,.03);color:var(--tx);font:13px/1.4 var(--sans,system-ui);cursor:pointer}
.qz-o:disabled{cursor:default}
.qz-o.ok{border-color:var(--c2);background:rgba(0,255,136,.12)}
.qz-o.bad{border-color:#ff4d6d;background:rgba(255,77,109,.12)}
.qz-x{font:12px/1.5 var(--sans,system-ui);color:var(--txm);margin-top:5px}
.qz-sum{font:700 13px/1.4 var(--mono);color:var(--c2)}
.chat-chip{font:10px/1 var(--mono);padding:5px 10px;border-radius:99px;border:1px solid var(--bd);color:var(--txm);background:rgba(255,255,255,.03);cursor:pointer;transition:all .2s;white-space:nowrap}
.chat-chip:hover{border-color:var(--c1);color:var(--c1);background:rgba(0,229,255,.09);transform:translateY(-1px)}
.chat-input-wrap{display:flex;gap:8px;padding:10px 12px;border-top:1px solid var(--bd);align-items:center}
.chat-mic-btn{flex:0 0 auto;width:38px;height:38px;border-radius:10px;border:1px solid var(--bd);background:var(--bg3);color:var(--c1);cursor:pointer;font-size:16px;transition:all .25s;display:flex;align-items:center;justify-content:center}
.chat-mic-btn:hover{border-color:var(--c1)}
.chat-mic-btn.listening{background:var(--c3);color:#fff;border-color:var(--c3);animation:micPulse 1.15s ease-in-out infinite}
@keyframes micPulse{0%,100%{box-shadow:0 0 0 0 rgba(255,77,109,.55)}50%{box-shadow:0 0 0 9px rgba(255,77,109,0)}}
.chat-text-input{flex:1;padding:9px 13px;border-radius:10px;border:1px solid var(--bd);background:var(--bg3);color:var(--tx);font:13px var(--sans);transition:border-color .2s}
.chat-text-input:focus{outline:none;border-color:var(--c1)}
.chat-send-btn{flex:0 0 auto;padding:9px 16px;border:none;border-radius:10px;background:linear-gradient(135deg,var(--c1),var(--c2));color:#040c18;font:700 12px var(--sans);cursor:pointer;transition:all .2s}
.chat-send-btn:hover{transform:translateY(-1px);box-shadow:0 5px 14px rgba(0,229,255,.25)}
.chat-send-btn:active{transform:translateY(0)}
.chat-img-btn{flex:0 0 auto;width:38px;height:38px;border-radius:10px;border:1px solid var(--bd);background:var(--bg3);color:var(--c1);cursor:pointer;font-size:16px;transition:all .25s;display:flex;align-items:center;justify-content:center}
.chat-img-btn:hover{border-color:var(--c1)}
.chat-img-preview-wrap{display:none;padding:8px 12px 0;align-items:center;gap:8px}
.chat-img-preview-wrap.active{display:flex}
.chat-img-preview-wrap img{width:44px;height:44px;object-fit:cover;border-radius:8px;border:1px solid var(--bd)}
.chat-img-preview-remove{font:11px/1 var(--mono);color:var(--c3);cursor:pointer;padding:3px 8px;border:1px solid rgba(255,77,109,.35);border-radius:99px;background:rgba(255,77,109,.08)}
.chat-bubble img.chat-msg-img{max-width:100%;border-radius:9px;display:block;margin-top:6px;cursor:pointer}
.chat-bubble .katex{color:var(--tx);font-size:1.05em}
.chat-bubble .katex-display{overflow-x:auto;overflow-y:hidden;margin:6px 0;padding-bottom:3px}
.chat-bubble .katex-display::-webkit-scrollbar{height:4px}
/* ── Priority #1: nút feedback hữu ích/không hữu ích ── */
.chat-fb{display:flex;gap:6px;margin-top:5px;padding:0 2px}
.chat-fb-btn{font:10px/1 var(--mono);color:var(--txf);cursor:pointer;padding:3px 8px;border:1px solid var(--bd);border-radius:99px;background:rgba(255,255,255,.03);transition:all .2s}
.chat-fb-btn:hover{color:var(--c1);border-color:var(--c1);background:rgba(0,229,255,.08)}

/* ═══════════════ BONG BÓNG CHAT NỔI (Messenger-style - CỐ ĐỊNH 100%) ═══════════════ */
#chatBubbleWrap{position:fixed !important;bottom:24px;right:24px;z-index:99999 !important;display:flex;flex-direction:column;align-items:flex-end;gap:12px;pointer-events:none}
#chatBubbleWrap > *{pointer-events:auto}

#chatBubble{
  width:58px;height:58px;border-radius:50%;border:1px solid rgba(255,255,255,.25);
  cursor:pointer;display:flex;align-items:center;justify-content:center;font-size:26px;
  position:relative;color:#040c18;
  background:linear-gradient(135deg,var(--c1),var(--c2));
  box-shadow:0 10px 28px rgba(0,229,255,.45),0 3px 10px rgba(0,0,0,.45),inset 0 1px 0 rgba(255,255,255,.5);
  transition:transform .22s cubic-bezier(.2,.9,.3,1),box-shadow .22s;
  flex-shrink:0;touch-action:manipulation;
}
#chatBubble:hover{transform:translateY(-2px) scale(1.06);box-shadow:0 14px 34px rgba(0,229,255,.6),0 4px 12px rgba(0,0,0,.5)}
#chatBubble.liquid-pop{animation:liquidBounce .64s cubic-bezier(.34,1.56,.64,1)}
#chatBubble.panel-open{background:linear-gradient(135deg,var(--bg3),var(--bg2));color:var(--c1);border-color:rgba(0,229,255,.4)}

@keyframes liquidBounce{
  0%{border-radius:50%;transform:scale(1) rotate(0)}
  20%{border-radius:60% 40% 52% 48% / 46% 54% 38% 62%;transform:scale(.8,1.2) rotate(-4deg)}
  40%{border-radius:40% 60% 62% 38% / 62% 38% 55% 45%;transform:scale(1.16,.84) rotate(3deg)}
  60%{border-radius:57% 43% 40% 60% / 40% 60% 50% 50%;transform:scale(.92,1.08) rotate(-2deg)}
  80%{border-radius:46% 54% 53% 47% / 52% 48% 54% 46%;transform:scale(1.04,.97) rotate(1deg)}
  100%{border-radius:50%;transform:scale(1) rotate(0)}
}

.chat-unread-badge{
  position:absolute;top:-3px;right:-3px;min-width:19px;height:19px;padding:0 5px;
  border-radius:99px;background:var(--c3);color:#fff;font:700 10px/19px var(--mono);
  text-align:center;box-shadow:0 0 0 2px var(--bg),0 0 10px rgba(255,77,109,.6);
  animation:badgePulse 1.8s ease-in-out infinite;
}
@keyframes badgePulse{0%,100%{transform:scale(1)}50%{transform:scale(1.14)}}

#chatPanel{
  position:fixed !important;bottom:92px;right:24px;
  width:380px;max-width:calc(100vw - 32px);
  height:560px;max-height:calc(100vh - 120px);
  border-radius:20px;overflow:hidden;
  display:flex;flex-direction:column;
  background:linear-gradient(165deg,rgba(15,26,45,.94),rgba(7,17,34,.97));
  backdrop-filter:blur(24px) saturate(180%);-webkit-backdrop-filter:blur(24px) saturate(180%);
  border:1px solid rgba(0,229,255,.25);
  box-shadow:0 24px 70px rgba(0,0,0,.65),0 0 24px rgba(0,229,255,.15),inset 0 1px 0 rgba(255,255,255,.1);
  transform:scale(.82) translateY(22px);opacity:0;pointer-events:none;
  transform-origin:bottom right;
  transition:transform .28s cubic-bezier(.2,.9,.3,1),opacity .2s ease;
  z-index:99999 !important;
}
#chatPanel.open{transform:scale(1) translateY(0);opacity:1;pointer-events:auto}
#chatPanel.wake-pop{animation:panelPopIn .68s cubic-bezier(.34,1.56,.64,1)}
@keyframes panelPopIn{
  0%{transform:scale(.35) translateY(40px);opacity:0}
  50%{transform:scale(1.07) translateY(-6px);opacity:1}
  72%{transform:scale(.96) translateY(2px)}
  100%{transform:scale(1) translateY(0)}
}
#chatPanel .chat-panel-hd{cursor:default;flex-shrink:0}
#chatPanel #chat-log{flex:1;min-height:0}
#chatPanel .chat-chips,#chatPanel .chat-input-wrap,#chatPanel .chat-img-preview-wrap{flex-shrink:0}
#chatPanelClose{
  width:24px;height:24px;border-radius:50%;display:flex;align-items:center;justify-content:center;
  cursor:pointer;color:var(--txm);font:14px/1 var(--sans);background:rgba(255,255,255,.06);
  transition:all .2s;
}
#chatPanelClose:hover{background:rgba(255,77,109,.18);color:var(--c3)}

/* ── TỐI ƯU GIAO DIỆN TRÊN ĐIỆN THOẠI & TABLET (Mobile Responsive) ── */
@media(max-width:640px){
  #chatBubbleWrap{bottom:16px !important;right:16px !important}
  #chatBubble{width:50px;height:50px;font-size:23px}
  #chatPanel{
    position:fixed !important;
    left:10px !important;right:10px !important;bottom:76px !important;
    width:auto !important;max-width:none !important;
    height:min(78vh, 580px) !important;
    border-radius:18px !important;
    transform-origin:bottom center !important;
  }
}

/* ── AI WAKE OVERLAY (Removed glare sweep) ── */
#aiWakeOverlay{display:none;}

/* ═══════════════ LIQUID GLASS NAVBAR (thanh nhộng trượt, kiểu iOS/segmented control) ═══════════════ */
.lg-navbar{
  position:relative;display:flex;flex:1.3;min-width:168px;border-radius:99px;padding:4px;
  background:linear-gradient(160deg,rgba(255,255,255,.09),rgba(255,255,255,.02));
  backdrop-filter:blur(16px) saturate(160%);-webkit-backdrop-filter:blur(16px) saturate(160%);
  border:1px solid rgba(255,255,255,.14);
  box-shadow:inset 0 1px 0 rgba(255,255,255,.08),0 4px 14px rgba(0,0,0,.25);
  overflow:hidden;
}
.lg-pill{
  position:absolute;top:4px;bottom:4px;left:4px;width:calc(50% - 4px);border-radius:99px;
  background:linear-gradient(135deg,var(--c1),var(--c2));
  box-shadow:0 2px 12px rgba(0,229,255,.5),inset 0 1px 0 rgba(255,255,255,.55);
  transition:transform .42s cubic-bezier(.34,1.35,.4,1);
  z-index:0;pointer-events:none;transform:translateX(0);
}
.lg-navbar.pos-1 .lg-pill{transform:translateX(100%)}
.lg-nav-btn{
  position:relative;z-index:1;flex:1;border:none;background:transparent;padding:8px 6px;
  font:700 11.5px/1 var(--sans);color:var(--txm);display:flex;align-items:center;justify-content:center;
  gap:5px;cursor:pointer;border-radius:99px;transition:color .3s;white-space:nowrap;
}
.lg-nav-btn.active{color:#040c18}
.lg-navbar-sm{flex:none;padding:3px;min-width:0}
.lg-navbar-sm .lg-nav-btn{font:700 10px/1 var(--mono);padding:6px 8px}
@media(max-width:420px){
  .lg-navbar .lg-nav-btn span{display:none}
  .lg-navbar .lg-nav-btn{padding:8px 4px}
}

/* METRIC TILT CARDS */
.mc{background:var(--bg2);border:1px solid var(--bd);border-radius:var(--r);padding:16px;transform-style:preserve-3d;position:relative;overflow:hidden;transition:border-color .3s}
.mc::before{content:'';position:absolute;top:0;left:0;right:0;height:2px;background:linear-gradient(90deg,var(--c2),var(--c1));transform:scaleX(0);transform-origin:left;transition:transform .4s cubic-bezier(0.16,1,0.3,1)}
.mc:hover::before{transform:scaleX(1)}
.mc:hover{border-color:rgba(0,229,255,.28)}
.mc-ic{font-size:18px;margin-bottom:8px;opacity:.65}
.mc-lb{font:10px/1 var(--mono);color:var(--txm);letter-spacing:.09em;text-transform:uppercase;margin-bottom:5px}
.mc-v{font:700 22px/1 var(--mono);letter-spacing:-.03em;margin-bottom:7px}
.mv-ok{color:var(--c2)}.mv-w{color:var(--c4)}.mv-b{color:var(--c3)}
.mc-bar{height:3px;background:var(--bd);border-radius:99px;overflow:hidden}
.mc-fill{height:100%;border-radius:99px;transition:width .6s ease,background .4s}
/* 3D VIEWER — hologram giải phẫu + thẻ số liệu nối bằng đường SVG */
#th-w{border-radius:var(--r);overflow:hidden;aspect-ratio:16/10;position:relative;border:1px solid var(--bd);background:radial-gradient(90% 70% at 50% 88%,rgba(0,229,255,.11),transparent 62%),radial-gradient(60% 50% at 50% 30%,rgba(0,140,255,.07),transparent 70%),linear-gradient(180deg,#06111f,#030911)}
#th-w canvas{position:absolute;inset:0;width:100%!important;height:100%!important;display:block;touch-action:pan-y;cursor:grab;outline:none}
#th-w canvas:active{cursor:grabbing}
#th-w canvas:focus-visible{box-shadow:inset 0 0 0 2px var(--c1)}
.th-hint{position:absolute;bottom:8px;left:50%;transform:translateX(-50%);font:10px/1 var(--mono);color:var(--txf);pointer-events:none;letter-spacing:.1em;white-space:nowrap;z-index:3}
.th-lines{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:2;overflow:visible}
.th-ln{fill:none;stroke:var(--c1);stroke-width:1;opacity:.8}
circle.th-ln{stroke-width:1.4}
.th-ln.warn{stroke:var(--c4)}.th-ln.bad{stroke:var(--c3)}
.th-co{position:absolute;z-index:3;pointer-events:none;min-width:116px;padding:7px 10px 7px 11px;border-radius:8px;border:1px solid rgba(0,229,255,.38);background:linear-gradient(135deg,rgba(0,229,255,.12),rgba(4,12,24,.82) 70%);box-shadow:inset 0 0 14px rgba(0,229,255,.07);color:var(--c1);transition:color .4s,border-color .4s}
.th-co::before{content:'';position:absolute;left:-1px;top:6px;bottom:6px;width:2px;border-radius:2px;background:currentColor;box-shadow:0 0 6px currentColor}
.th-co-l{display:block;font:700 9px/1.2 var(--mono);letter-spacing:.1em;text-transform:uppercase;color:rgba(228,242,255,.6)}
.th-co-v{display:block;font:700 15px/1.25 var(--mono);margin-top:3px;color:currentColor}
.th-co.warn{color:var(--c4);border-color:rgba(255,179,71,.5)}
.th-co.bad{color:var(--c3);border-color:rgba(255,77,109,.55)}
#co-hd{left:10px;top:6%}#co-sh{left:10px;top:30%}#co-el{left:10px;top:54%}#co-hp{left:10px;top:78%}
#co-nk{right:10px;top:6%}#co-tr{right:10px;top:30%}#co-sc{right:10px;top:72%}
#co-sc .th-co-v{font-size:22px}
#th-w.th-compact .th-co{min-width:88px;width:auto;max-width:46%;padding:5px 7px 5px 8px}
#th-w.th-compact .th-co-l{font-size:8px;letter-spacing:.04em;white-space:nowrap}
#th-w.th-compact .th-co-v{font-size:12px}
#th-w.th-compact #co-sc .th-co-v{font-size:16px}
#th-w.th-compact #co-sh,#th-w.th-compact #co-el,#th-w.th-compact #co-hp{display:none}
#th-w.th-compact #co-tr{left:8px;right:auto;top:auto;bottom:34px}
#th-w.th-compact #co-hd{left:8px;top:8px}#th-w.th-compact #co-nk{right:8px;top:8px}
#th-w.th-compact #co-sc{right:8px;top:auto;bottom:34px}
#th-w.th-fallback .th-lines{display:none}
.th-fb{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;color:var(--c1);z-index:1}
.th-fb svg{width:46%;max-height:68%;filter:drop-shadow(0 0 6px rgba(0,229,255,.5))}
.th-fb p{font:11px/1.4 var(--mono);color:var(--txm);text-align:center;padding:0 140px}
#th-w.th-compact .th-fb p{padding:0 16px}
.th-legend{display:flex;flex-wrap:wrap;align-items:center;gap:6px 14px;padding:10px 2px 0;font:11px/1.3 var(--mono);color:var(--txm)}
.th-legend i{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;box-shadow:0 0 6px currentColor}
@media(max-width:560px){#th-w{aspect-ratio:1}}
/* SETTINGS */
.set-g{display:grid;grid-template-columns:1fr 1fr;gap:18px;padding:14px}
.sg-ttl{font:10px/1 var(--mono);color:var(--txf);letter-spacing:.14em;text-transform:uppercase;margin-bottom:11px;padding-bottom:7px;border-bottom:1px solid var(--bd)}
.sl-row{margin-bottom:12px}
.sl-hd{display:flex;justify-content:space-between;align-items:center;margin-bottom:4px}
.sl-lb{font:12px/1 var(--mono);color:var(--txm)}
.sl-v{font:700 12px/1 var(--mono);color:var(--c1)}
input[type=range]{-webkit-appearance:none;width:100%;height:3px;border-radius:99px;background:var(--bd);outline:none;cursor:pointer}
input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;width:13px;height:13px;border-radius:50%;background:var(--c1);cursor:pointer;box-shadow:0 0 6px rgba(0,229,255,.5)}
.btn-sv{width:100%;padding:9px;border:none;border-radius:9px;background:linear-gradient(135deg,var(--c1),var(--c2));color:#040c18;font:700 12px/1 var(--sans);cursor:pointer;margin-top:12px;transition:all .25s}
.btn-sv:hover{transform:translateY(-1px);box-shadow:0 5px 14px rgba(0,229,255,.2)}
/* FOOTER */
footer{border-top:1px solid var(--bd);padding:13px 20px;display:flex;justify-content:space-between;align-items:center;font:11px/1 var(--mono);color:var(--txf)}
/* SCROLLBAR */
::-webkit-scrollbar{width:4px}
::-webkit-scrollbar-track{background:var(--bg)}
::-webkit-scrollbar-thumb{background:var(--bd);border-radius:99px}
::-webkit-scrollbar-thumb:hover{background:var(--c1)}
/* RESPONSIVE */
@media(max-width:1150px){
  .logo-s{display:none}
}
@media(max-width:1023px){
  #clk{display:none}
}
@media(max-width:1024px){
  .g2-16{grid-template-columns:1fr}
  .g2-eq{grid-template-columns:1fr}
  .g3{grid-template-columns:1fr 1fr}
  .g2-eq.live-pair{grid-template-columns:1fr 1fr}   /* camera | 3D vẫn cạnh nhau để đối chiếu */
}
@media(max-width:767px){
  .g2-eq.live-pair{grid-template-columns:1fr}
}
@media(max-width:640px){
  .g3{grid-template-columns:1fr}
  .tab{font-size:12px;gap:5px;padding:0 6px}
  .tab-tx-long{display:none}
}
@media(max-width:768px){
  nav{padding:0 12px;height:56px;gap:10px}
  /* Trạng thái + Mode được JS chuyển vào menu ⚙️; trên thanh chỉ còn Camera + ⚙️ */
  .nav-r>.pill{min-height:40px;padding:0 11px;font-size:11px}
  #cpill{max-width:130px}
  .nav-gear{width:44px;height:44px;font-size:18px}
  #hero{padding:68px 12px 14px;min-height:145px}
  .g4{grid-template-columns:1fr 1fr}
  .set-g{grid-template-columns:1fr}
}
@media(max-width:560px){
  .logo-n{display:none}
}
@media(max-width:500px){
  nav{padding:0 10px;height:56px;gap:8px}
  .nav-r{gap:5px}
  .h-title{font-size:20px}
  .h-sts{gap:8px}
  .h-sts > div{padding:5px 12px;min-width:70px}
  .hsi-n{font-size:16px}
  .g4{grid-template-columns:1fr}
}
/* ── BẢNG "MÁY NÀY" ─────────────────────────────────────────────────────── */
#devPanel{position:fixed;inset:0;z-index:100002;display:none;align-items:center;justify-content:center;padding:16px;background:rgba(2,6,14,.72)}
#devPanel.open{display:flex}
.dp-box{width:100%;max-width:420px;max-height:92vh;overflow:auto;background:var(--bg2);border:1px solid var(--bd2);border-radius:16px;padding:20px}
.dp-h{display:flex;align-items:center;justify-content:space-between;margin-bottom:14px;font:700 16px/1.2 var(--sans)}
.dp-x{background:none;border:0;color:var(--txm);font-size:22px;cursor:pointer;line-height:1}
.dp-sec{border-top:1px solid var(--bd);padding:14px 0}
.dp-sec:first-of-type{border-top:0;padding-top:0}
.dp-t{font:700 13px/1.3 var(--sans);margin-bottom:6px}
.dp-s{font:12px/1.5 var(--sans);color:var(--txm)}
.dp-id{display:flex;align-items:center;gap:8px;margin-top:8px}
.dp-id code{flex:1;font:700 20px/1.2 var(--mono);color:var(--c1);background:#0a1830;border:1px solid var(--bd2);border-radius:10px;padding:10px 12px;letter-spacing:.04em}
.dp-btn{display:inline-block;padding:10px 14px;border-radius:10px;border:1px solid rgba(0,229,255,.45);background:transparent;color:var(--c1);font:700 13px/1 var(--sans);cursor:pointer}
.dp-btn.pri{border:0;color:#040c18;background:linear-gradient(135deg,var(--c2),var(--c1))}
.dp-btn.dng{border-color:rgba(255,77,109,.5);color:var(--c3)}
.dp-id code.dp-url{font-size:12px;letter-spacing:0;overflow-wrap:anywhere;word-break:break-all}
#shareQr{display:flex;justify-content:center;margin:8px 0}
#shareQr img{width:180px;height:180px;image-rendering:pixelated;background:#fff;padding:8px;border-radius:10px}
/* Phiên mở bằng link xem: chỉ xem — ẩn mọi nút điều khiển (server cũng chặn mọi yêu cầu ghi) */
#viewBanner{display:none;margin:0 0 12px;padding:10px 14px;border-radius:12px;border:1px solid rgba(0,229,255,.35);
  background:rgba(0,229,255,.08);color:#c8f6ff;font:600 13px/1.45 var(--sans)}
body.pg-viewer #viewBanner{display:block}
body.pg-viewer #modeBar,body.pg-viewer #modeAsk,body.pg-viewer #btnCamOn,body.pg-viewer #btnCamOff,
body.pg-viewer #tab-timer,body.pg-viewer #tab-settings,body.pg-viewer #chatBubble,body.pg-viewer #chatPanel,
body.pg-viewer #voice-badge,body.pg-viewer #ard-reset,body.pg-viewer #mathpill,body.pg-viewer #devpill,
body.pg-viewer #acctBtn,body.pg-viewer #bcmsg .bcbtn{display:none!important}
.dp-in{width:100%;padding:10px 12px;margin-top:8px;border-radius:10px;border:1px solid var(--bd2);background:#0a1830;color:var(--tx);font-size:15px}
.dp-row{display:flex;gap:8px;margin-top:10px;flex-wrap:wrap}
.dp-msg{font:12px/1.4 var(--sans);margin-top:8px;min-height:16px}
/* ── HIỆU NĂNG (v15) ─────────────────────────────────────────────────────── */
#vbg{background:radial-gradient(120% 140% at 50% 0%,rgba(0,229,255,.10) 0%,rgba(0,255,136,.05) 35%,transparent 70%),var(--bg)}
.card{contain:layout paint}
.wrap .card{content-visibility:auto;contain-intrinsic-size:auto 420px}
.cam-w,#th-w{contain:strict}
.pg-in{animation:pgIn .45s ease-out both}
@keyframes pgIn{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:none}}
.btn-pressed{transform:scale(.92)!important;transition:transform .08s ease-out!important}
@media (max-width:768px),(hover:none){
  *{backdrop-filter:none!important;-webkit-backdrop-filter:none!important}
  .gsel-panel{background:linear-gradient(160deg,#1b3350,#0a1628)}
  #chatPanel{background:linear-gradient(165deg,#0f1a2d,#071122)}
  #ttsBanner{background:#2a2217}
  #modeAsk{background:rgba(2,6,14,.92)}
  .card:hover{box-shadow:none}
  .pill,.p-g,.p-a,.p-r,.logo-ic,.h-sts>div{box-shadow:none!important}
  .p-r,.ab-bad,.bk{animation:none!important}
  .h-title{text-shadow:none}
}
@media (prefers-reduced-motion:reduce){
  *,*::before,*::after{animation-duration:.001ms!important;animation-iteration-count:1!important;transition-duration:.001ms!important}
}
/* ═══════════ ĐIỆN THOẠI + ỨNG DỤNG CÀI ĐẶT (v16) ═══════════════════════════════════════
   • Tai thỏ / thanh điều hướng: chừa env(safe-area-inset-*) — không phần tử nào bị khuất hay tràn viền.
   • ≤767px: thanh tab thành thanh điều hướng dưới đáy (kiểu ứng dụng), chỉ báo trượt theo tab và theo ngón tay.
   • Vuốt trái/phải trên nội dung để chuyển tab (pgSwipe). Mở dạng ứng dụng (standalone) → đầu trang gọn hơn. */
html{-webkit-text-size-adjust:100%;text-size-adjust:100%}
img,video,canvas,iframe{max-width:100%}
.wrap{overflow-x:clip}
.card,.mc,.ch,.cht,.dp-s,.dp-t{min-width:0}
.card p,.card li,.card small,.dp-s,.err{overflow-wrap:anywhere}
nav{padding-top:env(safe-area-inset-top);height:calc(56px + env(safe-area-inset-top));
  padding-left:max(12px,env(safe-area-inset-left));padding-right:max(12px,env(safe-area-inset-right))}
#ttsBanner{top:calc(56px + env(safe-area-inset-top))}
#hero{padding-top:calc(70px + env(safe-area-inset-top))}
body.tts-banner-on #hero{padding-top:calc(106px + env(safe-area-inset-top))}
.tabbar{top:calc(64px + env(safe-area-inset-top));position:sticky}
body.tts-banner-on .tabbar{top:calc(100px + env(safe-area-inset-top))}
.wrap{padding-left:max(12px,env(safe-area-inset-left));padding-right:max(12px,env(safe-area-inset-right))}
.tab{position:relative;z-index:1}
.tab-ind{position:absolute;z-index:0;top:5px;bottom:5px;left:0;width:0;border-radius:12px;pointer-events:none;
  background:linear-gradient(180deg,rgba(0,229,255,.20),rgba(0,229,255,.06));
  box-shadow:inset 0 0 0 1px rgba(0,229,255,.40),0 0 18px rgba(0,229,255,.14);
  transition:transform .34s cubic-bezier(.2,.8,.2,1),width .34s cubic-bezier(.2,.8,.2,1)}
.tabbar.has-ind .tab[aria-selected="true"]{background:transparent;box-shadow:none}
.tabbar.dragging .tab-ind{transition:none}
.tab-pane.in-l{animation:paneInL .32s cubic-bezier(.2,.8,.2,1)}
.tab-pane.in-r{animation:paneInR .32s cubic-bezier(.2,.8,.2,1)}
@keyframes paneInL{from{opacity:.2;transform:translateX(42px)}to{opacity:1;transform:none}}
@keyframes paneInR{from{opacity:.2;transform:translateX(-42px)}to{opacity:1;transform:none}}
.tab-pane.dragging{transition:none;will-change:transform}
.tab-pane.snap{transition:transform .25s cubic-bezier(.2,.8,.2,1),opacity .25s}
.nav-menu .nav-item[hidden]{display:none}
@media(max-width:767px){
  .tabbar{position:fixed;top:auto!important;margin:0;z-index:1500;padding:6px;border-radius:22px;
    left:calc(10px + env(safe-area-inset-left));right:calc(10px + env(safe-area-inset-right));
    bottom:calc(10px + env(safe-area-inset-bottom));background:rgba(8,20,40,.97);
    box-shadow:0 8px 20px rgba(0,0,0,.5),inset 0 1px 0 rgba(255,255,255,.07)}
  .tab{flex-direction:column;justify-content:center;gap:4px;min-height:54px;padding:0 2px;border-radius:16px;font:600 11px/1.1 var(--sans);
    touch-action:manipulation;-webkit-tap-highlight-color:transparent}
  .tab:hover{background:transparent}
  .tab-ic{font-size:21px;transition:transform .28s cubic-bezier(.3,1.4,.5,1)}
  .tab[aria-selected="true"] .tab-ic{transform:translateY(-1px) scale(1.14)}
  .tab-ind{top:6px;bottom:6px;border-radius:16px}
  body{padding-bottom:calc(84px + env(safe-area-inset-bottom))}
  footer{padding-bottom:calc(13px + env(safe-area-inset-bottom))}
  #chatBubbleWrap{bottom:calc(88px + env(safe-area-inset-bottom))!important;right:calc(14px + env(safe-area-inset-right))!important}
  #chatPanel{bottom:calc(146px + env(safe-area-inset-bottom))!important;
    height:min(560px,calc(100dvh - 222px - env(safe-area-inset-top) - env(safe-area-inset-bottom)))!important}
  .gsel-panel{max-width:calc(100vw - 20px)}
}
@media(max-width:340px){
  .tab{font-size:10px}
  .tab-ic{font-size:19px}
}
/* Mở như ứng dụng (đã cài): đầu trang gọn, không kéo cả trang khi vuốt quá đà */
body.is-app{overscroll-behavior-y:none;-webkit-tap-highlight-color:transparent}
body.is-app #hero{min-height:0;padding-bottom:8px}
body.is-app .h-title{font-size:18px;margin-bottom:0}
body.is-app .h-sts{margin-top:8px}
body.is-app button,body.is-app .tab,body.is-app .mode-card{-webkit-user-select:none;user-select:none}
#acctPw[hidden],#acctMake[hidden],#shareOn[hidden],#shareOff[hidden]{display:none}
</style>
</head>
<body>
<div id="pre">
  <div class="pre-spin"></div>
  <div class="pre-bar"><div class="pre-fill" id="pf"></div></div>
  <div class="pre-txt">ĐANG KHỞI ĐỘNG POSTUREGUARD AI...</div>
</div>
<nav>
  <div class="logo">
    <div class="logo-ic">
      <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <path d="M12 2L3 7v6c0 5.55 3.84 10.74 9 12 5.16-1.26 9-6.45 9-12V7l-9-5z" fill="rgba(0,229,255,0.18)" stroke="#00e5ff"/>
        <circle cx="12" cy="7" r="1.5" fill="#00ff88" stroke="#00ff88"/>
        <circle cx="12" cy="11.5" r="1.5" fill="#00e5ff" stroke="#00e5ff"/>
        <circle cx="12" cy="16" r="1.5" fill="#00ff88" stroke="#00ff88"/>
        <path d="M12 8.5v1.5M12 13v1.5" stroke="#e4f2ff" stroke-width="1.4"/>
      </svg>
    </div>
    <div><div class="logo-n">BẢO VỆ DÁNG NGỒI</div><div class="logo-s">Giám sát tư thế · 2 chế độ</div></div>
  </div>
  <div class="nav-r" id="navBar">
    <div class="pill" id="cpill" title="Camera"><div class="bk"></div><span class="nav-ic" aria-hidden="true">🖥️</span><span id="cpt">Camera</span></div>
    <div class="pill" id="spill" title="Trạng thái tư thế"><div class="bk"></div><span id="spt">Đang tải...</span></div>
    <div class="pill" id="mpill" title="Chế độ giám sát"><span id="mpt">--</span></div>
    <div id="clk">--:--:--</div>
    <div class="nav-more">
      <button type="button" class="nav-gear" id="navMenuBtn" aria-label="Mở menu cài đặt" aria-haspopup="true" aria-expanded="false" aria-controls="navMenu">⚙️</button>
      <div class="nav-menu" id="navMenu" hidden>
        <div class="nav-menu-sec" id="navMenuStatus"></div><div class="nav-menu-h">Thiết bị &amp; giọng nói</div>
        <div class="pill" id="apill" title="Cảm biến ESP32"><span aria-hidden="true">🔌</span><span id="apt">ESP32</span></div>
        <div class="pill" id="mathpill" role="button" tabindex="0" onclick="toggleReadMath()" title="Cách đọc công thức khi trả lời bằng giọng nói"><span aria-hidden="true">∑</span><span id="mathpt">Công thức: đọc ngắn</span></div>
        <button type="button" id="voice-badge" onclick="toggleVoiceBadge()" title="Bật/tắt lời nhắc tư thế bằng giọng nói">🔊 <span id="vbadge-t">Voice ON</span></button>
        <button type="button" id="ard-reset" onclick="resetArduino()" title="Đặt lại cảm biến ESP32">🔄 Đặt lại ESP32</button>
        <div class="pill" id="devpill" role="button" tabindex="0" onclick="openDevicePanel()" title="Máy này: mã cho ESP32, chia sẻ cho người khác xem" style="display:none"><span aria-hidden="true">🖥️</span><span id="devpt">--</span></div>
        <div class="nav-menu-h">Tài khoản &amp; ứng dụng</div>
        <button type="button" class="nav-item" id="acctBtn" onclick="openDevicePanel()"><span aria-hidden="true">👤</span><span id="acctName">Tài khoản</span></button>
        <button type="button" class="nav-item" id="installBtn" onclick="pgInstall()" hidden><span aria-hidden="true">📲</span><span>Cài ứng dụng lên máy</span></button>
        <button type="button" class="nav-item" onclick="logoutDevice()"><span aria-hidden="true">🚪</span><span id="logoutTx">Đăng xuất</span></button>
      </div>
    </div>
  </div>
</nav>
<div id="modeAsk" role="dialog" aria-modal="true" aria-labelledby="maH" hidden>
  <div class="ma-box">
    <h2 id="maH">Bạn muốn dùng chế độ nào?</h2>
    <p>Đổi lại lúc nào cũng được, ngay đầu trang.</p>
    <div class="ma-grid">
      <button type="button" class="mode-card"  data-mode="hardware" onclick="pgSetMode('hardware')">
      <span class="mode-ic" aria-hidden="true">📟</span><span><b>Chế độ 1 · Phần cứng</b><small>Chỉ ESP32 và cảm biến, cắm pin dự phòng. Không dùng camera, tự bíp nhắc kể cả khi không có mạng.</small></span></button>
      <button type="button" class="mode-card"  data-mode="software" onclick="pgSetMode('software')">
      <span class="mode-ic" aria-hidden="true">🎥</span><span><b>Chế độ 2 · Phần mềm</b><small>Camera và AI trên máy này. Phân tích từng góc khớp, mô hình 3D, nhắc bằng giọng nói.</small></span></button>
    </div>
  </div>
</div>
<div id="ttsBanner" role="status" aria-live="polite" hidden onclick="_ttsUnlock()">
  <span aria-hidden="true">🔊</span><span id="ttsBannerText">Chạm vào trang một lần để bật giọng nhắc tư thế</span>
</div>
<div id="hero">
  <div id="vbg"></div>
  <div class="hero-in">
    <div class="h-title">BẢO VỆ TƯ THẾ VỚI AI</div>
    <div class="h-sts">
      <div class="m-sw"><div class="hsi-n" id="h-fr">0</div><div class="hsi-l">KHUNG HÌNH</div></div>
      <div><div class="hsi-n" id="h-al">0</div><div class="hsi-l">CẢNH BÁO</div></div>
      <div><div class="hsi-n" id="h-sc">100</div><div class="hsi-l">ĐIỂM</div></div>
    </div>
  </div>
</div>
<div class="wrap">
  <div id="viewBanner" role="status">👁 <span id="viewBannerTx">Bạn đang xem bằng link chia sẻ — chỉ xem, không điều khiển được máy.</span></div>
  <div class="modebar" id="modeBar" role="radiogroup" aria-label="Chế độ hoạt động">
    <button type="button" class="mode-card" role="radio" id="modeBtnHw" aria-checked="false" tabindex="-1" data-mode="hardware" onclick="pgSetMode('hardware')">
      <span class="mode-ic" aria-hidden="true">📟</span><span><b>Chế độ 1 · Phần cứng</b><small>ESP32 + cảm biến, chạy pin dự phòng</small></span></button>
    <button type="button" class="mode-card" role="radio" id="modeBtnSw" aria-checked="false" tabindex="0" data-mode="software" onclick="pgSetMode('software')">
      <span class="mode-ic" aria-hidden="true">🎥</span><span><b>Chế độ 2 · Phần mềm</b><small>Camera + AI trên trình duyệt</small></span></button>
  </div>
  <div class="tabbar" id="tabbar" role="tablist" aria-label="Các phần của dashboard">
    <button class="tab" role="tab" id="tab-live" data-tab="live" aria-controls="pane-live" aria-selected="true" tabindex="0" title="Camera trực tiếp + mô hình 3D để đối chiếu"><span class="tab-ic" aria-hidden="true">🎥</span><span>Giám sát<span class="tab-tx-long"></span></span></button>
    <button class="tab" role="tab" id="tab-report" data-tab="report" aria-controls="pane-report" aria-selected="false" tabindex="-1" title="Biểu đồ tư thế, xuất Excel"><span class="tab-ic" aria-hidden="true">📊</span><span>Báo cáo<span class="tab-tx-long"> &amp; đồ thị</span></span></button>
    <button class="tab" role="tab" id="tab-timer" data-tab="timer" aria-controls="pane-timer" aria-selected="false" tabindex="-1" title="Hẹn giờ làm việc, nhắc nghỉ"><span class="tab-ic" aria-hidden="true">⏱️</span><span>Hẹn giờ<span class="tab-tx-long"></span></span></button>
    <button class="tab" role="tab" id="tab-settings" data-tab="settings" aria-controls="pane-settings" aria-selected="false" tabindex="-1" title="Ngưỡng góc khớp và thời gian cảnh báo"><span class="tab-ic" aria-hidden="true">⚙️</span><span>Cài đặt<span class="tab-tx-long"></span></span></button>
  </div>
  <section class="tab-pane" id="pane-live" role="tabpanel" aria-labelledby="tab-live">
    <div class="m-hw" id="hwView">
    <div class="g2 g2-eq live-row">
<div class="card">
        <div class="ch"><span class="cht">📟 CẢM BIẾN TRỰC TIẾP</span><span class="chs" id="ard-p">Chưa kết nối</span></div>
        <div class="hw-scene">
          <svg viewBox="0 0 560 222" role="img" aria-label="Khoảng cách từ cảm biến tới người ngồi">
            <rect x="60" y="176" width="54" height="12" rx="3" fill="#ff4d6d" opacity=".75"/>
            <rect x="116" y="176" width="41" height="12" rx="3" fill="#ffb347" opacity=".75"/>
            <rect x="159" y="176" width="36" height="12" rx="3" fill="#00ff88" opacity=".85"/>
            <rect x="197" y="176" width="79" height="12" rx="3" fill="#ffb347" opacity=".75"/>
            <rect x="278" y="176" width="214" height="12" rx="3" fill="#ff4d6d" opacity=".75"/>
            <text x="114" y="208" text-anchor="middle">10</text><text x="157" y="208" text-anchor="middle">18</text>
            <text x="197" y="208" text-anchor="middle">25</text><text x="276" y="208" text-anchor="middle">40</text>
            <text x="492" y="208" text-anchor="middle">80 cm</text>
            <rect x="16" y="92" width="30" height="44" rx="7" fill="#0a1830" stroke="#00e5ff"/>
            <circle cx="46" cy="105" r="6" fill="#071122" stroke="#00e5ff"/><circle cx="46" cy="123" r="6" fill="#071122" stroke="#00e5ff"/>
            <line id="hwBeam" x1="56" x2="280" y1="114" y2="114" stroke="#00e5ff" stroke-width="2" stroke-dasharray="5 6"/>
            <g id="hwFig" class="hw-fig ghost"><circle cx="0" cy="58" r="20"/><path d="M-19 168V108a19 19 0 0 1 38 0v60z"/></g>
            <text id="hwCm" x="280" y="102" text-anchor="middle">Chưa có tín hiệu</text>
          </svg>
        </div>
        <div class="hw-leg"><span><i style="background:var(--c2)"></i>Chuẩn 18–25 cm</span><span><i style="background:var(--c4)"></i>Tạm được</span><span><i style="background:var(--c3)"></i>Quá gần / quá xa</span></div>
        <div class="hw-ir"><span id="hwIrL"><i></i>Cảm biến trái</span><span id="hwIrR"><i></i>Cảm biến phải</span></div>
        <div class="hw-info"><div><b>🔋 Pin dự phòng</b>Cắm USB, cảm biến lấy 3,3V</div><div><b>📷 Camera: tắt</b>Cảm biến không bật camera</div></div>
      </div>
<div class="card">
        <div class="ch"><span class="cht">🧍 TƯ THẾ HIỆN TẠI</span></div>
        <div class="ab ab-warn" id="hwAb"><div class="ab-ic" id="hwAbIc">📡</div><div><div class="ab-t" id="hwAbT">Chưa có tín hiệu từ ESP32</div><div class="ab-s" id="hwAbS"></div></div></div>
        <div class="hw-hold">
          <div class="hw-hold-h"><span>Ngồi sai liên tục</span><b id="hwHoldL">0 giây</b></div>
          <div class="hw-track"><i id="hwHold"></i><span id="hwTick"></span></div>
          <div class="hw-hold-f"><span id="hwAt">5 s: chú ý</span><span id="hwAl">15 s: cảnh báo</span></div>
        </div>
        <div class="sns" style="padding-top:0">
          <div class="snc"><div class="snn" id="sn-d" style="color:var(--c1)">--</div><div class="snl">KHOẢNG CÁCH (CM)</div></div>
          <div class="snc"><div class="snn" id="sn-s" style="color:var(--c2)">--</div><div class="snl">ĐIỂM</div></div>
          <div class="snc"><div class="snn" id="sn-st" style="font-size:15px">--</div><div class="snl">TRẠNG THÁI</div></div>
          <div class="snc"><div class="snn" id="sn-ir" style="color:var(--c4);font-size:13px">-- | --</div><div class="snl">IR TRÁI | PHẢI</div></div>
        </div>
        <div class="hw-guide" id="hwGuide"><b>Cách bật chế độ 1</b>
          <ol><li>Cắm pin dự phòng vào cổng USB của ESP32, nghe một tiếng bíp là đã chạy.</li>
          <li>Muốn xem số liệu ở đây: trong <code>secrets.h</code> đặt <code>SECRET_DEVICE_ID</code> = <code id="hwId">--</code>.</li></ol></div>
      </div>
    </div>
    </div>
    <div class="g2 g2-eq live-pair m-sw">
<div class="card">
        <div class="ch"><span class="cht">📷 VIDEO STREAM</span><span class="chs" id="fps-l">-- fps</span></div>
        <div class="cam-w">
          <img src="/static/standby.jpg" data-stream="/video_feed" id="vf" alt="Camera" decoding="async">
          <video id="bcv" playsinline muted aria-label="Camera của máy này"></video>
          <canvas id="bcc" aria-hidden="true"></canvas>
          <div id="bcmsg" class="bcmsg" role="status" style="display:none"></div>
          <div class="cam-ov">
            <div class="tag tag-g"><div class="bk"></div>LIVE · 720p · 30fps</div>
            <div class="tag tag-b" id="ov-sc">SCORE: --</div>
          </div>
          <div class="cam-ovr">
            <div class="tag tag-d" id="ov-dur">DUR: 0s</div>
          </div>
        </div>
        <div class="ab ab-ok" id="ab">
          <div class="ab-ic">✅</div>
          <div><div class="ab-t" id="abt" style="color:var(--c2)">Tư thế tốt</div><div class="ab-s" id="abs">Không phát hiện lỗi tư thế</div></div>
        </div>
        <div class="ctr">
          <button class="btn-on" id="btnCamOn" onclick="camCtrl('on')">▶ Bật camera</button>
          <button class="btn-off" id="btnCamOff" onclick="camCtrl('off')">■ Tắt camera</button>
        </div>
      </div>
<div class="card">
      <div class="ch"><span class="cht">🧍 MÔ HÌNH NGƯỜI NGỒI 3D</span><span class="chs">↻ KÉO ĐỂ XOAY</span></div>
      <div style="padding:12px">
        <div id="th-w" role="group" aria-label="Mô hình 3D người ngồi theo tư thế thời gian thực">
          <svg class="th-lines" id="th-lines" aria-hidden="true"></svg>
          <div class="th-co ok" id="co-hd"><span class="th-co-l">Nghiêng đầu</span><b class="th-co-v">--</b></div>
          <div class="th-co ok" id="co-sh"><span class="th-co-l">Lệch vai</span><b class="th-co-v">--</b></div>
          <div class="th-co ok" id="co-el"><span class="th-co-l">Khuỷu T · P</span><b class="th-co-v">-- · --</b></div>
          <div class="th-co ok" id="co-hp"><span class="th-co-l">Lệch hông</span><b class="th-co-v">--</b></div>
          <div class="th-co ok" id="co-nk"><span class="th-co-l">Cổ / gù</span><b class="th-co-v">--</b></div>
          <div class="th-co ok" id="co-tr"><span class="th-co-l">Nghiêng thân</span><b class="th-co-v">--</b></div>
          <div class="th-co ok" id="co-sc"><span class="th-co-l">Điểm tư thế</span><b class="th-co-v">100</b></div>
          <div class="th-hint">↻ Kéo để xoay</div>
        </div>
        <div class="th-legend">
          <span><i style="background:var(--c1);color:var(--c1)"></i>Tốt</span>
          <span><i style="background:var(--c4);color:var(--c4)"></i>Cần chú ý</span>
          <span><i style="background:var(--c3);color:var(--c3)"></i>Sai tư thế</span>
          <span>16 khớp phát sáng · khớp lỗi hiện đỏ khi điểm dưới 80</span>
        </div>
      </div>
    </div>
    </div>
    <div class="g2 g2-eq live-row m-sw">
<div class="card">
        <div class="ch"><span class="cht">🏆 POSTURE SCORE</span></div>
        <div class="sr-w">
          <div class="sr">
            <svg width="96" height="96" viewBox="0 0 96 96">
              <circle cx="48" cy="48" r="40" fill="none" stroke="var(--bd2)" stroke-width="7"/>
              <circle cx="48" cy="48" r="40" fill="none" stroke="var(--c2)" stroke-width="7" stroke-linecap="round" stroke-dasharray="251" stroke-dashoffset="0" id="src"/>
            </svg>
            <div class="sr-num"><div class="sr-n" id="srn" style="color:var(--c2)">100</div><div class="sr-l">/ 100</div></div>
          </div>
          <div class="sr-sub" id="srsub">TƯ THẾ TỐT ✓</div>
        </div>
      </div>
<div class="card">
        <div class="ch"><span class="cht">📊 THỐNG KÊ</span></div>
        <div class="sg">
          <div class="sc2"><div class="sn" id="st-fr">0</div><div class="sl">Frames xử lý</div></div>
          <div class="sc2"><div class="sn" id="st-bd">0</div><div class="sl">Frames sai</div></div>
          <div class="sc2"><div class="sn" id="st-al">0</div><div class="sl">Cảnh báo</div></div>
          <div class="sc2"><div class="sn" id="st-du" style="color:var(--c3)">0s</div><div class="sl">Sai liên tục</div></div>
        </div>
      </div>
    </div>
<div class="card m-sw">
    <div class="ch"><span class="cht">📐 7 CHỈ SỐ PHÂN TÍCH GÓC KHỚP</span><span class="chs" id="mc-st">--</span></div>
    <div class="g4" style="padding:12px">
      <div class="mc" data-tilt data-tilt-max="12" data-tilt-speed="400" data-tilt-glare="true" data-tilt-max-glare="0.08">
        <div class="mc-ic">🗣</div><div class="mc-lb">NGHIÊNG ĐẦU</div>
        <div class="mc-v mv-ok" id="m-hd">0.0°</div><div class="mc-bar"><div class="mc-fill" id="mb-hd"></div></div>
      </div>
      <div class="mc" data-tilt data-tilt-max="12" data-tilt-speed="400" data-tilt-glare="true" data-tilt-max-glare="0.08">
        <div class="mc-ic">🦴</div><div class="mc-lb">GÙ LƯNG / CỔ</div>
        <div class="mc-v mv-ok" id="m-nk">0.0°</div><div class="mc-bar"><div class="mc-fill" id="mb-nk"></div></div>
      </div>
      <div class="mc" data-tilt data-tilt-max="12" data-tilt-speed="400" data-tilt-glare="true" data-tilt-max-glare="0.08">
        <div class="mc-ic">🤷</div><div class="mc-lb">LỆCH VAI</div>
        <div class="mc-v mv-ok" id="m-sh">0.0°</div><div class="mc-bar"><div class="mc-fill" id="mb-sh"></div></div>
      </div>
      <div class="mc" data-tilt data-tilt-max="12" data-tilt-speed="400" data-tilt-glare="true" data-tilt-max-glare="0.08">
        <div class="mc-ic">🧍</div><div class="mc-lb">NGHIÊNG THÂN</div>
        <div class="mc-v mv-ok" id="m-tr">0.0°</div><div class="mc-bar"><div class="mc-fill" id="mb-tr"></div></div>
      </div>
      <div class="mc" data-tilt data-tilt-max="12" data-tilt-speed="400" data-tilt-glare="true" data-tilt-max-glare="0.08">
        <div class="mc-ic">🦵</div><div class="mc-lb">NGHIÊNG HÔNG</div>
        <div class="mc-v mv-ok" id="m-hp">0.0°</div><div class="mc-bar"><div class="mc-fill" id="mb-hp"></div></div>
      </div>
      <div class="mc" data-tilt data-tilt-max="12" data-tilt-speed="400" data-tilt-glare="true" data-tilt-max-glare="0.08">
        <div class="mc-ic">💪</div><div class="mc-lb">KHUỶU TRÁI</div>
        <div class="mc-v mv-ok" id="m-el">0.0°</div><div class="mc-bar"><div class="mc-fill" id="mb-el"></div></div>
      </div>
      <div class="mc" data-tilt data-tilt-max="12" data-tilt-speed="400" data-tilt-glare="true" data-tilt-max-glare="0.08">
        <div class="mc-ic">💪</div><div class="mc-lb">KHUỶU PHẢI</div>
        <div class="mc-v mv-ok" id="m-er">0.0°</div><div class="mc-bar"><div class="mc-fill" id="mb-er"></div></div>
      </div>
      <div class="mc" data-tilt data-tilt-max="12" data-tilt-speed="400" style="border-color:rgba(0,229,255,.18)">
        <div class="mc-ic">⭐</div><div class="mc-lb">POSTURE SCORE</div>
        <div class="mc-v" id="m-sc" style="color:var(--c1)">100</div>
        <div class="mc-bar"><div class="mc-fill" id="mb-sc" style="width:100%;background:var(--c2)"></div></div>
      </div>
    </div>
  </div>
<div class="card">
        <div class="ch"><span class="cht">📋 LỊCH SỬ CẢNH BÁO</span><span class="chs" id="h-cnt">0 cảnh báo</span></div>
        <div class="hist" id="hist"><div style="text-align:center;padding:18px;color:var(--txf);font:12px/1 var(--mono)">Chưa có cảnh báo...</div></div>
      </div>
  </section>
  <section class="tab-pane" id="pane-report" role="tabpanel" aria-labelledby="tab-report" hidden>
<div class="card" id="wr-card">
        <div class="ch"><span class="cht">📊 BÁO CÁO TƯ THẾ</span></div>
        <div class="wr-body">
          <div class="wr-bar">
            <a class="wr-btn" id="wr-xlsx" href="/api/reports/weekly/export?week=current" download title="Tải file Excel: bảng theo ngày + biểu đồ + báo cáo">📊 Xuất Excel</a>
          </div>
          <div class="wr-stats" id="wr-stats"></div>
          <div class="wr-charts" id="wr-charts">
            <figure class="wr-fig">
              <figcaption><span>Thời gian ngồi mỗi ngày (phút)</span>
                <span class="wr-leg"><i class="wr-sw wr-sw1"></i>Ngồi đúng<i class="wr-sw wr-sw2"></i>Ngồi sai</span></figcaption>
              <svg id="wr-c1" viewBox="0 0 560 180" role="img" aria-label="Biểu đồ cột chồng thời gian ngồi đúng và ngồi sai theo ngày"></svg>
            </figure>
            <figure class="wr-fig">
              <figcaption><span>Điểm tư thế trung bình (0–100)</span></figcaption>
              <svg id="wr-c2" viewBox="0 0 560 150" role="img" aria-label="Biểu đồ đường điểm tư thế trung bình theo ngày"></svg>
            </figure>
            <figure class="wr-fig">
              <figcaption><span>Phân tích lỗi tư thế — số lần bị nhắc</span></figcaption>
              <svg id="wr-c3" viewBox="0 0 560 60" role="img" aria-label="Biểu đồ thanh ngang số lần bị nhắc theo từng lỗi tư thế"></svg>
            </figure>
            <div class="wr-empty" id="wr-empty" hidden>Chưa có dữ liệu ngồi học — bật camera hoặc ESP32, biểu đồ sẽ tự điền.</div>
            <details class="wr-table"><summary>Xem bảng số liệu</summary><table id="wr-tbl"></table></details>
            <div class="wr-tip" id="wr-tip" role="status" hidden></div>
          </div>
        </div>
      </div>
  </section>
  <section class="tab-pane" id="pane-timer" role="tabpanel" aria-labelledby="tab-timer" hidden>
<div class="card">
        <div class="ch"><span class="cht">⏱️ HẸN GIỜ LÀM VIỆC</span></div>
        <div class="timer-input-group">
          <div style="display:flex;align-items:center;gap:4px;">
            <input type="number" id="timer-hours" value="0" min="0" max="24" style="width:60px;padding:6px 8px;border-radius:6px;border:1px solid var(--bd);background:var(--bg3);color:var(--tx);font:600 14px/1 var(--mono);text-align:center;">
            <span style="color:var(--txm);font:12px/1 var(--mono);">giờ</span>
          </div>
          <div style="display:flex;align-items:center;gap:4px;">
            <input type="number" id="timer-minutes-input" value="45" min="0" max="59" style="width:60px;padding:6px 8px;border-radius:6px;border:1px solid var(--bd);background:var(--bg3);color:var(--tx);font:600 14px/1 var(--mono);text-align:center;">
            <span style="color:var(--txm);font:12px/1 var(--mono);">phút</span>
          </div>
          <button class="btn-timer-start" onclick="startTimer()">▶ Bắt đầu</button>
          <button class="btn-timer-stop" onclick="stopTimer()">⏹ Dừng</button>
        </div>
        <div class="timer-display" id="timer-display">--:--</div>
        <div class="timer-state" id="timer-state" role="status" hidden></div>
      </div>
<div class="card" id="ssCard">
        <div class="ch"><span class="cht">📋 KẾT QUẢ PHIÊN HỌC</span><span class="chs" id="ss-when">Chưa có phiên nào</span></div>
        <div class="wr-body">
          <div class="ss-tiles">
            <div class="ss-t"><span>Thời gian học</span><b id="ss-time">--</b></div>
            <div class="ss-t"><span>Số lần cảnh báo</span><b id="ss-alerts">--</b></div>
            <div class="ss-t"><span>Tư thế cần cải thiện nhiều nhất</span><b id="ss-top">--</b></div>
            <div class="ss-t"><span>Thời gian tư thế cần chú ý</span><b id="ss-att">--</b></div>
          </div>
          <div class="ss-trend" id="ss-trend"></div>
          <div class="wr-charts">
            <figure class="wr-fig"><figcaption><span>Điểm tư thế theo phút (0–100)</span></figcaption>
              <svg id="ss-c1" viewBox="0 0 480 220" role="img" aria-label="Điểm tư thế theo từng phút của phiên học"></svg></figure>
            <figure class="wr-fig"><figcaption><span>Các phiên gần đây (phút)</span>
              <span class="wr-leg"><i class="wr-sw wr-sw1"></i>Tốt<i class="wr-sw wr-sw2"></i>Cần chú ý</span></figcaption>
              <svg id="ss-c2" viewBox="0 0 480 220" role="img" aria-label="Thời gian học và thời gian tư thế cần chú ý của các phiên gần đây"></svg></figure>
          </div>
          <div class="wr-bar"><button type="button" class="wr-btn" id="ss-png" onclick="pgSessionPng()" disabled>🖼️ Tải ảnh đồ thị</button>
            <a class="wr-btn" href="/api/reports/weekly/export?week=current" download>📊 Xuất Excel</a></div>
        </div>
      </div>
<div class="card" id="frCard">
        <div class="ch"><span class="cht">🚩 GHI LẠI CẢNH BÁO SAI</span></div>
        <div class="wr-body">
          <div class="fr-p">Hệ thống nhắc nhầm? Bấm vào cảnh báo tương ứng để ghi lại. Các tình huống đã ghi nằm trong file Excel.</div>
          <div id="fr-alerts"></div>
          <div class="fr-add"><input id="fr-text" maxlength="300" aria-label="Mô tả tình huống khác" placeholder="Tình huống khác, vd: ngồi gù mà không được nhắc"><button type="button" class="wr-btn" onclick="pgReportFalse()">Ghi lại</button></div>
          <div id="fr-list"></div>
        </div>
      </div>
  </section>
  <section class="tab-pane" id="pane-settings" role="tabpanel" aria-labelledby="tab-settings" hidden>
<div class="card">
      <div class="ch"><span class="cht">⚙️ CÀI ĐẶT NGƯỠNG</span></div>
      <div class="set-g">
        <div class="m-sw">
          <div class="sg-ttl">— ĐẦU & CỔ —</div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Nghiêng đầu tối đa</span><span class="sl-v" id="v-hd">10°</span></div><input type="range" id="sl-hd" min="5" max="45" value="10" oninput="document.getElementById('v-hd').textContent=this.value+'°'"></div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Gù lưng / cong cổ</span><span class="sl-v" id="v-hn">25°</span></div><input type="range" id="sl-hn" min="5" max="60" value="25" oninput="document.getElementById('v-hn').textContent=this.value+'°'"></div>
          <div class="sg-ttl" style="margin-top:13px">— VAI & THÂN —</div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Lệch vai tối đa</span><span class="sl-v" id="v-sh">8°</span></div><input type="range" id="sl-sh" min="3" max="40" value="8" oninput="document.getElementById('v-sh').textContent=this.value+'°'"></div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Nghiêng thân</span><span class="sl-v" id="v-tr">10°</span></div><input type="range" id="sl-tr" min="5" max="45" value="10" oninput="document.getElementById('v-tr').textContent=this.value+'°'"></div>
        </div>
        <div>
          <div class="m-sw"><div class="sg-ttl">— HÔNG & TAY —</div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Lệch hông</span><span class="sl-v" id="v-hp">10°</span></div><input type="range" id="sl-hp" min="3" max="30" value="10" oninput="document.getElementById('v-hp').textContent=this.value+'°'"></div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Khuỷu tay duỗi</span><span class="sl-v" id="v-el">145°</span></div><input type="range" id="sl-el" min="100" max="175" value="145" oninput="document.getElementById('v-el').textContent=this.value+'°'"></div>
          <div class="sg-ttl" style="margin-top:13px">— THỜI GIAN —</div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Xác nhận sai (s)</span><span class="sl-v" id="v-du">15s</span></div><input type="range" id="sl-du" min="1" max="60" value="15" oninput="document.getElementById('v-du').textContent=this.value+'s'"></div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Cooldown cảnh báo (s)</span><span class="sl-v" id="v-cd">10s</span></div><input type="range" id="sl-cd" min="3" max="120" value="10" oninput="document.getElementById('v-cd').textContent=this.value+'s'"></div>
          <div class="sg-ttl" style="margin-top:13px">— CẢNH BÁO THEO ĐIỂM —</div></div>
          <div class="m-hw fr-p" style="margin-bottom:10px">Áp dụng cho trang web và báo cáo. ESP32 tự bíp theo mốc cố định 5 giây và 15 giây.</div>
          <div class="sl-row m-sw"><div class="sl-hd"><span class="sl-lb">Ngưỡng cảnh báo (điểm)</span><span class="sl-v" id="v-as">80</span></div><input type="range" id="sl-as" min="50" max="95" value="80" oninput="document.getElementById('v-as').textContent=this.value"></div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Cần chú ý sau (giây)</span><span class="sl-v" id="v-at">5s</span></div><input type="range" id="sl-at" min="1" max="30" step="0.5" value="5" oninput="document.getElementById('v-at').textContent=this.value+'s'"></div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Cảnh báo sau (giây)</span><span class="sl-v" id="v-ah">15s</span></div><input type="range" id="sl-ah" min="1" max="60" step="0.5" value="15" oninput="document.getElementById('v-ah').textContent=this.value+'s'"></div>
          <label class="sl-row m-sw" style="display:flex;align-items:center;gap:8px;font:12px/1.3 var(--mono);color:var(--txm);cursor:pointer"><input type="checkbox" id="sl-am" checked style="width:18px;height:18px;accent-color:var(--c1)"> Nhắc bằng giọng nói khi ngồi sai</label>
          <button class="btn-sv" onclick="saveSettings()">💾 Lưu Tất Cả Ngưỡng</button>
        </div>
      </div>
    </div>
  </section>
</div>
<footer>
  <span>© 2026 Bảo Vệ Dáng Ngồi AI · 2 Chế Độ</span>
  <span id="ft-st">Chờ bật camera...</span>
  <span>Made with ❤️ &amp; AI</span>
</footer>

<!-- ═══════════ BONG BÓNG CHAT NỔI (Messenger-style) ═══════════ -->
<!-- ═══════════ HIỆU ỨNG QUÉT TOÀN MÀN HÌNH KHI AI "XUẤT HIỆN" ═══════════ -->
<div id="aiWakeOverlay">
  <div class="ai-wake-sweep"></div>
  <div class="ai-wake-glow"></div>
</div>

<div id="chatBubbleWrap">
  <div id="chatPanel">
    <div class="ch chat-panel-hd">
      <span class="cht"><span class="chat-hd-ic">🤖</span>TRỢ LÝ AI <span id="chatProvider">(Groq)</span></span>
      <span style="display:flex;align-items:center;gap:8px">
        <a id="dtOpen" class="dt-open" hidden target="_blank" rel="noopener noreferrer"
           title="Mở gia sư DeepTutor đầy đủ: tài liệu của bạn, quiz, lộ trình học, giải bài từng bước">📚 Gia sư</a>
        <span class="chs"><span class="chat-status-dot"></span><span id="chat-status">Sẵn sàng</span></span>
        <span id="chatPanelClose" onclick="toggleChatPanel()" title="Đóng">✕</span>
      </span>
    </div>
    <div style="display:flex;gap:6px;padding:8px 12px 0;flex-wrap:wrap">
      <div class="lg-navbar lg-navbar-sm" id="ttsMuteSwitcher" title="Bật/tắt giọng đọc câu trả lời">
        <div class="lg-pill"></div>
        <button class="lg-nav-btn active" id="ttsBtnOn" onclick="setTtsMuteSwitch('on')">🔊<span>Bật</span></button>
        <button class="lg-nav-btn" id="ttsBtnOff" onclick="setTtsMuteSwitch('off')">🔇<span>Tắt</span></button>
      </div>
      <div class="lg-navbar lg-navbar-sm" id="voiceModeSwitcher" title="Song ngữ: tự chuyển giọng Anh/Việt theo từ. Một giọng: đọc toàn bộ bằng giọng Việt">
        <div class="lg-pill"></div>
        <button class="lg-nav-btn active" id="vmBtnBi" onclick="setVoiceModeSwitch('bi')">🌐<span>Song ngữ</span></button>
        <button class="lg-nav-btn" id="vmBtnMono" onclick="setVoiceModeSwitch('mono')">🎙️<span>Một giọng</span></button>
      </div>
    </div>
    <div id="chat-log" style="flex:1;overflow-y:auto;padding:12px;display:flex;flex-direction:column;gap:10px;">
      <div class="chat-row">
        <div class="chat-av chat-av-bot">🤖</div>
        <div class="chat-bcol">
          <div class="chat-bubble chat-bubble-bot">Xin chào! Mình là trợ lý AI của PostureGuard. Bạn có thể hỏi về tư thế hiện tại hoặc bất cứ điều gì khác. Cứ nói "Xin chào" bất cứ lúc nào — mình luôn lắng nghe và sẽ tự xuất hiện để trò chuyện! Gõ "không cần đọc" nếu muốn tắt giọng đọc. 🎙️</div>
          <span class="chat-time" id="chat-t0"></span>
        </div>
      </div>
    </div>
    <div class="chat-chips">
      <div class="chat-chip" onclick="askChip(this)">📊 Tư thế của tôi thế nào?</div>
      <div class="chat-chip" onclick="askChip(this)">💡 Mẹo ngồi đúng tư thế</div>
      <div class="chat-chip" onclick="askChip(this)">⏰ Khi nào nên nghỉ giải lao?</div>
      <div class="chat-chip" id="tutorChip" onclick="cycleTutorMode()" title="Tự động: câu hỏi học tập sẽ do gia sư trả lời">🎓 Gia sư: Tự động</div>
      <div class="chat-chip" onclick="startQuiz()" title="Gõ chủ đề vào ô chat rồi bấm, hoặc bấm để ôn chủ đề vừa học">📝 Ôn tập trắc nghiệm</div>
    </div>
    <div class="chat-img-preview-wrap" id="chat-img-preview-wrap">
      <img id="chat-img-preview" src="" alt="preview">
      <span style="font:11px/1 var(--mono);color:var(--txm)">Ảnh đính kèm</span>
      <span class="chat-img-preview-remove" onclick="removePendingImage()">✕ Bỏ ảnh</span>
    </div>
    <div class="chat-input-wrap">
      <button id="chat-mic-btn" class="chat-mic-btn" onclick="toggleMic()" title="Chạm để nói bằng giọng nói (AI Whisper)">🎤</button>
      <button id="chat-img-btn" class="chat-img-btn" onclick="document.getElementById('chat-image-input').click()" title="Gửi hình ảnh">🖼️</button>
      <input id="chat-image-input" type="file" accept="image/*" style="display:none" onchange="onChatImageSelected(event)">
      <input id="chat-input" class="chat-text-input" type="text" placeholder="Nhập câu hỏi hoặc bấm mic..."
        onkeydown="if(event.key==='Enter')sendChat();">
      <button class="chat-send-btn" onclick="sendChat()">Gửi ➤</button>
    </div>
  </div>

  <button id="chatBubble" onclick="toggleChatPanel()" aria-label="Mở trợ lý AI">
    <span id="chatBubbleIcon">🤖</span>
    <span id="chatUnreadBadge" class="chat-unread-badge" style="display:none">0</span>
  </button>
</div>

<script src="/static/js/pgmode.js"></script>
<script>
/* ── PRELOADER ─────────────────────────────────────────────── */
(function(){
  var pf=document.getElementById('pf'), p=0;
  var iv=setInterval(function(){
    p+=Math.random()*15; if(p>92)p=92;
    if(pf)pf.style.width=p+'%';
  },60);
  function done(){
    clearInterval(iv);
    if(pf)pf.style.width='100%';
    setTimeout(function(){
      var el=document.getElementById('pre');
      if(!el)return;
      boot();                                  // chạy ngay, không đợi hiệu ứng mờ dần
      el.style.transition='opacity .22s';
      el.style.opacity='0';
      el.style.pointerEvents='none';
      setTimeout(function(){ el.style.display='none'; }, 240);
    },60);
  }
  // Không đợi window.load: luồng MJPEG/phông chữ có thể giữ trang "đang tải" mãi (Firefox, webview)
  var fired=false; function once(){ if(!fired){ fired=true; done(); } }
  if(document.readyState==='complete') once();
  else{
    window.addEventListener('load', once);
    var arm=function(){ setTimeout(once, 60); };
    if(document.readyState==='loading') document.addEventListener('DOMContentLoaded', arm); else arm();
  }
})();

/* ── THANH ĐIỀU HƯỚNG: nút ⚙️ mở menu gọn (đóng khi bấm ra ngoài / Esc, đi bằng phím mũi tên) ── */
function initNavMenu(){
  var btn = document.getElementById('navMenuBtn'), menu = document.getElementById('navMenu');
  if(!btn || !menu || btn._pgInit) return;
  btn._pgInit = true;
  function items(){
    return Array.prototype.filter.call(menu.querySelectorAll('button,[role="button"]'),
      function(el){ return el.offsetParent !== null; });
  }
  function open(){
    menu.hidden = false; btn.setAttribute('aria-expanded', 'true');
    var it = items(); if(it[0]) it[0].focus();
  }
  function close(focusBtn){
    if(menu.hidden) return;
    menu.hidden = true; btn.setAttribute('aria-expanded', 'false');
    if(focusBtn) btn.focus();
  }
  btn.addEventListener('click', function(e){ e.stopPropagation(); if(menu.hidden) open(); else close(false); });
  document.addEventListener('click', function(e){ if(!menu.hidden && !menu.contains(e.target) && !btn.contains(e.target)) close(false); });
  document.addEventListener('keydown', function(e){ if(e.key === 'Escape' && !menu.hidden){ e.preventDefault(); close(true); } });
  menu.addEventListener('keydown', function(e){
    var it = items(), i = it.indexOf(document.activeElement);
    if(e.key === 'ArrowDown' || e.key === 'ArrowUp'){
      e.preventDefault();
      var n = it.length; if(!n) return;
      it[(i + (e.key === 'ArrowDown' ? 1 : -1) + n) % n].focus();
    }else if((e.key === 'Enter' || e.key === ' ') && e.target.getAttribute('role') === 'button'){
      e.preventDefault(); e.target.click();          // div role=button (Công thức, Máy này) bấm được bằng phím
    }else if(e.key === 'Tab' && ((e.shiftKey && i === 0) || (!e.shiftKey && i === it.length - 1))){
      close(false);
    }
  });
  // ≤768px: chuyển Trạng thái + Mode vào menu (vẫn là CÙNG phần tử, giữ id → setPill vẫn cập nhật)
  var mq = matchMedia('(max-width:768px)'), sec = document.getElementById('navMenuStatus'),
      bar = document.getElementById('navBar'), wp = document.getElementById('clk');
  function place(){
    ['spill', 'mpill'].forEach(function(id){
      var el = document.getElementById(id); if(!el || !sec || !bar || !wp) return;
      if(mq.matches){ if(el.parentNode !== sec) sec.appendChild(el); }
      else if(el.parentNode !== bar) bar.insertBefore(el, wp);
    });
  }
  place();
  if(mq.addEventListener) mq.addEventListener('change', place); else if(mq.addListener) mq.addListener(place);
}
if(document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initNavMenu); else initNavMenu();

/* ── BOOT ──────────────────────────────────────────────────── */
function boot(){
  initNavMenu();
  document.querySelectorAll('nav,#hero .hero-in').forEach(function(el){ el.classList.add('pg-in'); });
  _lazyInitThree();
  _initReadMath();
  initVoice();
  initChatVoice();
  initBounceEffects();
  _updateTtsButtons(); // đồng bộ vị trí ban đầu của các pill trượt giọng đọc
  var t0 = document.getElementById('chat-t0');
  if(t0) t0.textContent = _chatTimeNow();
  startPolling();
  function _tickClk(){
    var el = document.getElementById('clk');
    if(el) el.textContent = new Date().toLocaleTimeString('vi-VN');
  }
  _tickClk();
  setInterval(_tickClk, 1000);

  // Bong bóng chat nổi: hiệu ứng nảy nhẹ để gây chú ý sau khi trang tải xong
  setTimeout(function(){ _bounceChatBubble(); }, 900);
}

/* ── ĐỌC CÔNG THỨC: ngắn (mặc định, giống Siri) / đầy đủ ─────────────────── */
window._readMathEnabled = false;
function _initReadMath(){
  try{ window._readMathEnabled = localStorage.getItem('pg_read_math') === '1'; }catch(e){}
  _syncReadMath();
}
function _syncReadMath(){
  sv('mathpt', window._readMathEnabled ? 'Công thức: đọc đầy đủ' : 'Công thức: đọc ngắn');
  var p = document.getElementById('mathpill');
  if(p) p.className = window._readMathEnabled ? 'pill p-g' : 'pill';
}
function toggleReadMath(){
  window._readMathEnabled = !window._readMathEnabled;
  try{ localStorage.setItem('pg_read_math', window._readMathEnabled ? '1' : '0'); }catch(e){}
  _syncReadMath();
}

/* ── ĐĂNG XUẤT (bản cloud nhiều máy) ─────────────────────────────────────── */
function logoutDevice(){
  var viewer = document.body.classList.contains('pg-viewer');
  if(!confirm(viewer ? 'Thoát chế độ xem trên trình duyệt này?' : 'Đăng xuất khỏi PostureGuard trên trình duyệt này?')) return;
  if(window.PGCam) PGCam.stop();
  fetch('/api/logout',{method:'POST',credentials:'same-origin'})
    .finally(function(){ location.replace('/login'); });
}

/* ── THREE.JS: chỉ tải khi khung 3D sắp vào màn hình ─────────────────────── */
function _lazyInitThree(){
  var wrap = document.getElementById('th-w');
  if(!wrap) return;
  var started = false;
  function load(){
    if(started) return; started = true;
    var s = document.createElement('script');
    s.src = 'https://cdnjs.cloudflare.com/ajax/libs/three.js/r134/three.min.js';
    s.onload = function(){ try{ initThree(); }catch(e){ console.warn('[3D] Lỗi khởi tạo:', e); _threeFallback('Không dựng được mô hình 3D'); } };
    s.onerror = function(){ _threeFallback('Không tải được thư viện 3D'); };
    document.head.appendChild(s);
  }
  function idle(){ if(window.requestIdleCallback) requestIdleCallback(load, {timeout: 1500}); else setTimeout(load, 300); }
  if(!('IntersectionObserver' in window)){ idle(); return; }
  var io = new IntersectionObserver(function(entries){
    if(entries[0].isIntersecting){ io.disconnect(); idle(); }
  }, {rootMargin: '300px'});
  io.observe(wrap);
}

/* ── HIỆU ỨNG NHẤN NÚT (CSS, không cần GSAP) ─────────────────────────────── */
function initBounceEffects(){
  var sel = '.btn-on,.btn-off,.btn-manual,.chat-send-btn,.chat-mic-btn,.chat-img-btn,'
          + '.chat-chip,.pill,.lg-nav-btn,#voice-badge,#ard-reset,.btn-timer-start,.btn-timer-stop,'
          + '.btn-sv,#chatPanelClose,button,.btn';
  
  document.querySelectorAll(sel).forEach(function(el){
    el.style.touchAction = 'manipulation';
    el.style.userSelect = 'none';
    el.style.webkitUserSelect = 'none';

    function pressDown(e){
      el.classList.add('btn-pressed');
      if(navigator.vibrate) try{ navigator.vibrate(22); }catch(err){}
    }

    function pressUp(e){
      el.classList.remove('btn-pressed');
    }

    // Pointer events dùng chung cho chuột và cảm ứng (không đăng ký trùng touch*)
    el.addEventListener('pointerdown', pressDown);
    el.addEventListener('pointerup', pressUp);
    el.addEventListener('pointerleave', pressUp);
    el.addEventListener('pointercancel', pressUp);
  });
}

/* ── MÔ HÌNH 3D: THẺ SỐ LIỆU (chạy cả khi chưa tải / không có WebGL) ──────── */
/* Ngưỡng = đúng ngưỡng báo lỗi của thuật toán (cập nhật từ Cài đặt khi tải trang / khi lưu):
   chạm ngưỡng → đỏ; từ 70% ngưỡng → hổ phách. Điểm dưới warnBelow (mặc định 80) → mọi khớp đang
   hổ phách chuyển ĐỎ và cả mô hình đỏ (trước đây chỉ đỏ khi dưới 60). */
var _TH_THR = {hd:10, nk:25, sh:8, tr:10, hp:10, elMax:145, elMin:60, warnBelow:80};
var _thLast = {m:null, sc:100, sev:{}};
window._pgSetThresholds = function(s){
  if(!s) return;
  var map = {hd:'head_tilt', nk:'hunch_angle', sh:'shoulder_tilt', tr:'trunk_lean', hp:'hip_tilt',
             elMax:'elbow_max', elMin:'elbow_min', warnBelow:'alert_score_threshold'};
  for(var k in map){ var v = parseFloat(s[map[k]]); if(!isNaN(v) && v > 0) _TH_THR[k] = v; }
  if(_thLast.m) window._setPostureMetrics(_thLast.m, _thLast.sc);
};
function _thSev(v, thr){ var p = Math.abs(v) / thr; return p >= 1 ? 'bad' : (p >= 0.7 ? 'warn' : 'ok'); }
function _thElbowSev(a){
  if(a > _TH_THR.elMax || a < _TH_THR.elMin) return 'bad';
  return (a > _TH_THR.elMax - 10 || a < _TH_THR.elMin + 10) ? 'warn' : 'ok';
}
function _thScoreSev(sc){ return sc < _TH_THR.warnBelow ? 'bad' : (sc < _TH_THR.warnBelow + 5 ? 'warn' : 'ok'); }
function _thCard(id, txt, sev){
  var c = document.getElementById(id); if(!c) return;
  var v = c.querySelector('.th-co-v');
  if(v && v.textContent !== txt) v.textContent = txt;
  var cls = 'th-co ' + sev;
  if(c.className !== cls) c.className = cls;
}
/** Cập nhật 7 thẻ callout bằng số liệu THẬT; trả về mức độ từng chỉ số (tô màu khớp 3D). */
function _thCards(m, sc){
  m = m || {};
  function deg(x){ var v = parseFloat(x); return (x == null || isNaN(v)) ? null : Math.abs(v); }
  function one(id, key, v){
    if(v == null){ _thCard(id, '--', 'ok'); return 'ok'; }
    var s = _thSev(v, _TH_THR[key]); _thCard(id, v.toFixed(1) + '°', s); return s;
  }
  var sev = {
    hd: one('co-hd', 'hd', deg(m.head_tilt_deg)),
    nk: one('co-nk', 'nk', deg(m.neck_angle_deg)),
    sh: one('co-sh', 'sh', deg(m.shoulder_tilt_deg)),
    tr: one('co-tr', 'tr', deg(m.trunk_lean_deg)),
    hp: one('co-hp', 'hp', deg(m.hip_tilt_deg))
  };
  var el = deg(m.elbow_angle_l_deg), er = deg(m.elbow_angle_r_deg);
  // 0 = chưa thấy khuỷu tay (không phải góc thật) → không tô màu
  sev.el = (el == null || el < 20) ? 'ok' : _thElbowSev(el);
  sev.er = (er == null || er < 20) ? 'ok' : _thElbowSev(er);
  var s = Math.round(sc == null ? 100 : sc);
  if(s < _TH_THR.warnBelow){                 // điểm dưới ngưỡng cảnh báo → khớp đáng ngờ hiện ĐỎ
    for(var k in sev) if(sev[k] === 'warn') sev[k] = 'bad';
  }
  var worst = (sev.el === 'bad' || sev.er === 'bad') ? 'bad' : ((sev.el === 'warn' || sev.er === 'warn') ? 'warn' : 'ok');
  _thCard('co-el', (el == null ? '--' : Math.round(el) + '°') + ' · ' + (er == null ? '--' : Math.round(er) + '°'), worst);
  if(s < _TH_THR.warnBelow){                 // cập nhật lại màu thẻ đã nâng lên đỏ
    ['hd','nk','sh','tr','hp'].forEach(function(k){
      var c = document.getElementById('co-' + k); if(c && sev[k] === 'bad') c.className = 'th-co bad';
    });
  }
  _thCard('co-sc', String(s), _thScoreSev(s));
  return sev;
}
// API giữ nguyên: initThree() bọc thêm phần điều khiển mô hình khi WebGL sẵn sàng
window._setPostureMetrics = function(m, sc){ _thLast.m = m; _thLast.sc = sc; _thLast.sev = _thCards(m, sc); };
window._set3D = function(sc){ _thLast.sc = sc; _thCard('co-sc', String(Math.round(sc)), _thScoreSev(sc)); };

/** WebGL lỗi / không tải được three.js → hình tĩnh (SVG) thay cho khung trống; thẻ số liệu vẫn chạy. */
function _threeFallback(why){
  var wrap = document.getElementById('th-w');
  if(!wrap || wrap.classList.contains('th-fallback')) return;
  wrap.classList.add('th-fallback'); wrap.classList.remove('th-live');
  var cv = wrap.querySelector('canvas'); if(cv && cv.parentNode) cv.parentNode.removeChild(cv);
  var d = document.createElement('div'); d.className = 'th-fb';
  d.innerHTML = '<svg viewBox="0 0 220 240" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">'
    + '<ellipse cx="112" cy="222" rx="80" ry="9" opacity=".35"/>'
    + '<path d="M60 150h84M64 150l-5-80M102 152v62M72 216h60" opacity=".45"/>'
    + '<circle cx="90" cy="40" r="15"/><path d="M91 55l1 11M92 66c-6 29-4 56 2 80M94 146h52l2 64 18 3M94 74l6 38 36-4"/>'
    + '<g fill="currentColor" stroke="none"><circle cx="92" cy="64" r="3.6"/><circle cx="94" cy="74" r="3.6"/><circle cx="100" cy="112" r="3.6"/>'
    + '<circle cx="136" cy="108" r="3.6"/><circle cx="94" cy="146" r="3.6"/><circle cx="146" cy="146" r="3.6"/><circle cx="148" cy="210" r="3.6"/></g></svg>'
    + '<p>' + why + ' — hiển thị hình tĩnh, số liệu vẫn cập nhật.</p>';
  wrap.insertBefore(d, wrap.firstChild);
  console.warn('[3D]', why);
}

/* ── THREE.JS: NGƯỜI NGỒI — HOLOGRAM GIẢI PHẪU ────────────────────────────────
   Vỏ cơ thể bán trong suốt (shader Fresnel viền sáng + vạch quét) bọc bộ xương: đốt sống, cung sườn,
   xương ức, xương chậu, xương đòn, bả vai, sọ + hàm (không mắt phát sáng). Khớp phát sáng kiểu marker
   mocap tô màu theo từng chỉ số, hạt sáng bay lên, sàn lưới mờ + vòng sáng + phản chiếu mờ,
   thẻ số liệu nối bằng đường SVG tới đúng khớp.
   Hiệu năng: mỗi khối cứng gộp hình học theo vật liệu → ~47 draw call (≤ 60), DPR ≤ 1,5,
   hạt ≤ 120 (điện thoại 60), không postprocessing, không asset ngoài. */
function initThree(){
  var wrap = document.getElementById('th-w');
  if(!wrap) return;
  if(typeof THREE === 'undefined'){ _threeFallback('Không tải được thư viện 3D'); return; }
  var mobile = matchMedia('(max-width:768px),(hover:none)').matches;
  var reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  var renderer;
  // Canvas đục (alpha:false): mọi thứ vẽ kiểu cộng sáng — với canvas trong suốt, kênh alpha cũng bị
  // cộng dồn và che nền thành mảng tối.
  try{ renderer = new THREE.WebGLRenderer({antialias:!mobile, alpha:false, powerPreference:'low-power'}); }
  catch(e){ _threeFallback('Thiết bị không hỗ trợ WebGL'); return; }
  var PR = Math.min(window.devicePixelRatio || 1, mobile ? 1 : 1.5);
  renderer.setPixelRatio(PR); renderer.setClearColor(0x040b16, 1);
  var cv = renderer.domElement;
  cv.tabIndex = 0;
  cv.setAttribute('aria-label', 'Mô hình 3D người ngồi — kéo hoặc dùng phím mũi tên để xoay');
  wrap.insertBefore(cv, wrap.firstChild);
  wrap.classList.add('th-live');
  var dead = false;
  cv.addEventListener('webglcontextlost', function(e){ e.preventDefault(); dead = true; _threeFallback('Mất kết nối WebGL'); });
  var onScreen = true;
  if('IntersectionObserver' in window) new IntersectionObserver(function(e){ onScreen = e[0].isIntersecting; }).observe(wrap);

  var D2R = Math.PI / 180, FOV = 34;
  var scene = new THREE.Scene();
  scene.autoUpdate = false;                    // frame() tự gọi updateMatrixWorld một lần, khỏi tính lại trong render()
  var cam = new THREE.PerspectiveCamera(FOV, 1, 0.1, 60);
  cam.position.set(0, 2.35, 6.9); cam.lookAt(new THREE.Vector3(0, 1.3, 0.3));

  /* Vật liệu hologram: Fresnel viền sáng + vạch quét; uRefl = 1 → bản phản chiếu mờ dần dưới sàn */
  var uTime = {value:0}, uScale = {value:1};
  var HVS = 'varying vec3 vN;varying vec3 vV;varying float vY;void main(){vec4 w=modelMatrix*vec4(position,1.0);vY=w.y;'
          + 'vec4 mv=viewMatrix*w;vN=normalize(normalMatrix*normal);vV=normalize(-mv.xyz);gl_Position=projectionMatrix*mv;}';
  var HFS = 'uniform vec3 uColor;uniform float uBase,uRim,uPow,uOp,uTime,uRefl;varying vec3 vN;varying vec3 vV;varying float vY;'
          + 'void main(){float f=pow(1.0-abs(dot(normalize(vN),normalize(vV))),uPow);float s=0.88+0.12*sin(vY*80.0-uTime*2.5);'
          + 'float a=(uBase+uRim*f)*uOp*s;if(uRefl>0.5)a*=clamp(1.0+vY/1.3,0.0,1.0)*0.3;gl_FragColor=vec4(uColor*(0.45+0.9*f),a);}';
  var holoMats = [];
  function holo(base, rim, pow, white, refl, side){
    var m = new THREE.ShaderMaterial({
      uniforms:{uColor:{value:new THREE.Color()}, uBase:{value:base}, uRim:{value:rim}, uPow:{value:pow},
                uOp:{value:1}, uTime:uTime, uRefl:{value:refl ? 1 : 0}},
      // r134: vật liệu vừa trong suốt vừa 2 mặt bị vẽ 2 lượt và dựng lại shader MỖI khung hình (rất nặng trên điện thoại).
      // Cộng sáng + không ghi độ sâu → thứ tự vẽ không ảnh hưởng, nên bỏ cờ transparent mà hình vẫn y nguyên.
      vertexShader:HVS, fragmentShader:HFS, transparent:side !== THREE.DoubleSide, depthWrite:false,
      blending:THREE.AdditiveBlending, side:side || THREE.FrontSide});
    m.userData.white = white; holoMats.push(m); return m;
  }
  function lineMat(op){
    return new THREE.LineBasicMaterial({transparent:true, opacity:op, depthWrite:false, blending:THREE.AdditiveBlending});
  }
  var MAT  = {shell:holo(0.04, 0.95, 2.3, 0, 0), bone:holo(0.30, 0.6, 1.5, 0.5, 0),
              chair:holo(0.015, 0.32, 2.6, 0, 0, THREE.DoubleSide), line:lineMat(0.6)};
  var RMAT = {shell:holo(0.04, 0.95, 2.3, 0, 1), bone:holo(0.30, 0.6, 1.5, 0.5, 1),
              chair:holo(0.015, 0.32, 2.6, 0, 1, THREE.DoubleSide), line:lineMat(0.13)};

  /* Gộp hình học: mỗi khối cứng = 1 mesh vỏ + 1 mesh xương */
  var _m4 = new THREE.Matrix4(), _q = new THREE.Quaternion(), _e = new THREE.Euler(),
      _v = new THREE.Vector3(), _s = new THREE.Vector3(), _up = new THREE.Vector3(0, 1, 0);
  function V(x, y, z){ return new THREE.Vector3(x, y, z); }
  function put(list, geo, px, py, pz, rx, ry, rz, sx, sy, sz){
    _e.set(rx, ry, rz); _q.setFromEuler(_e);
    _m4.compose(_v.set(px, py, pz), _q, _s.set(sx, sy, sz));
    var g = geo.clone(); g.applyMatrix4(_m4); list.push(g.index ? g.toNonIndexed() : g);
  }
  /** Trụ nối a → b (bán kính r1 tại a, r2 tại b). */
  function rod(list, a, b, r1, r2, seg){
    var d = new THREE.Vector3().subVectors(b, a), len = d.length();
    var g = new THREE.CylinderGeometry(r2, r1, len, seg, 1, false);
    _q.setFromUnitVectors(_up, d.normalize());
    _m4.compose(new THREE.Vector3().addVectors(a, b).multiplyScalar(0.5), _q, _s.set(1, 1, 1));
    g.applyMatrix4(_m4); list.push(g.toNonIndexed());
  }
  function tube(list, pts, r, seg){ list.push(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), seg, r, 4, false).toNonIndexed()); }
  function merge(list){
    var n = 0; list.forEach(function(g){ n += g.attributes.position.count; });
    var pos = new Float32Array(n * 3), nor = new Float32Array(n * 3), o = 0;
    list.forEach(function(g){
      pos.set(g.attributes.position.array, o * 3); nor.set(g.attributes.normal.array, o * 3);
      o += g.attributes.position.count; g.dispose();
    });
    var out = new THREE.BufferGeometry();
    out.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    out.setAttribute('normal', new THREE.BufferAttribute(nor, 3));
    out.computeBoundingSphere(); return out;
  }
  var Q = mobile ? 0.7 : 1;
  function seg(n){ return Math.max(5, Math.round(n * Q)); }
  var gS = new THREE.SphereGeometry(1, seg(20), seg(14)), gSb = new THREE.SphereGeometry(1, seg(10), seg(8)),
      gC = new THREE.CylinderGeometry(1, 1, 1, seg(10), 1), gB = new THREE.BoxGeometry(1, 1, 1);
  // Mỗi phía: s = +1 là bên TRÁI người dùng (x dương, mô hình nhìn về phía camera)
  var GEO = {}, A = {}, sh, bo;

  // Hông + chân (khung cục bộ: khớp hông, cao 1,12 so với sàn)
  sh = []; bo = [];
  put(sh, gS, 0, -0.02, -0.02, 0, 0, 0, 0.36, 0.2, 0.27);
  put(bo, new THREE.TorusGeometry(1, 0.07, 5, seg(22)), 0, 0, -0.03, 1.35, 0, 0, 0.19, 0.19, 0.15);
  put(bo, new THREE.ConeGeometry(0.055, 0.15, 6), 0, -0.02, -0.15, Math.PI, 0, 0, 1, 1, 1);
  [-1, 1].forEach(function(s){
    var x = 0.19 * s, k = s > 0 ? 'L' : 'R';
    rod(sh, V(x, -0.02, 0), V(x * 1.04, 0, 0.94), 0.165, 0.115, seg(14));          // đùi
    put(sh, gS, x * 1.04, 0, 0.95, 0, 0, 0, 0.105, 0.105, 0.105);                   // gối
    rod(sh, V(x * 1.04, -0.02, 0.96), V(x * 1.06, -0.96, 0.99), 0.1, 0.065, seg(12)); // cẳng chân
    put(sh, gS, x * 1.04, -0.32, 0.93, 0, 0, 0, 0.095, 0.22, 0.1);                  // bắp chân
    put(sh, gS, x * 1.06, -1.06, 1.1, 0, 0, 0, 0.075, 0.05, 0.17);                  // bàn chân
    put(bo, gSb, 0.15 * s, 0.08, -0.06, 0, 0, 0.45 * s, 0.1, 0.075, 0.02);          // cánh chậu
    put(bo, gSb, x * 0.85, -0.01, 0, 0, 0, 0, 0.036, 0.036, 0.036);                 // chỏm xương đùi
    rod(bo, V(x * 0.88, -0.02, 0.02), V(x * 1.04, 0, 0.9), 0.022, 0.019, 6);        // xương đùi
    put(bo, gSb, x * 1.04, 0.03, 1.0, 0, 0, 0, 0.032, 0.036, 0.016);                // bánh chè
    rod(bo, V(x * 1.04, -0.05, 0.96), V(x * 1.06, -0.94, 0.98), 0.02, 0.015, 6);    // xương chày
    rod(bo, V(x * 1.04 + 0.035 * s, -0.07, 0.93), V(x * 1.06 + 0.03 * s, -0.92, 0.95), 0.009, 0.008, 5); // xương mác
    put(bo, gB, x * 1.06, -1.04, 1.12, 0, 0, 0, 0.06, 0.022, 0.22);                 // xương bàn chân
    A['hip' + k]   = {g:'pelvis', p:V(x * 0.85, -0.01, 0)};
    A['knee' + k]  = {g:'pelvis', p:V(x * 1.04, 0, 0.96)};
    A['ankle' + k] = {g:'pelvis', p:V(x * 1.06, -0.96, 0.99)};
  });
  A.pelvisC = {g:'pelvis', p:V(0, 0.02, 0.05)};
  GEO.pelvis = [merge(sh), merge(bo)];

  // Thân: vỏ tiện tròn (eo → ngực → vai) + cột sống cong chữ S + 7 cung sườn + xương ức
  sh = []; bo = [];
  var prof = [[0.30,0],[0.29,0.12],[0.265,0.28],[0.27,0.45],[0.31,0.62],[0.33,0.78],[0.30,0.9],[0.2,0.98],[0.08,1.03]]
             .map(function(p){ return new THREE.Vector2(p[0], p[1]); });
  put(sh, new THREE.LatheGeometry(prof, seg(28)), 0, 0, 0, 0, 0, 0, 1, 1, 0.68);
  var spineC = new THREE.CatmullRomCurve3([V(0,0.02,-0.13), V(0,0.25,-0.1), V(0,0.5,-0.15), V(0,0.72,-0.17), V(0,0.97,-0.12)]);
  var NV = mobile ? 10 : 14, i, j, t, p;
  for(i = 0; i < NV; i++){
    t = i / (NV - 1); p = spineC.getPoint(t);
    var rv = 0.042 - 0.012 * t;
    put(bo, gC, p.x, p.y, p.z, 0, 0, 0, rv, 0.042, rv * 0.85);                      // thân đốt sống
    put(bo, gB, p.x, p.y - 0.006, p.z - 0.05, 0.45, 0, 0, 0.014, 0.022, 0.045);    // mỏm gai
  }
  for(var r = 0; r < 7; r++){
    var y0 = 0.48 + r * 0.065, ra = 0.17 + 0.08 * Math.sin((r + 1) / 8 * Math.PI), rb = ra * 0.68, rib = [];
    for(j = 0; j <= 18; j++){
      var th = 0.5 + j / 18 * (2 * Math.PI - 1.0);    // hở ở phía trước (chỗ xương ức)
      rib.push(V(ra * Math.sin(th), y0 - 0.07 * (1 + Math.cos(th)) / 2, 0.01 + rb * Math.cos(th)));
    }
    tube(bo, rib, 0.011, seg(26));
  }
  put(bo, gB, 0, 0.69, 0.165, -0.16, 0, 0, 0.036, 0.27, 0.016);
  A.spineL = {g:'spine', p:spineC.getPoint(0.22)};
  A.spineT = {g:'spine', p:spineC.getPoint(0.62)};
  GEO.spine = [merge(sh), merge(bo)];

  // Đai vai: vỏ cơ thang + cơ delta; xương đòn, bả vai, chỏm xương cánh tay
  sh = []; bo = [];
  rod(sh, V(-0.34, -0.04, -0.03), V(0.34, -0.04, -0.03), 0.085, 0.085, seg(14));
  [-1, 1].forEach(function(s){
    put(sh, gS, 0.39 * s, -0.06, -0.01, 0, 0, 0, 0.115, 0.115, 0.115);
    rod(bo, V(0.04 * s, -0.11, 0.15), V(0.36 * s, -0.03, 0), 0.013, 0.011, 6);
    put(bo, gSb, 0.18 * s, -0.2, -0.18, 0, 0.35 * s, 0, 0.1, 0.13, 0.012);
    put(bo, gSb, 0.39 * s, -0.06, 0, 0, 0, 0, 0.045, 0.045, 0.045);
    A['shoulder' + (s > 0 ? 'L' : 'R')] = {g:'shoulder', p:V(0.39 * s, -0.06, 0)};
  });
  GEO.shoulder = [merge(sh), merge(bo)];

  // Cánh tay trên / cẳng tay (dùng chung cho hai bên)
  sh = []; bo = [];
  rod(sh, V(0, 0, 0), V(0, -0.62, 0), 0.075, 0.058, seg(12));
  put(sh, gS, 0, -0.62, 0, 0, 0, 0, 0.06, 0.06, 0.06);
  rod(bo, V(0, -0.03, 0), V(0, -0.6, 0), 0.019, 0.016, 6);
  put(bo, gSb, 0, -0.61, 0, 0, 0, 0, 0.032, 0.022, 0.024);
  GEO.upper = [merge(sh), merge(bo)];
  sh = []; bo = [];
  rod(sh, V(0, 0, 0), V(0, -0.5, 0), 0.056, 0.042, seg(12));
  put(sh, gS, 0, -0.6, 0, 0, 0, 0, 0.048, 0.095, 0.03);
  rod(bo, V(0.013, -0.03, 0), V(0.018, -0.49, 0), 0.01, 0.012, 5);                 // xương quay
  rod(bo, V(-0.013, -0.03, 0), V(-0.016, -0.49, 0), 0.011, 0.009, 5);              // xương trụ
  put(bo, gB, 0, -0.6, 0, 0, 0, 0, 0.06, 0.1, 0.012);
  GEO.fore = [merge(sh), merge(bo)];

  // Cổ (5 đốt sống cổ) + đầu: vỏ đầu, cằm, mũi; xương sọ, mặt, gò má, xương hàm chữ U
  sh = []; bo = [];
  rod(sh, V(0, -0.05, 0), V(0, 0.23, 0.015), 0.076, 0.066, seg(12));
  for(i = 0; i < 5; i++){
    put(bo, gC, 0, i * 0.048, -0.03, 0, 0, 0, 0.025, 0.02, 0.022);
    put(bo, gB, 0, i * 0.048, -0.06, 0.3, 0, 0, 0.01, 0.014, 0.03);
  }
  GEO.neck = [merge(sh), merge(bo)];
  sh = []; bo = [];
  put(sh, gS, 0, 0.13, 0.02, 0, 0, 0, 0.165, 0.2, 0.185);
  put(sh, gS, 0, 0, 0.075, 0, 0, 0, 0.11, 0.085, 0.11);
  put(sh, new THREE.ConeGeometry(0.024, 0.06, 6), 0, 0.1, 0.205, Math.PI / 2, 0, 0, 1, 1, 1);
  put(bo, gS, 0, 0.155, -0.005, 0, 0, 0, 0.13, 0.135, 0.15);
  put(bo, gSb, 0, 0.06, 0.09, 0, 0, 0, 0.08, 0.06, 0.07);
  put(bo, gSb, 0.075, 0.09, 0.1, 0, 0, 0, 0.03, 0.018, 0.026);
  put(bo, gSb, -0.075, 0.09, 0.1, 0, 0, 0, 0.03, 0.018, 0.026);
  tube(bo, [V(-0.078,0.08,-0.01), V(-0.072,0,0.03), V(-0.04,-0.035,0.1), V(0,-0.045,0.125),
            V(0.04,-0.035,0.1), V(0.072,0,0.03), V(0.078,0.08,-0.01)], 0.013, seg(24));
  GEO.head = [merge(sh), merge(bo)];
  A.neck = {g:'neck', p:V(0, 0, -0.04)};
  A.head = {g:'head', p:V(0, 0.34, 0.02)};
  A.elbowL = {g:'lUp', p:V(0, -0.62, 0)}; A.elbowR = {g:'rUp', p:V(0, -0.62, 0)};
  A.wristL = {g:'lFo', p:V(0, -0.5, 0)};  A.wristR = {g:'rFo', p:V(0, -0.5, 0)};

  // Ghế công thái học mảnh: đệm, tựa lưng cong, đỡ thắt lưng, tay vịn, trục, chân sao 5 nhánh + viền sáng
  sh = []; var ln = [];
  put(sh, gS, 0, 0.95, 0.12, 0, 0, 0, 0.52, 0.05, 0.46);
  var TS = Math.PI - 0.55, TL = 1.1;
  put(sh, new THREE.CylinderGeometry(0.75, 0.75, 0.85, seg(20), 1, true, TS, TL), 0, 1.62, 0.43, 0, 0, 0, 1, 1, 1);
  put(sh, gS, 0, 1.4, -0.27, 0, 0, 0, 0.3, 0.12, 0.06);
  rod(sh, V(0, 0.12, 0.06), V(0, 0.9, 0.06), 0.045, 0.04, seg(10));
  [-1, 1].forEach(function(s){
    rod(sh, V(0.6 * s, 0.98, -0.12), V(0.6 * s, 1.36, -0.06), 0.022, 0.022, 6);
    rod(sh, V(0.6 * s, 1.38, -0.26), V(0.6 * s, 1.38, 0.26), 0.032, 0.032, 8);
    ln.push(0.6 * s, 1.41, -0.26, 0.6 * s, 1.41, 0.26);
  });
  for(i = 0; i < 5; i++){
    var an = i * 2 * Math.PI / 5 + Math.PI / 2, tip = V(Math.cos(an) * 0.58, 0.05, 0.06 + Math.sin(an) * 0.58);
    rod(sh, V(0, 0.11, 0.06), tip, 0.026, 0.02, 6);
    put(sh, gSb, tip.x, 0.04, tip.z, 0, 0, 0, 0.045, 0.04, 0.045);
    ln.push(0, 0.11, 0.06, tip.x, 0.05, tip.z);
  }
  var a0, a1, N = 40;
  for(j = 0; j < N; j++){
    a0 = j / N * 2 * Math.PI; a1 = (j + 1) / N * 2 * Math.PI;
    ln.push(Math.sin(a0) * 0.52, 0.975, 0.12 + Math.cos(a0) * 0.46, Math.sin(a1) * 0.52, 0.975, 0.12 + Math.cos(a1) * 0.46);
  }
  for(j = 0; j < 14; j++){
    a0 = TS + j / 14 * TL; a1 = TS + (j + 1) / 14 * TL;
    ln.push(Math.sin(a0) * 0.75, 1.195, 0.43 + Math.cos(a0) * 0.75, Math.sin(a1) * 0.75, 1.195, 0.43 + Math.cos(a1) * 0.75);
    ln.push(Math.sin(a0) * 0.75, 2.045, 0.43 + Math.cos(a0) * 0.75, Math.sin(a1) * 0.75, 2.045, 0.43 + Math.cos(a1) * 0.75);
  }
  [TS, TS + TL].forEach(function(a){
    ln.push(Math.sin(a) * 0.75, 1.195, 0.43 + Math.cos(a) * 0.75, Math.sin(a) * 0.75, 2.045, 0.43 + Math.cos(a) * 0.75);
  });
  ln.push(0, 0.12, 0.06, 0, 0.92, 0.06);
  GEO.chair = merge(sh);
  GEO.chairLn = new THREE.BufferGeometry();
  GEO.chairLn.setAttribute('position', new THREE.Float32BufferAttribute(ln, 3));

  /* Dựng cơ thể: bản thật + bản phản chiếu (nhóm cha lật trục y → gương đúng qua mặt sàn) */
  var PART = {pelvis:'pelvis', spine:'spine', shoulder:'shoulder', neck:'neck', head:'head',
              lUp:'upper', rUp:'upper', lFo:'fore', rFo:'fore'};
  function body(parent, mt, bones){
    var B = {};
    function grp(name, par, x, y, z){
      var g = new THREE.Group(); g.position.set(x, y, z); par.add(g); B[name] = g;
      var gg = GEO[PART[name]];
      g.add(new THREE.Mesh(gg[0], mt.shell));
      if(bones) g.add(new THREE.Mesh(gg[1], mt.bone));
    }
    grp('pelvis', parent, 0, 1.12, 0);
    grp('spine', B.pelvis, 0, 0.06, -0.02);
    grp('shoulder', B.spine, 0, 0.97, -0.02);
    grp('neck', B.shoulder, 0, 0.03, -0.03);
    grp('head', B.neck, 0, 0.24, 0.015);
    grp('lUp', B.shoulder, 0.39, -0.06, 0); grp('rUp', B.shoulder, -0.39, -0.06, 0);
    grp('lFo', B.lUp, 0, -0.62, 0);         grp('rFo', B.rUp, 0, -0.62, 0);
    B.lFo.rotation.order = B.rFo.rotation.order = 'YXZ';   // gập khuỷu trước, rồi hướng vào bàn phím
    B.lFo.rotation.y = -0.25; B.rFo.rotation.y = 0.25;
    parent.add(new THREE.Mesh(GEO.chair, mt.chair));
    parent.add(new THREE.LineSegments(GEO.chairLn, mt.line));
    return B;
  }
  var root = new THREE.Group(); scene.add(root);
  var mirror = new THREE.Group(); mirror.scale.y = -1; scene.add(mirror);
  var rroot = new THREE.Group(); mirror.add(rroot);
  var BODY = body(root, MAT, true), RBODY = body(rroot, RMAT, !mobile);
  var AN = {};
  Object.keys(A).forEach(function(k){ var o = new THREE.Object3D(); o.position.copy(A[k].p); BODY[A[k].g].add(o); AN[k] = o; });

  /* Sàn: đĩa sáng hướng tâm, lưới mờ dần theo bán kính, vòng sáng (1 quay chậm, 1 lan toả) */
  var floorMats = [], rings = [];
  function fmat(m){ floorMats.push(m); return m; }
  var disc = new THREE.CircleGeometry(2.0, seg(48)), dp = disc.attributes.position, dc = new Float32Array(dp.count * 3);
  for(i = 0; i < dp.count; i++){
    var kk = Math.pow(Math.max(0, 1 - Math.sqrt(dp.getX(i) * dp.getX(i) + dp.getY(i) * dp.getY(i)) / 2.0), 1.6) * 0.5;
    dc[i * 3] = dc[i * 3 + 1] = dc[i * 3 + 2] = kk;
  }
  disc.setAttribute('color', new THREE.BufferAttribute(dc, 3));
  var discM = new THREE.Mesh(disc, fmat(new THREE.MeshBasicMaterial({vertexColors:true, transparent:true, depthWrite:false, blending:THREE.AdditiveBlending})));
  discM.rotation.x = -Math.PI / 2; discM.position.y = 0.001; scene.add(discM);
  var gp = [], gc = [], GR = 2.4, GSUB = 12;
  for(i = -8; i <= 8; i++){
    for(var dir = 0; dir < 2; dir++){
      for(j = 0; j < GSUB; j++){
        var v0 = -GR + 2 * GR * j / GSUB, v1 = -GR + 2 * GR * (j + 1) / GSUB, u = i * 0.3;
        [[dir ? u : v0, dir ? v0 : u], [dir ? u : v1, dir ? v1 : u]].forEach(function(q){
          var kq = Math.max(0, 1 - Math.sqrt(q[0] * q[0] + q[1] * q[1]) / GR) * 0.45;
          gp.push(q[0], 0.0005, q[1]); gc.push(kq, kq, kq);
        });
      }
    }
  }
  var grid = new THREE.BufferGeometry();
  grid.setAttribute('position', new THREE.Float32BufferAttribute(gp, 3));
  grid.setAttribute('color', new THREE.Float32BufferAttribute(gc, 3));
  scene.add(new THREE.LineSegments(grid, fmat(new THREE.LineBasicMaterial({vertexColors:true, transparent:true, depthWrite:false, blending:THREE.AdditiveBlending}))));
  var rl = [new THREE.RingGeometry(1.22, 1.255, seg(72)).toNonIndexed(), new THREE.RingGeometry(1.5, 1.512, seg(72)).toNonIndexed()];
  for(i = 0; i < 24; i++) rl.push(new THREE.RingGeometry(1.74, 1.79, 2, 1, i * Math.PI / 12, Math.PI / 24).toNonIndexed());
  var ringA = new THREE.Mesh(merge(rl), fmat(new THREE.MeshBasicMaterial({transparent:false, opacity:0.55, depthWrite:false, blending:THREE.AdditiveBlending, side:THREE.DoubleSide})));
  var ringB = new THREE.Mesh(new THREE.RingGeometry(0.96, 1.0, seg(64)), fmat(new THREE.MeshBasicMaterial({transparent:false, opacity:0.4, depthWrite:false, blending:THREE.AdditiveBlending, side:THREE.DoubleSide})));
  [ringA, ringB].forEach(function(m, n){ m.rotation.x = -Math.PI / 2; m.position.y = 0.003 + n * 0.001; scene.add(m); });

  /* Hạt sáng bay lên (chuyển động tính trên GPU) */
  var NP = mobile ? 60 : 120, pp = new Float32Array(NP * 3), ps = new Float32Array(NP * 2);
  for(i = 0; i < NP; i++){
    var pr = 0.5 + Math.random() * 1.9, pa = Math.random() * Math.PI * 2;
    pp[i * 3] = Math.cos(pa) * pr; pp[i * 3 + 1] = Math.random() * 3.4; pp[i * 3 + 2] = Math.sin(pa) * pr * 0.8;
    ps[i * 2] = 0.05 + Math.random() * 0.18; ps[i * 2 + 1] = Math.random() * 6.28;
  }
  var pgeo = new THREE.BufferGeometry();
  pgeo.setAttribute('position', new THREE.BufferAttribute(pp, 3));
  pgeo.setAttribute('aS', new THREE.BufferAttribute(ps, 2));
  var partM = new THREE.ShaderMaterial({
    uniforms:{uColor:{value:new THREE.Color()}, uTime:uTime, uScale:uScale},
    vertexShader:'uniform float uTime,uScale;attribute vec2 aS;varying float vA;void main(){vec3 p=position;'
      + 'p.y=mod(p.y+uTime*aS.x,3.4);p.x+=sin(uTime*0.5+aS.y)*0.05;vec4 mv=modelViewMatrix*vec4(p,1.0);'
      + 'vA=smoothstep(0.0,0.5,p.y)*(1.0-smoothstep(2.6,3.4,p.y));gl_PointSize=0.032*uScale*(0.7+aS.x*2.0)/-mv.z;'
      + 'gl_Position=projectionMatrix*mv;}',
    fragmentShader:'uniform vec3 uColor;varying float vA;void main(){float d=length(gl_PointCoord-0.5);'
      + 'gl_FragColor=vec4(uColor,smoothstep(0.5,0.0,d)*vA*0.7);}',
    transparent:true, depthWrite:false, blending:THREE.AdditiveBlending});
  var particles = new THREE.Points(pgeo, partM); particles.frustumCulled = false; scene.add(particles);

  /* Khớp phát sáng kiểu marker mocap: lõi trắng + vòng + quầng; tô màu theo chỉ số liên quan */
  var JN = ['head','neck','shoulderL','shoulderR','elbowL','elbowR','wristL','wristR','spineT','spineL',
            'hipL','hipR','kneeL','kneeR','ankleL','ankleR'];
  // Chỉ số → khớp tô màu. Thêm khớp ĐẦU cho nghiêng đầu (trước đây nghiêng đầu không khớp nào đổi màu)
  var JK = {head:'hd', neck:'nk', shoulderL:'sh', shoulderR:'sh', elbowL:'el', elbowR:'er', wristL:'el', wristR:'er',
            spineT:'tr', spineL:'tr', hipL:'hp', hipR:'hp'};
  function jointLayer(refl){
    var g = new THREE.BufferGeometry(), n = JN.length, sz = new Float32Array(n);
    var pos = new THREE.BufferAttribute(new Float32Array(n * 3), 3), col = new THREE.BufferAttribute(new Float32Array(n * 3), 3);
    JN.forEach(function(k, q){ sz[q] = /head|neck|shoulder|hip|spine/.test(k) ? 0.13 : 0.105; });
    g.setAttribute('position', pos); g.setAttribute('aCol', col); g.setAttribute('aSz', new THREE.BufferAttribute(sz, 1));
    var m = new THREE.ShaderMaterial({
      uniforms:{uTime:uTime, uScale:uScale, uRefl:{value:refl ? 1 : 0}},
      vertexShader:'uniform float uTime,uScale;attribute vec3 aCol;attribute float aSz;varying vec3 vC;varying float vY;'
        + 'void main(){vC=aCol;vY=position.y;vec4 mv=modelViewMatrix*vec4(position,1.0);'
        + 'gl_PointSize=aSz*uScale*(1.0+0.1*sin(uTime*3.0+position.y*6.0))/-mv.z;gl_Position=projectionMatrix*mv;}',
      fragmentShader:'uniform float uRefl;varying vec3 vC;varying float vY;void main(){float d=length(gl_PointCoord-0.5)*2.0;'
        + 'float core=smoothstep(0.34,0.05,d);float ring=smoothstep(0.1,0.0,abs(d-0.66))*0.85;float halo=smoothstep(1.0,0.25,d)*0.3;'
        + 'float a=core+ring+halo;if(uRefl>0.5)a*=clamp(1.0+vY/1.3,0.0,1.0)*0.28;gl_FragColor=vec4(mix(vC,vec3(1.0),core*0.55),a);}',
      transparent:true, depthWrite:false, blending:THREE.AdditiveBlending});
    var pts = new THREE.Points(g, m); pts.frustumCulled = false; scene.add(pts);
    return {pos:pos, col:col};
  }
  var JL = jointLayer(false), JR = jointLayer(true);

  /* Thẻ callout: đường SVG từ mép thẻ tới khớp (chiếu toạ độ 3D → màn hình mỗi khung hình) */
  var svg = document.getElementById('th-lines'), SVGNS = 'http://www.w3.org/2000/svg', lines = [];
  [['co-hd','head'], ['co-nk','neck'], ['co-sh','shoulderL'], ['co-tr','spineT'], ['co-hp','pelvisC'], ['co-el','elbowL']]
    .forEach(function(c){
      var card = document.getElementById(c[0]); if(!card || !svg) return;
      var path = document.createElementNS(SVGNS, 'path'), dot = document.createElementNS(SVGNS, 'circle');
      svg.appendChild(path); svg.appendChild(dot);
      lines.push({card:card, a:AN[c[1]], path:path, dot:dot, vis:false, side:1, x:0, y:0, sev:''});
    });
  var W = 1, H = 1;
  function layoutCards(){
    lines.forEach(function(l){
      var c = l.card;
      l.vis = c.offsetParent !== null;
      if(!l.vis){ l.d = ''; l.path.setAttribute('d', ''); l.dot.setAttribute('r', '0'); return; }
      l.dot.setAttribute('r', '3.5');
      var left = c.offsetLeft + c.offsetWidth / 2 < W / 2;
      l.side = left ? 1 : -1;
      l.x = left ? c.offsetLeft + c.offsetWidth : c.offsetLeft;
      l.y = c.offsetTop + c.offsetHeight / 2;
    });
  }
  var _p = new THREE.Vector3();
  function drawLines(){
    for(var n = 0; n < lines.length; n++){
      var l = lines[n]; if(!l.vis) continue;
      _p.setFromMatrixPosition(l.a.matrixWorld).project(cam);
      var x = (_p.x + 1) / 2 * W, y = (1 - _p.y) / 2 * H, mx = l.x + l.side * 16;
      var pd = 'M' + l.x.toFixed(1) + ' ' + l.y.toFixed(1) + 'H' + mx.toFixed(1) + 'L' + x.toFixed(1) + ' ' + y.toFixed(1);
      if(pd !== l.d){                            // khớp đứng yên → không đụng vào SVG
        l.d = pd; l.path.setAttribute('d', pd);
        l.dot.setAttribute('cx', x.toFixed(1)); l.dot.setAttribute('cy', y.toFixed(1));
      }
      var sv = /\bbad\b/.test(l.card.className) ? 'bad' : (/\bwarn\b/.test(l.card.className) ? 'warn' : 'ok');
      if(sv !== l.sev){ l.sev = sv; l.path.setAttribute('class', 'th-ln ' + sv); l.dot.setAttribute('class', 'th-ln ' + sv); }
    }
  }
  function resize(){
    W = Math.max(1, wrap.clientWidth); H = Math.max(1, wrap.clientHeight);
    renderer.setSize(W, H, false);
    cam.aspect = W / H; cam.updateProjectionMatrix();
    uScale.value = PR * H / (2 * Math.tan(FOV * D2R / 2));
    wrap.classList.toggle('th-compact', W < 560);
    if(svg){ svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H); }
    layoutCards();
  }
  resize();
  if('ResizeObserver' in window) new ResizeObserver(resize).observe(wrap); else window.addEventListener('resize', resize);

  /* Xoay: kéo chuột / chạm (dọc vẫn cuộn trang) / phím mũi tên */
  var rx = 0.04, ry = -0.72, drag = null;     // góc ¾: thấy cả độ gù (nhìn nghiêng) lẫn lệch vai (nhìn thẳng)
  cv.addEventListener('pointerdown', function(e){
    drag = {x:e.clientX, y:e.clientY, id:e.pointerId};
    try{ cv.setPointerCapture(e.pointerId); }catch(err){}
  });
  cv.addEventListener('pointermove', function(e){
    if(!drag || e.pointerId !== drag.id) return;
    ry += (e.clientX - drag.x) * 0.01; rx = Math.max(-0.2, Math.min(0.35, rx + (e.clientY - drag.y) * 0.006));
    drag.x = e.clientX; drag.y = e.clientY;
  });
  ['pointerup', 'pointercancel', 'lostpointercapture'].forEach(function(ev){ cv.addEventListener(ev, function(){ drag = null; }); });
  cv.addEventListener('keydown', function(e){
    var k = {ArrowLeft:[0,-0.15], ArrowRight:[0,0.15], ArrowUp:[-0.08,0], ArrowDown:[0.08,0]}[e.key];
    if(!k) return;
    e.preventDefault(); ry += k[1]; rx = Math.max(-0.2, Math.min(0.35, rx + k[0]));
  });

  /* Số liệu tư thế → góc khớp (góc CÓ DẤU: âm = nghiêng sang phải người dùng) */
  var tg = {hd:0, nk:0, sh:0, tr:0, hp:0, el:100, er:100}, cu = {hd:0, nk:0, sh:0, tr:0, hp:0, el:100, er:100};
  var curSc = _thLast.sc == null ? 100 : _thLast.sc;
  function targets(m, sc){
    if(sc != null) curSc = sc;
    if(!m) return;
    function sg(a, b){ return a != null ? a : (b || 0); }
    tg.hd = sg(m.head_tilt_signed_deg, m.head_tilt_deg);
    tg.sh = sg(m.shoulder_tilt_signed_deg, m.shoulder_tilt_deg);
    tg.tr = sg(m.trunk_lean_signed_deg, m.trunk_lean_deg);
    tg.hp = sg(m.hip_tilt_signed_deg, m.hip_tilt_deg);
    // v15: gập người về trước ước lượng từ độ tụt của đầu so với mức ngồi chuẩn (0,42 bề rộng vai)
    var rise = m.head_rise_ratio;
    tg.nk = (rise != null && rise > 0) ? Math.max(0, Math.min(1, (0.42 - rise) / 0.42)) * 50
                                       : (m.neck_angle_deg != null ? m.neck_angle_deg : 0);
    // 0 = chưa thấy khuỷu tay (không phải góc thật) → giữ tư thế gõ phím mặc định
    tg.el = m.elbow_angle_l_deg >= 20 ? m.elbow_angle_l_deg : 100;
    tg.er = m.elbow_angle_r_deg >= 20 ? m.elbow_angle_r_deg : 100;
  }
  var baseSet = window._setPostureMetrics, baseSc = window._set3D;
  window._setPostureMetrics = function(m, sc){ baseSet(m, sc); targets(m, sc); };
  window._set3D = function(sc){ baseSc(sc); curSc = sc; };
  targets(_thLast.m, _thLast.sc);

  // Cây khớp: pelvis → spine → shoulder → neck → head; góc quay là góc CỤC BỘ so với khớp cha
  function pose(B){
    B.pelvis.rotation.z = -cu.hp * D2R * 0.45;
    B.spine.rotation.z = (-cu.tr + cu.hp * 0.45) * D2R;    // góc thế giới của thân = −nghiêng thân
    B.spine.rotation.x = cu.nk * D2R * 0.40;
    B.shoulder.rotation.z = -cu.sh * D2R * 0.85;
    B.neck.rotation.x = cu.nk * D2R * 0.50;
    B.head.rotation.z = -cu.hd * D2R;
    B.head.rotation.x = cu.nk * D2R * 0.25;
    B.lUp.rotation.z = 0.1 - cu.sh * D2R * 0.35;            // tay buông tự nhiên, bù góc vai
    B.rUp.rotation.z = -0.1 + cu.sh * D2R * 0.35;
    B.lFo.rotation.x = -(Math.PI - Math.max(40, Math.min(178, cu.el)) * D2R);
    B.rFo.rotation.x = -(Math.PI - Math.max(40, Math.min(178, cu.er)) * D2R);
  }

  /* Màu theo điểm: cyan (tốt) → hổ phách (cảnh báo) → đỏ (xấu) */
  var C_OK = new THREE.Color(0x00e5ff), C_WARN = new THREE.Color(0xffb347), C_BAD = new THREE.Color(0xff2a4a);
  var SEVC = {ok:C_OK, warn:C_WARN, bad:C_BAD}, WHITE = new THREE.Color(1, 1, 1), col = C_OK.clone();
  function applyColors(bad, t){
    holoMats.forEach(function(m){ m.uniforms.uColor.value.copy(col).lerp(WHITE, m.userData.white); });
    MAT.shell.uniforms.uOp.value = bad ? 0.85 + 0.3 * Math.sin(t * 4.5) : 1;
    MAT.line.color.copy(col); RMAT.line.color.copy(col);
    floorMats.forEach(function(m){ m.color.copy(col); });
    partM.uniforms.uColor.value.copy(col);
  }
  function updateJoints(){
    var sev = _thLast.sev || {}, P = JL.pos.array, RP = JR.pos.array, Cc = JL.col.array, RC = JR.col.array;
    // Có khớp lỗi → các khớp còn lại giữ màu xanh để khớp ĐỎ nổi bật trên thân đang đỏ
    var anyBad = false; for(var sk in sev) if(sev[sk] === 'bad') anyBad = true;
    var okCol = anyBad ? C_OK : col;
    for(var n = 0; n < JN.length; n++){
      _p.setFromMatrixPosition(AN[JN[n]].matrixWorld);
      P[n * 3] = RP[n * 3] = _p.x; P[n * 3 + 1] = _p.y; RP[n * 3 + 1] = -_p.y; P[n * 3 + 2] = RP[n * 3 + 2] = _p.z;
      var key = JK[JN[n]], c = (key && sev[key] && sev[key] !== 'ok') ? SEVC[sev[key]] : okCol;
      Cc[n * 3] = RC[n * 3] = c.r; Cc[n * 3 + 1] = RC[n * 3 + 1] = c.g; Cc[n * 3 + 2] = RC[n * 3 + 2] = c.b;
    }
    JL.pos.needsUpdate = JR.pos.needsUpdate = JL.col.needsUpdate = JR.col.needsUpdate = true;
  }

  var last = performance.now(), FRAME_MS = 1000 / 30 - 4;    // trừ 4 ms để màn hình 60 Hz rơi đúng nhịp 2 khung
  window._pg3d = {renderer:renderer, particles:NP, info:function(){ return {calls:renderer.info.render.calls, particles:NP, dpr:PR}; }};
  (function frame(now){
    if(dead) return;
    requestAnimationFrame(frame);
    if(document.hidden || !onScreen){ last = now; return; }   // ẩn tab / cuộn khỏi màn hình → không vẽ
    if(!drag && now - last < FRAME_MS) return;                 // 30 khung/giây là đủ mượt; đang kéo xoay → tối đa
    var dt = Math.min(0.05, Math.max(0, (now - last) / 1000)); last = now;
    if(!reduce) uTime.value += dt;                             // giảm chuyển động → đứng yên, chỉ theo số liệu
    var t = uTime.value, k = 1 - Math.pow(0.86, dt * 60);
    for(var key in cu) cu[key] += (tg[key] - cu[key]) * k;
    pose(BODY); pose(RBODY);
    root.rotation.set(rx, ry, 0); rroot.rotation.set(rx, ry, 0);
    var wb = _TH_THR.warnBelow;                 // dưới ngưỡng cảnh báo (80) → đỏ, sát ngưỡng → hổ phách
    col.lerp(curSc < wb ? C_BAD : (curSc < wb + 5 ? C_WARN : C_OK), 1 - Math.pow(0.9, dt * 60));
    applyColors(curSc < wb, t);
    ringA.rotation.z = t * 0.12;
    var pk = (t * 0.45) % 1; ringB.scale.setScalar(1 + pk * 0.9); ringB.material.opacity = (1 - pk) * 0.45;
    scene.updateMatrixWorld();
    updateJoints();
    drawLines();
    renderer.render(scene, cam);
  })(last);
}

/* ── GIỌNG ĐỌC CẢNH BÁO TƯ THẾ ──────────────────────────────────────────────
 * Chỉ ĐỌC (không nghe micro). MỘT hàng đợi dùng chung cho lời nhắc tư thế và câu trả lời chat → không cắt lời nhau:
 *  • 'alert' (speakVI): câu mới không cắt câu đang đọc; tối đa 3 câu chờ (bỏ câu cũ nhất); xếp trước câu trả lời
 *    chat đang chờ. Server đã chống lặp (mỗi đợt sai một lần).
 *  • 'chat' (speakMixed): câu trả lời mới thay câu trả lời cũ (đang đọc thì dừng), không đụng lời nhắc tư thế.
 * Mỗi mục có thể gồm nhiều đoạn Việt / Anh, xếp vào trình duyệt cùng lúc (không trễ giữa các đoạn).
 * Trình duyệt chặn giọng đọc tới khi trang có một thao tác → giữ câu mới nhất, hiện dải nhắc
 * "Chạm vào trang một lần…", đọc ngay ở lần chạm đầu tiên.
 */
var _voiceOn=true;
var _VI_MSGS={
  'HEAD_TILT':      'Cảnh báo! Đầu bạn đang nghiêng. Hãy giữ đầu thẳng.',
  'HUNCHED_BACK':   'Cảnh báo! Bạn đang gù lưng. Hãy ngồi thẳng lưng ngay.',
  'SHOULDER_TILT':  'Cảnh báo! Vai bạn đang lệch. Hãy cân bằng hai vai.',
  'TOO_CLOSE':      'Cảnh báo! Bạn ngồi quá gần màn hình. Hãy lùi ra xa.',
  'LYING_ON_DESK':  'Cảnh báo! Bạn đang gục đầu trên bàn. Hãy ngồi dậy.',
  'TRUNK_LEAN':     'Cảnh báo! Thân người đang nghiêng. Hãy ngồi thẳng người.',
  'HIP_TILT':       'Cảnh báo! Hông đang lệch. Hãy ngồi cân bằng hai bên.',
  'ARM_OVEREXTEND': 'Cảnh báo! Cánh tay duỗi quá xa. Hãy co tay lại.',
  'DEFAULT':        'Chú ý! Bạn đang ngồi sai tư thế. Hãy điều chỉnh lại ngay.',
  'TIMER_END':      'Thời gian làm việc đã kết thúc! Hãy đứng dậy nghỉ ngơi.'
};
var _TTS_MAX_QUEUE=3, _TTS_EVENTS=['pointerdown','keydown','touchstart'];
var _ttsQueue=[], _ttsBusy=false, _ttsCur=null, _ttsWatch=null, _ttsUnlocked=true, _ttsBlocked=null, _ttsGen=0;

function initVoice(){
  if(!window.speechSynthesis){console.warn('Speech synthesis not supported');return;}
  speechSynthesis.getVoices();
  if(speechSynthesis.onvoiceschanged!==undefined)speechSynthesis.onvoiceschanged=function(){speechSynthesis.getVoices();};
  var ua=navigator.userActivation;
  if(ua && !ua.hasBeenActive) _ttsLock();          // chưa có thao tác nào → chờ lần chạm đầu tiên
}
function _ttsBanner(on){
  var b=document.getElementById('ttsBanner');
  if(!b) return;
  b.hidden=!on;
  document.body.classList.toggle('tts-banner-on', !!on);
}
function _ttsLock(){
  _ttsUnlocked=false;
  _TTS_EVENTS.forEach(function(ev){ document.addEventListener(ev,_ttsUnlock,{passive:true}); });
}
function _ttsUnlock(){
  if(_ttsUnlocked) return;
  _ttsUnlocked=true;
  _TTS_EVENTS.forEach(function(ev){ document.removeEventListener(ev,_ttsUnlock); });
  _ttsBanner(false);
  if(_ttsBlocked){ _ttsQueue.unshift(_ttsBlocked); _ttsBlocked=null; }
  _ttsNext();                                          // gọi ngay trong thao tác → trình duyệt cho phép đọc
}
/** Kết thúc mục đang đọc. gen khác _ttsGen = sự kiện của mục cũ (đã huỷ / đã xong) → bỏ qua. */
function _ttsDone(gen){
  if(gen!==undefined && gen!==_ttsGen) return;
  _ttsGen++;
  clearTimeout(_ttsWatch); _ttsWatch=null;
  _ttsBusy=false; _ttsCur=null;
  setTimeout(_ttsNext, 250);
}
function _ttsVoice(lang){
  var vs=speechSynthesis.getVoices();
  if(lang==='multi') return (typeof _multilingualVoice==='function') ? _multilingualVoice(vs) : null;
  if(lang==='en') return _pickBestVoice(vs,'en-us') || _pickBestVoice(vs,'en');
  return _pickBestVoice(vs,'vi');
}
function _ttsNext(){
  if(_ttsBusy || !_ttsQueue.length || !window.speechSynthesis) return;
  if(!_ttsUnlocked){                                   // giữ mục MỚI NHẤT, đọc khi người dùng chạm
    _ttsBlocked=_ttsQueue[_ttsQueue.length-1]; _ttsQueue=[];
    _ttsBanner(true);
    return;
  }
  var item=_ttsQueue.shift(), gen=_ttsGen, total=0;
  var parts=item.parts.filter(function(p){ return p.text && /[\p{L}\p{N}]/u.test(p.text); });
  _ttsBusy=true; _ttsCur=item;
  if(!parts.length){ _ttsDone(gen); return; }
  try{ speechSynthesis.resume(); }catch(e){}
  // Xếp TẤT CẢ các đoạn vào speechSynthesis cùng lúc: trình duyệt nối đoạn sau ngay khi đoạn trước dứt,
  // không chờ một vòng onend → setTimeout như trước (đó là chỗ "khựng một nhịp" khi đổi giọng Việt ↔ Anh).
  parts.forEach(function(p, i){
    var u=new SpeechSynthesisUtterance(p.text), v=_ttsVoice(p.lang);
    u.lang = p.lang==='en' ? 'en-US' : (p.lang==='multi' && v ? v.lang : 'vi-VN');
    if(v) u.voice=v;
    u.rate=item.rate||1; u.pitch=1; u.volume=1;
    total+=p.text.length;
    if(i===parts.length-1) u.onend=function(){ _ttsDone(gen); };
    u.onerror=function(e){
      var err=e && e.error;
      if(err==='interrupted' || err==='canceled') return;   // do _ttsStop huỷ — đã xử lý ở đó
      if(err==='not-allowed'){ _ttsBlocked=item; _ttsLock(); _ttsBanner(true); }
      try{ speechSynthesis.cancel(); }catch(x){}
      _ttsDone(gen);
    };
    try{ speechSynthesis.speak(u); }catch(e){ _ttsDone(gen); }
  });
  // Chrome đôi khi không gọi onend → tự giải phóng hàng đợi sau thời lượng ước tính
  _ttsWatch=setTimeout(function(){
    if(gen!==_ttsGen) return;
    try{ speechSynthesis.cancel(); }catch(e){}
    _ttsDone(gen);
  }, Math.max(5000, total*140));
}
/** Thêm một mục: lời nhắc tư thế đứng trước câu trả lời chat đang chờ (không cắt câu đang đọc). */
function _ttsEnqueue(item){
  if(item.kind==='alert'){
    var i=0;
    while(i<_ttsQueue.length && _ttsQueue[i].kind==='alert') i++;
    _ttsQueue.splice(i, 0, item);
    var alerts=_ttsQueue.filter(function(x){ return x.kind==='alert'; });
    if(alerts.length>_TTS_MAX_QUEUE) _ttsQueue.splice(_ttsQueue.indexOf(alerts[0]), 1);   // bỏ câu cũ nhất
  }else{
    _ttsQueue.push(item);
  }
  _ttsNext();
}
/** Dừng và bỏ các mục loại `kind` ('alert' | 'chat'); không truyền kind = dừng tất cả. */
function _ttsStop(kind){
  _ttsQueue=_ttsQueue.filter(function(x){ return kind && x.kind!==kind; });
  if(_ttsBlocked && (!kind || _ttsBlocked.kind===kind)) _ttsBlocked=null;
  if(_ttsCur && (!kind || _ttsCur.kind===kind)){
    var gen=_ttsGen;
    try{ speechSynthesis.cancel(); }catch(e){}
    _ttsDone(gen);
  }
  if(!_ttsBlocked && !_ttsQueue.length) _ttsBanner(false);
}
function speakVI(text){
  if(!_voiceOn||!text) return;
  _ttsEnqueue({kind:'alert', rate:0.95, parts:[{text:String(text), lang:'vi'}]});
}
function _ttsClear(){ _ttsStop('alert'); }
function speakAlert(reason){
  var key=reason||'DEFAULT';
  var msg=_VI_MSGS[key]||_VI_MSGS['DEFAULT'];
  speakVI(msg);
}
/**
 * Sự kiện nhắc từ server (mỗi đợt một lần, đã chống lặp ở posture_messages.WarningTracker):
 *   warning / alert → đọc câu có hướng trái/phải;  encourage → câu động viên;  timer_alert → hết giờ.
 * Lịch sử + banner lấy từ alert_text / warning_active trong /api/stats.
 */
var _pgPrevWarn=false, _pgPrevText='', _pgGoodText='', _pgGoodUntil=0;
function _onPostureEvent(a){
  if(a.kind==='timer_alert'){ speakVI(a.speech||'Hết giờ làm việc rồi, đứng dậy đi lại và nghỉ ngơi một chút nhé.'); return; }
  if(a.kind==='encourage'){
    _pgGoodText=a.text||''; _pgGoodUntil=Date.now()+8000;
    speakVI(a.speech||a.text); return;
  }
  speakVI(a.speech||a.text||_VI_MSGS[(a.types&&a.types[0])||'DEFAULT']||_VI_MSGS.DEFAULT);
}
var voiceOnGlobal=true;
function toggleVoiceBadge(){
  voiceOnGlobal=!voiceOnGlobal; _voiceOn=voiceOnGlobal;
  if(!_voiceOn) _ttsClear();
  var el=document.getElementById('vbadge-t');
  if(el)el.textContent=voiceOnGlobal?'Voice ON':'Voice OFF';
  var b=document.getElementById('voice-badge');
  if(b)b.style.opacity=voiceOnGlobal?'1':'0.45';
  fetch('/api/voice/toggle',{method:'POST'}).catch(function(){});
}

function resetArduino(){
  if(!confirm('Đặt lại cảm biến ESP32?')) return;
  fetch('/api/arduino/reset',{method:'POST'})
    .then(function(r){return r.json();})
    .then(function(d){console.log('ESP32 reset:',d);})
    .catch(function(e){console.error('Reset failed:',e);});
}

/* ── AI CHATBOT + VOICE INPUT (HỖ TRỢ CẢ MÁY TÍNH & ĐIỆN THOẠI DI ĐỘNG) ───── */
var _chatSessionId = 'web-' + Math.random().toString(36).slice(2);
var _recognizing = false;
var _recognition = null;
var _mediaRecorder = null;
var _audioStream = null;
var _audioChunks = [];
var _isRecordingAudio = false;
var _manualAudioContext = null;
var _manualSilenceTimer = null;
var _manualSpeakingDetected = false;

var _wakeGreetings = [
  'Chào bạn! Mình là trợ lý PostureGuard, mình đang lắng nghe bạn đây!',
  'Xin chào! Mình sẵn sàng giúp đỡ bạn về dáng ngồi và giải đáp thắc mắc.',
  'Chào bạn! Bạn cần mình kiểm tra tư thế hay hỗ trợ gì nào?'
];

var _MIC_ERROR_VI = {
  'not-allowed':        'Bạn chưa cấp quyền micro. Bấm Cho phép quyền Micro trên trình duyệt.',
  'permission-denied':  'Bạn chưa cấp quyền micro. Bấm Cho phép quyền Micro trên trình duyệt.',
  'audio-capture':      'Không tìm thấy micro trên thiết bị.',
  'network':            'Lỗi kết nối mạng khi nhận diện giọng nói.',
  'no-speech':          'Chưa nghe thấy giọng nói. Hãy thử nói lại gần micro hơn.',
};

function initChatVoice(){
  var mic = document.getElementById('chat-mic-btn');
  if(mic){
    mic.title = 'Chạm để nói bằng giọng nói (AI Whisper siêu chuẩn)';
  }
}

function _updateMicUi(isRecording){
  var mic = document.getElementById('chat-mic-btn');
  if(!mic) return;
  if(isRecording){
    mic.classList.add('listening');
    mic.textContent = '⏹️';
    mic.title = 'Chạm để dừng và gửi câu hỏi';
  }else{
    mic.classList.remove('listening');
    mic.textContent = '🎤';
    mic.title = 'Chạm để nói bằng giọng nói (AI Whisper)';
  }
}

function toggleMic(){
  var mic = document.getElementById('chat-mic-btn');

  // Nếu đang ghi âm -> Chạm lần 2 để dừng và gửi ngay
  if(_isRecordingAudio){
    if(_manualSilenceTimer){ clearTimeout(_manualSilenceTimer); _manualSilenceTimer = null; }
    if(_mediaRecorder && _mediaRecorder.state !== 'inactive'){
      try { _mediaRecorder.stop(); } catch(e){}
    }
    return;
  }

  // Mic chat ĐỘC LẬP với trợ lý gọi tên: tạm dừng trợ lý (dừng nhận dạng + recorder, huỷ lượt đang chờ
  // → không bao giờ có 2 luồng cùng ghi âm), dừng giọng đọc; bot trả lời xong mới cho trợ lý nghe lại.
  if(_wakeModeEnabled) _stopWakeListening();
  _ttsStop();                                      // dừng mọi giọng đọc để micro không thu lại

  if(!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia){
    addChatBubble('🎤 Trình duyệt chưa hỗ trợ thu âm micro. Hãy gõ chữ hoặc dùng Chrome/Edge/Safari mới nhất.', 'bot');
    if(_wakeModeEnabled) _startDesktopWakeListening();
    return;
  }

  // Bắt đầu thu âm bằng MediaRecorder + Groq Whisper AI (Chuẩn xác 100%)
  navigator.mediaDevices.getUserMedia({
    audio: {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true
    }
  })
  .then(function(stream){
    _audioStream = stream;
    _audioChunks = [];
    _manualSpeakingDetected = false;

    var mimeType = 'audio/webm';
    if(typeof MediaRecorder.isTypeSupported === 'function'){
      if(MediaRecorder.isTypeSupported('audio/webm;codecs=opus')) mimeType = 'audio/webm;codecs=opus';
      else if(MediaRecorder.isTypeSupported('audio/mp4')) mimeType = 'audio/mp4';
      else if(MediaRecorder.isTypeSupported('audio/ogg')) mimeType = 'audio/ogg';
    }

    try {
      _mediaRecorder = new MediaRecorder(stream, mimeType ? { mimeType: mimeType } : undefined);
    } catch(e) {
      _mediaRecorder = new MediaRecorder(stream);
    }

    _mediaRecorder.ondataavailable = function(e){
      if(e.data && e.data.size > 0) _audioChunks.push(e.data);
    };

    _mediaRecorder.onstop = function(){
      _isRecordingAudio = false;
      _updateMicUi(false);
      sv('chat-status', '⚡ AI Whisper đang nhận diện...');

      if(_audioStream){
        _audioStream.getTracks().forEach(function(track){ track.stop(); });
        _audioStream = null;
      }
      if(_manualAudioContext){
        try { _manualAudioContext.close(); } catch(e){}
        _manualAudioContext = null;
      }

      var recordedMime = _mediaRecorder.mimeType || mimeType || 'audio/webm';
      var audioBlob = new Blob(_audioChunks, { type: recordedMime });
      _audioChunks = [];

      if(audioBlob.size < 150){
        sv('chat-status', 'Sẵn sàng');
        if(_wakeModeEnabled) setTimeout(_startDesktopWakeListening, 400);
        return;
      }

      fetch('/api/transcribe', {
        method: 'POST',
        headers: { 'Content-Type': audioBlob.type },
        body: audioBlob
      })
      .then(function(r){ return r.json(); })
      .then(function(d){
        sv('chat-status', 'Sẵn sàng');
        var replied = Promise.resolve();
        if(d.success && d.text && d.text.trim()){
          var inp = document.getElementById('chat-input');
          if(inp) inp.value = d.text.trim();
          replied = sendChat() || replied;
        } else {
          addChatBubble('🎤 Chưa nghe rõ giọng nói. Hãy nói to và gần micro hơn một chút nhé!', 'bot');
        }
        // Bot đã trả lời (câu đọc nằm trong hàng đợi chung) → trợ lý gọi tên tự nghe lại
        replied.then(function(){ if(_wakeModeEnabled) _startDesktopWakeListening(); });
      })
      .catch(function(err){
        sv('chat-status', 'Sẵn sàng');
        console.error('[Whisper] Lỗi gửi audio:', err);
        addChatBubble('⚠️ Không kết nối được với máy chủ nhận diện giọng nói.', 'bot');
        if(_wakeModeEnabled) setTimeout(_startDesktopWakeListening, 500);
      });
    };

    _mediaRecorder.start(100);
    _isRecordingAudio = true;
    _updateMicUi(true);
    sv('chat-status', '🎙️ Đang nghe... (Nói xong chạm lại mic hoặc im lặng 1.5s để gửi)');

    // Tự động phát hiện im lặng bằng Web Audio API để gửi tự động khi nói xong
    try {
      var AudioCtx = window.AudioContext || window.webkitAudioContext;
      if(AudioCtx){
        _manualAudioContext = new AudioCtx();
        var source = _manualAudioContext.createMediaStreamSource(stream);
        var analyser = _manualAudioContext.createAnalyser();
        analyser.fftSize = 256;
        source.connect(analyser);
        var dataArray = new Uint8Array(analyser.frequencyBinCount);

        function checkManualSilence(){
          if(!_isRecordingAudio) return;
          analyser.getByteFrequencyData(dataArray);
          var sum = 0;
          // Tập trung vào dải tần số giọng nói người (100Hz - 3500Hz)
          var speechBins = Math.min(dataArray.length, 36);
          for(var i = 2; i < speechBins; i++){ sum += dataArray[i]; }
          var avg = sum / (speechBins - 2);

          if(avg > 8.0){
            _manualSpeakingDetected = true;
            if(_manualSilenceTimer){ clearTimeout(_manualSilenceTimer); _manualSilenceTimer = null; }
          } else if(_manualSpeakingDetected){
            if(!_manualSilenceTimer){
              _manualSilenceTimer = setTimeout(function(){
                if(_isRecordingAudio && _mediaRecorder && _mediaRecorder.state !== 'inactive'){
                  _mediaRecorder.stop();
                }
                _manualSilenceTimer = null;
              }, 1400); // 1.4s im lặng sau khi nói -> Tự động dừng và gửi
            }
          }
          requestAnimationFrame(checkManualSilence);
        }
        checkManualSilence();
      }
    } catch(e){}
  })
  .catch(function(err){
    _isRecordingAudio = false;
    _updateMicUi(false);
    console.warn('[Microphone] Quyền micro bị từ chối hoặc lỗi:', err);
    var friendly = _MIC_ERROR_VI[err.name] || 'Vui lòng bấm "Cho phép" khi trình duyệt yêu cầu cấp quyền micro.';
    addChatBubble('🎙️ ' + friendly, 'bot');
    if(_wakeModeEnabled) setTimeout(_startDesktopWakeListening, 300);
  });
}

function _chatTimeNow(){
  return new Date().toLocaleTimeString('vi-VN',{hour:'2-digit',minute:'2-digit'});
}

/* ── (ĐÃ BỎ) HỘI THOẠI RẢNH TAY BẰNG GIỌNG NÓI ────────────────────────────
   Trợ lý "Xin chào" (static/js/wake.js) không còn nạp trên dashboard. Các hàm dưới đây giữ lại để toggleMic()
   của khung chat vẫn gọi được — không có PGWake thì chúng không làm gì. */
var _wakeModeEnabled = true;
function _stopWakeListening(){ if(window.PGWake) PGWake.pause('manual-mic'); }
function _startDesktopWakeListening(){ if(window.PGWake) PGWake.resume('manual-mic'); }
function _updateWakeStatusPill(){}

function _applyVoiceAction(action, data){
  if(action === 'camera_on'){
    var btnOn = document.getElementById('btnCamOn');
    if(btnOn) btnOn.classList.add('active');
    if(window.pgSetMode) pgSetMode('software');
    setPill('cpill', 'p-g', 'Camera On');
  }else if(action === 'camera_off'){
    setPill('cpill', 'pill', 'Camera Off');
  }else if(action === 'start_timer'){
    updateTimerDisplay(((data && data.minutes) || 30) * 60);
  }else if(action === 'stop_timer'){
    updateTimerDisplay(null);
  }
}

/* ── HIỆU ỨNG QUÉT TOÀN MÀN HÌNH KHI AI "XUẤT HIỆN" ────────────────────── */
function _playAiAppearEffect(){
  var overlay = document.getElementById('aiWakeOverlay');
  if(!overlay) return;
  overlay.classList.remove('active');
  void overlay.offsetWidth; // ép reflow để có thể phát lại animation liên tiếp
  overlay.classList.add('active');
  setTimeout(function(){ overlay.classList.remove('active'); }, 1600);
}

/* ── MỞ KHUNG CHAT KÈM HIỆU ỨNG NẢY BẬT (khi AI tự xuất hiện do nghe từ khóa) ── */
function _openChatPanelWithBounce(){
  var panel = document.getElementById('chatPanel');
  var bubble = document.getElementById('chatBubble');
  var icon = document.getElementById('chatBubbleIcon');
  if(!panel) return;

  if(!_chatPanelOpen){
    _chatPanelOpen = true;
    panel.classList.add('open');
    if(bubble) bubble.classList.add('panel-open');
    if(icon) icon.textContent = '💬';
    _chatUnreadCount = 0;
    _updateUnreadBadge();
  }
  _bounceChatBubble();

  // Hiệu ứng nảy bật riêng cho khung chat — mạnh và "giật" hơn hiệu ứng mở thông thường
  panel.classList.remove('wake-pop');
  void panel.offsetWidth;
  panel.classList.add('wake-pop');
  panel.addEventListener('animationend', function handler(){
    panel.classList.remove('wake-pop');
    panel.removeEventListener('animationend', handler);
  });

  var log = document.getElementById('chat-log');
  if(log) log.scrollTop = log.scrollHeight;
}

/** fb: {kind:'tutor'|'chat'|'report', subject, topic} → hiện 👍/👎 (chỉ cho câu trả lời của AI). */
function addChatBubble(text, who, imageDataUrl, fb){
  var log = document.getElementById('chat-log');
  if(!log) return;
  var isUser = (who === 'user');

  var row = document.createElement('div');
  row.className = 'chat-row' + (isUser ? ' user' : '');

  var av = document.createElement('div');
  av.className = 'chat-av ' + (isUser ? 'chat-av-user' : 'chat-av-bot');
  av.textContent = isUser ? '🧑' : '🤖';

  var col = document.createElement('div');
  col.className = 'chat-bcol';

  var bubble = document.createElement('div');
  bubble.className = 'chat-bubble ' + (isUser ? 'chat-bubble-user' : 'chat-bubble-bot');
  if(text) bubble.appendChild(document.createTextNode(text));

  if(imageDataUrl){
    var img = document.createElement('img');
    img.className = 'chat-msg-img';
    img.src = imageDataUrl;
    img.onclick = function(){ window.open(imageDataUrl, '_blank'); };
    bubble.appendChild(img);
  }

  // Render công thức toán/hóa (LaTeX, mhchem) đẹp bằng KaTeX — chỉ áp dụng cho tin nhắn bot,
  // vì tin nhắn người dùng thường không chứa LaTeX và cần giữ nguyên văn bản gõ tay.
  if(!isUser) _renderMath(bubble);

  var time = document.createElement('span');
  time.className = 'chat-time';
  time.textContent = _chatTimeNow();

  col.appendChild(bubble);
  col.appendChild(time);
  // ── Priority #1: feedback cho lờ i khuyên của AI ──
  if(!isUser && fb){
    var fbx=document.createElement('div');
    fbx.className='chat-fb';
    fbx.dataset.kind = fb.kind || 'chat';
    fbx.dataset.subject = fb.subject || '';
    fbx.dataset.topic = fb.topic || '';
    fbx.innerHTML='<span class="chat-fb-btn" onclick="sendFeedback(this,true)" title="Câu trả lời này hữu ích">👍 Hữu ích</span>'
                +'<span class="chat-fb-btn" onclick="sendFeedback(this,false)" title="Câu trả lời này chưa hữu ích">👎</span>';
    col.appendChild(fbx);
  }
  row.appendChild(av);
  row.appendChild(col);
  log.appendChild(row);
  log.scrollTop = log.scrollHeight;

  // Bong bóng chat đang đóng và có tin nhắn mới từ bot -> hiện badge số chưa đọc + nảy nhẹ
  if(!isUser && !_chatPanelOpen){
    _chatUnreadCount++;
    _updateUnreadBadge();
    _bounceChatBubble();
  }
}

function showTyping(){
  var log = document.getElementById('chat-log');
  if(!log || document.getElementById('chat-typing-row')) return;
  var row = document.createElement('div');
  row.className = 'chat-typing-row';
  row.id = 'chat-typing-row';
  row.innerHTML = '<div class="chat-av chat-av-bot">🤖</div>'
    + '<div class="chat-typing"><span></span><span></span><span></span></div>';
  log.appendChild(row);
  log.scrollTop = log.scrollHeight;
}

function hideTyping(){
  var row = document.getElementById('chat-typing-row');
  if(row) row.remove();
}

function askChip(el){
  var inp = document.getElementById('chat-input');
  inp.value = el.textContent.replace(/^[^\s]+\s/, ''); // bỏ icon emoji ở đầu
  sendChat();
}

/* ── GỬI HÌNH ẢNH ──────────────────────────────────────────────────────── */
var _pendingImageDataUrl = null;

function onChatImageSelected(evt){
  var file = evt.target.files && evt.target.files[0];
  evt.target.value = ''; // cho phép chọn lại cùng 1 file lần sau
  if(!file) return;
  if(!file.type || file.type.indexOf('image/') !== 0){
    addChatBubble('⚠️ Chỉ hỗ trợ file hình ảnh (jpg, png, webp...).', 'bot');
    return;
  }

  var reader = new FileReader();
  reader.onload = function(e){
    var img = new Image();
    img.onload = function(){
      // Giảm kích thước ảnh lớn xuống tối đa 1280px cạnh dài, để gửi nhanh hơn
      // và giảm token/chi phí gọi model vision.
      var MAX_SIDE = 1280;
      var w = img.width, h = img.height;
      var scale = Math.min(1, MAX_SIDE / Math.max(w, h));
      var canvas = document.createElement('canvas');
      canvas.width = Math.round(w * scale);
      canvas.height = Math.round(h * scale);
      var ctx = canvas.getContext('2d');
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      var quality = file.type === 'image/png' ? undefined : 0.85;
      _pendingImageDataUrl = canvas.toDataURL(file.type === 'image/png' ? 'image/png' : 'image/jpeg', quality);

      var prevWrap = document.getElementById('chat-img-preview-wrap');
      var prevImg = document.getElementById('chat-img-preview');
      prevImg.src = _pendingImageDataUrl;
      prevWrap.classList.add('active');
    };
    img.src = e.target.result;
  };
  reader.readAsDataURL(file);
}

function removePendingImage(){
  _pendingImageDataUrl = null;
  var prevWrap = document.getElementById('chat-img-preview-wrap');
  prevWrap.classList.remove('active');
  document.getElementById('chat-img-preview').src = '';
}

/* ── BONG BÓNG CHAT NỔI (Messenger-style) ─────────────────────────────── */
var _chatPanelOpen = false;
var _chatUnreadCount = 0;

function _bounceChatBubble(){
  var b = document.getElementById('chatBubble');
  if(!b) return;
  b.classList.remove('liquid-pop');
  void b.offsetWidth; // ép trình duyệt reflow để restart animation
  b.classList.add('liquid-pop');
  b.addEventListener('animationend', function handler(){
    b.classList.remove('liquid-pop');
    b.removeEventListener('animationend', handler);
  });
}

/* Tên trợ lý trên khung chat: DeepTutor (gia sư, khi server có DEEPTUTOR_URL) hoặc Groq */
(function(){
  fetch('/api/assistant', {credentials:'same-origin'}).then(function(r){ return r.ok ? r.json() : null; })
    .then(function(d){
      var el = document.getElementById('chatProvider');
      if(el && d && d.provider) el.textContent = d.provider === 'deeptutor' ? '(DeepTutor + Groq)' : '(Groq)';
      // Nút mở giao diện DeepTutor đầy đủ — chỉ nhận địa chỉ http(s)
      var a = document.getElementById('dtOpen');
      if(a && d && /^https?:\/\//i.test(d.web_url || '')){ a.href = d.web_url; a.hidden = false; }
    }).catch(function(){});
})();
function toggleChatPanel(){
  _loadMath().catch(function(){});                     // mở chat → tải sẵn bộ hiện công thức
  var panel = document.getElementById('chatPanel');
  var bubble = document.getElementById('chatBubble');
  var icon = document.getElementById('chatBubbleIcon');
  if(!panel || !bubble) return;

  _bounceChatBubble();
  _chatPanelOpen = !_chatPanelOpen;

  if(_chatPanelOpen){
    panel.classList.add('open');
    bubble.classList.add('panel-open');
    if(icon) icon.textContent = '💬';
    _chatUnreadCount = 0;
    _updateUnreadBadge();
    var inp = document.getElementById('chat-input');
    if(inp) setTimeout(function(){ inp.focus(); }, 200);
    var log = document.getElementById('chat-log');
    if(log) log.scrollTop = log.scrollHeight;
  }else{
    panel.classList.remove('open');
    bubble.classList.remove('panel-open');
    if(icon) icon.textContent = '🤖';
  }
}

function _updateUnreadBadge(){
  var badge = document.getElementById('chatUnreadBadge');
  if(!badge) return;
  if(_chatUnreadCount > 0){
    badge.style.display = 'flex';
    badge.textContent = _chatUnreadCount > 9 ? '9+' : String(_chatUnreadCount);
  }else{
    badge.style.display = 'none';
  }
}

function sendChat(){
  var inp = document.getElementById('chat-input');
  var text = (inp.value || '').trim();
  var imageToSend = _pendingImageDataUrl;
  if(!text && !imageToSend) return;

  // ── Lệnh điều khiển giọng đọc gõ trực tiếp trong khung chat ──────────────
  var voiceCmd = text ? _detectVoiceCommand(text) : null;
  if(voiceCmd === 'mute') _ttsMuted = true;
  if(voiceCmd === 'unmute') _ttsMuted = false;
  if(voiceCmd) _updateTtsButtons();

  // Nếu tin nhắn CHỈ là lệnh bật/tắt giọng đọc (ngắn, không kèm ảnh/câu hỏi khác)
  // -> xử lý ngay tại trình duyệt, không cần gọi API.
  if(voiceCmd && !imageToSend && text.length <= 40){
    inp.value = '';
    addChatBubble(text, 'user');
    addChatBubble(voiceCmd === 'mute'
      ? '🔇 Đã tắt giọng đọc. Gõ "bật giọng nói" bất cứ lúc nào để bật lại.'
      : '🔊 Đã bật lại giọng đọc.', 'bot');
    return;
  }

  inp.value = '';
  removePendingImage();

  addChatBubble(text, 'user', imageToSend);
  sv('chat-status', imageToSend ? 'Đang phân tích ảnh...' : 'Đang trả lời...');
  showTyping();

  return fetch('/api/chat', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({message: text, session_id: _chatSessionId, image: imageToSend || undefined,
                          read_math: !!window._readMathEnabled, mode: _tutorMode})
  })
  .then(function(r){ return r.json(); })
  .then(function(d){
    hideTyping();
    sv('chat-status', 'Sẵn sàng');
    function _cleanText(t){
      if(!t) return '';
      return String(t).replace(/<think>[\s\S]*?<\/think>/gi, '').replace(/<think>[\s\S]*/gi, '').replace(/<\/?think>/gi, '').trim();
    }
    var reply = d.success ? _cleanText(d.reply) : ('Lỗi: ' + (d.error || 'không rõ'));
    var replySpeech = d.success ? _cleanText(d.reply_speech || d.reply) : reply;
    addChatBubble(reply, 'bot', null, d.success ? (d.turn || {kind: 'chat'}) : null);
    speakMixed(replySpeech);
  })
  .catch(function(e){
    hideTyping();
    sv('chat-status', 'Lỗi kết nối');
    addChatBubble('Không thể kết nối tới máy chủ chatbot.', 'bot');
  });
}

/* ── ĐỌC GIỌNG NÓI SONG NGỮ (Việt/Anh liền mạch) ────────────────────────────
   Câu trả lời chat đi qua hàng đợi chung ở khối "GIỌNG ĐỌC CẢNH BÁO TƯ THẾ" (không cắt lời nhắc tư thế).
   Cách đọc cho trôi, không "khựng" khi gặp từ tiếng Anh:
   1. Từ / cụm tiếng Anh NGẮN (< 3 từ: GitHub, file JSON, API…) giữa câu Việt → giọng Việt đọc luôn, theo cách
      người Việt hay nói ("gít háp", "dây sơn", "ây pi ai") — không đổi giọng, không tách câu.
   2. Chỉ cụm tiếng Anh DÀI (≥ 3 từ liền nhau) hoặc câu toàn tiếng Anh mới đổi sang giọng Anh.
   3. Máy có giọng "Multilingual" (Edge: Ava / Andrew / Emma / Brian Multilingual) → cả đoạn hỗn hợp đọc bằng
      MỘT giọng, một lượt, không cắt.
   4. Các đoạn được xếp vào trình duyệt cùng lúc, cùng tốc độ → nối liền, không chờ giữa hai giọng. */
var _ttsMuted = false;           // true = đã tắt giọng đọc (lệnh "không cần đọc" hoặc bấm nút)
var _bilingualVoiceMode = true;  // true = song ngữ tự chuyển giọng | false = một giọng Việt duy nhất
var _TTS_CHAT_RATE = 1.0;        // cùng một tốc độ cho giọng Việt và giọng Anh → chỗ nối không lệch nhịp
var _EN_RUN_MIN = 3;             // cụm tiếng Anh từ 3 từ trở lên mới đổi sang giọng Anh

// Cách người Việt hay đọc các từ / tên tiếng Anh thường gặp (giọng Việt đọc luôn, không đổi giọng)
var _EN_SAY = {
  'groq':'gờ róc', 'postureguard':'pót chờ ga', 'latex':'la tếch', 'katex':'ca tếch', 'markdown':'mác đao',
  'chrome':'crôm', 'edge':'ét', 'openai':'âu pừn ây ai', 'google':'gu gồ', 'github':'gít háp',
  'python':'pai thon', 'javascript':'gia va xcríp', 'windows':'uyn đâu', 'macos':'mác âu ét', 'linux':'li nắc',
  'wifi':'oai phai', 'bluetooth':'blu tút', 'arduino':'a đui nô', 'yolo':'dô lô', 'compound':'com pao',
  'llama':'la ma', 'chatgpt':'chát gi pi ti', 'fastapi':'phát ây pi ai', 'opencv':'âu pừn xi vi',
  'claude':'cờ lốt', 'anthropic':'an thờ róp pích', 'qwen':'quen', 'json':'dây sơn', 'ram':'ram',
  'ok':'ô kê', 'okay':'ô kê', 'file':'phai', 'email':'i meo', 'online':'on lai', 'offline':'óp lai',
  'web':'oép', 'website':'oép sai', 'app':'áp', 'mediapipe':'mê đi a páp', 'render':'ren đơ',
  'deeptutor':'đíp tiu tơ', 'neon':'nê ôn', 'esphome':'i ét pi hôm'
};
// Chữ viết tắt đọc từng chữ cái theo kiểu tiếng Anh quen tai người Việt: API → "ây pi ai"
var _EN_LETTER = {A:'ây',B:'bi',C:'xi',D:'đi',E:'i',F:'ép',G:'gi',H:'ết',I:'ai',J:'giây',K:'cây',L:'eo',M:'em',
  N:'en',O:'âu',P:'pi',Q:'kiu',R:'a',S:'ét',T:'ti',U:'diu',V:'vi',W:'đáp liu',X:'ích',Y:'oai',Z:'dét'};
// Tên riêng luôn coi là tiếng Anh (kể cả khi trông giống một tiếng Việt không dấu)
var _EN_TERMS = ['Groq','PostureGuard','LaTeX','Markdown','KaTeX','Chrome','Edge','OpenAI','Google',
  'GitHub','Python','JavaScript','Windows','MacOS','Linux','WiFi','Bluetooth','Arduino',
  'YOLO','Compound','Llama','GPT','ChatGPT','FastAPI','OpenCV','Claude','Anthropic','Qwen',
  'API','SDK','JSON','HTML','CSS','URL','HTTP','HTTPS','CPU','GPU','RAM','SSD','AI','ML'];
var _EN_TERMS_LOWER = _EN_TERMS.map(function(w){ return w.toLowerCase(); });
// Từ vay mượn viết liền, giọng Việt đọc tự nhiên
var _VI_LOAN = ['camera','video','radio','internet','laptop','piano','pin','gas','taxi','tivi','robot','oxy'];
// Từ tiếng Anh ngắn trùng hình dạng với một tiếng Việt không dấu → xét theo từ đứng cạnh
var _EN_AMBIG = ' a i am an as at be by do go he hi if in is it me my no of oh on or so to up us we you the that can not but get let set ';
var _VI_DIACRITIC = /[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]/i;
var _VI_SYLLABLE = /^(ngh|ng|gh|gi|kh|nh|ph|qu|th|tr|ch|[bcdghklmnprstvx])?[aeiouy]{1,3}(ng|nh|ch|[cmnpt])?$/;

/** 'vi' | 'en' | 'amb' (mơ hồ) | 'num' cho một từ. */
function _wordLangClass(word){
  var lower = word.toLowerCase();
  if(/^\p{N}+$/u.test(word)) return 'num';
  if(_VI_DIACRITIC.test(word)) return 'vi';                       // có dấu tiếng Việt
  if(_EN_TERMS_LOWER.indexOf(lower) !== -1 || _EN_SAY[lower]) return 'en';
  if(/^[A-Z]{2,6}$/.test(word)) return 'en';                      // viết tắt: API, CPU, GPT…
  if(!/^[a-z]+$/i.test(word)) return 'vi';                        // chữ lẫn số / ký tự lạ → giọng Việt
  if(_VI_LOAN.indexOf(lower) !== -1) return 'vi';
  if(_EN_AMBIG.indexOf(' ' + lower + ' ') !== -1) return 'amb';
  return _VI_SYLLABLE.test(lower) ? 'vi' : 'en';                   // không ghép được thành tiếng Việt → tiếng Anh
}

/** Cách giọng Việt đọc một từ tiếng Anh ngắn nằm giữa câu Việt. */
function _viSay(word){
  var k = word.toLowerCase();
  if(_EN_SAY[k]) return _EN_SAY[k];
  if(/^[A-Z]{2,6}$/.test(word)) return word.split('').map(function(c){ return _EN_LETTER[c]; }).join(' ');
  return word;
}

/** Tách văn bản thành các đoạn liền mạch {text, en} — ít đoạn nhất có thể. */
function _splitByLanguage(text){
  var toks = (String(text).match(/[\p{L}\p{N}]+|[^\p{L}\p{N}]+/gu) || [String(text)]).map(function(t){
    var isWord = /[\p{L}\p{N}]/u.test(t);
    return {t: t, word: isWord, cls: isWord ? _wordLangClass(t) : 'sep', brk: !isWord && /[.!?;:\n…]/.test(t)};
  });
  var words = toks.filter(function(x){ return x.word && x.cls !== 'num'; });

  // 1) Câu không có chữ nào mang dấu tiếng Việt, có từ tiếng Anh, từ 3 từ trở lên → cả câu là tiếng Anh
  var sent = [];
  function closeSentence(){
    var ws = sent.filter(function(x){ return x.word && x.cls !== 'num'; });
    var hasEn = ws.some(function(x){ return x.cls === 'en'; });
    var hasMark = ws.some(function(x){ return _VI_DIACRITIC.test(x.t); });
    if(ws.length >= _EN_RUN_MIN && hasEn && !hasMark) ws.forEach(function(x){ x.cls = 'en'; });
    sent = [];
  }
  toks.forEach(function(x){ sent.push(x); if(x.brk) closeSentence(); });
  closeSentence();

  // 2) Từ mơ hồ (a, is, you, the…) theo từ đứng cạnh trong cùng câu: cạnh từ tiếng Anh → tiếng Anh
  function neighbor(i, step){
    for(var j = i + step; j >= 0 && j < toks.length; j += step){
      if(toks[j].brk) return null;
      if(toks[j].word && toks[j].cls !== 'num') return toks[j];
    }
    return null;
  }
  toks.forEach(function(x, i){ if(x.cls === 'amb'){ var p = neighbor(i, -1); if(p && p.cls === 'en') x.cls = 'en'; } });
  for(var i = toks.length - 1; i >= 0; i--){
    if(toks[i].cls === 'amb'){ var n = neighbor(i, 1); toks[i].cls = (n && n.cls === 'en') ? 'en' : 'vi'; }
  }

  // 3) Cụm tiếng Anh liền nhau ngắn hơn _EN_RUN_MIN từ, trong văn bản có tiếng Việt → giọng Việt đọc luôn
  var anyVi = words.some(function(x){ return x.cls === 'vi'; });
  var run = [];
  function closeRun(){
    if(run.length && anyVi && run.length < _EN_RUN_MIN) run.forEach(function(x){ x.t = _viSay(x.t); x.cls = 'vi'; });
    run = [];
  }
  toks.forEach(function(x){
    if(!x.word || x.cls === 'num') return;              // dấu câu, khoảng trắng, số không cắt cụm
    if(x.cls === 'en') run.push(x); else closeRun();
  });
  closeRun();

  // 4) Gộp: dấu câu / khoảng trắng / số đi theo đoạn đang đọc → không có đoạn rỗng, không thêm chỗ ngắt
  var segs = [], cur = null, lead = '';
  toks.forEach(function(x){
    var lang = (x.word && x.cls !== 'num') ? x.cls : null;
    if(!lang){ if(cur) cur.text += x.t; else lead += x.t; return; }
    var en = lang === 'en';
    if(!cur){ cur = {text: lead + x.t, en: en}; return; }
    if(cur.en === en){ cur.text += x.t; return; }
    segs.push(cur); cur = {text: x.t, en: en};
  });
  if(cur) segs.push(cur);
  else if(lead) segs.push({text: lead, en: false});
  return segs;
}

/* ── CHỌN GIỌNG ĐỌC CHẤT LƯỢNG CAO ─────────────────────────────────────
   Trình duyệt thường có nhiều giọng cho cùng 1 ngôn ngữ (giọng hệ thống cũ,
   kỹ thuật số robot, và giọng "Natural/Online/Neural" chất lượng cao hơn
   hẳn). Hàm này chấm điểm ưu tiên để luôn chọn giọng nghe tự nhiên nhất
   có sẵn trên máy, thay vì lấy đại giọng đầu tiên trong danh sách. */
function _pickBestVoice(voices, langPrefix){
  var candidates = voices.filter(function(v){ return v.lang && v.lang.toLowerCase().indexOf(langPrefix) === 0; });
  if(!candidates.length) return null;
  function score(v){
    var n = v.name.toLowerCase();
    var s = 0;
    if(n.indexOf('natural') !== -1) s += 50;      // Windows 11 Natural Voices — chất lượng rất cao
    if(n.indexOf('online') !== -1) s += 40;        // giọng neural chạy trên mây, tự nhiên hơn giọng offline
    if(n.indexOf('neural') !== -1) s += 40;
    if(n.indexOf('google') !== -1) s += 30;        // giọng Google (Chrome) thường tự nhiên hơn giọng hệ điều hành
    if(v.localService === false) s += 15;          // giọng online thường chất lượng cao hơn giọng cài sẵn local
    if(n.indexOf('desktop') !== -1) s -= 10;        // "Desktop" (Microsoft David/Zira Desktop) là giọng robot cũ
    if(v.default) s += 5;
    return s;
  }
  candidates.sort(function(a,b){ return score(b) - score(a); });
  return candidates[0];
}
/** Giọng đa ngôn ngữ (Edge: "Microsoft AvaMultilingual Online (Natural)"…) đọc được cả Việt lẫn Anh trong MỘT lượt. */
function _multilingualVoice(voices){
  var m = (voices || []).filter(function(v){ return /multilingual/i.test(v.name || ''); });
  if(!m.length) return null;
  return _pickBestVoice(m, 'en-us') || _pickBestVoice(m, '') || m[0];
}

var _ttsNoEnglishVoiceWarned = false;
/** Kế hoạch đọc một câu trả lời: danh sách đoạn {text, lang: 'vi' | 'en' | 'multi'}. */
function _ttsPlan(text){
  if(!_bilingualVoiceMode) return [{text: text, lang: 'vi'}];          // "Một giọng": giọng Việt đọc nguyên văn
  var segs = _splitByLanguage(text);
  var joined = segs.map(function(s){ return s.text; }).join('');
  if(!segs.some(function(s){ return s.en; })) return [{text: joined, lang: 'vi'}];
  var vs = window.speechSynthesis ? speechSynthesis.getVoices() : [];
  if(_multilingualVoice(vs)) return [{text: text, lang: 'multi'}];      // một giọng đọc cả hai thứ tiếng
  if(!(_pickBestVoice(vs, 'en-us') || _pickBestVoice(vs, 'en'))){
    if(!_ttsNoEnglishVoiceWarned){ _ttsNoEnglishVoiceWarned = true; console.warn('[Voice] Chưa có voice English, dùng giọng tiếng Việt'); }
    return [{text: joined, lang: 'vi'}];
  }
  return segs.map(function(s){ return {text: s.text, lang: s.en ? 'en' : 'vi'}; });
}

function speakMixed(text){
  if(!window.speechSynthesis || !text) return;
  _ttsStop('chat');                    // câu trả lời mới thay câu cũ; lời nhắc tư thế đang đọc không bị cắt
  if(_ttsMuted) return;
  _ttsEnqueue({kind: 'chat', rate: _TTS_CHAT_RATE, parts: _ttsPlan(String(text))});
}

function toggleTtsMute(){
  _ttsMuted = !_ttsMuted;
  if(_ttsMuted) _ttsStop('chat');
  _updateTtsButtons();
}

function toggleVoiceMode(){
  _bilingualVoiceMode = !_bilingualVoiceMode;
  _updateTtsButtons();
}

/** Nút pill trượt "Bật / Tắt" giọng đọc trong khung chat gọi hàm này. */
function setTtsMuteSwitch(target){
  var wantOff = (target === 'off');
  if(wantOff === _ttsMuted){ _syncTtsMuteSwitcherUI(); return; }
  toggleTtsMute();
}

/** Nút pill trượt "Song ngữ / Một giọng" trong khung chat gọi hàm này. */
function setVoiceModeSwitch(target){
  var wantBilingual = (target === 'bi');
  if(wantBilingual === _bilingualVoiceMode) { _syncVoiceModeSwitcherUI(); return; }
  toggleVoiceMode();
}

/** Đồng bộ vị trí viên nhộng trượt + trạng thái active theo _ttsMuted hiện tại. */
function _syncTtsMuteSwitcherUI(){
  var nav = document.getElementById('ttsMuteSwitcher');
  var btnOn = document.getElementById('ttsBtnOn');
  var btnOff = document.getElementById('ttsBtnOff');
  if(!nav) return;
  nav.classList.toggle('pos-1', _ttsMuted);
  if(btnOn) btnOn.classList.toggle('active', !_ttsMuted);
  if(btnOff) btnOff.classList.toggle('active', _ttsMuted);
}

/** Đồng bộ vị trí viên nhộng trượt + trạng thái active theo _bilingualVoiceMode hiện tại. */
function _syncVoiceModeSwitcherUI(){
  var nav = document.getElementById('voiceModeSwitcher');
  var btnBi = document.getElementById('vmBtnBi');
  var btnMono = document.getElementById('vmBtnMono');
  if(!nav) return;
  nav.classList.toggle('pos-1', !_bilingualVoiceMode);
  if(btnBi) btnBi.classList.toggle('active', _bilingualVoiceMode);
  if(btnMono) btnMono.classList.toggle('active', !_bilingualVoiceMode);
}

function _updateTtsButtons(){
  _syncTtsMuteSwitcherUI();
  _syncVoiceModeSwitcherUI();
}

// ── Nhận diện lệnh giọng nói "không cần đọc" / "đọc lại" ngay trong tin nhắn gõ tay ──
function _stripDiacritics(s){
  return s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/đ/gi, function(m){ return m==='Đ'?'D':'d'; }).toLowerCase();
}
var _MUTE_PHRASES   = ['khong can doc','khong doc nua','tat giong doc','tat giong noi','im lang nhe','ngung doc','dung doc nua','khong doc'];
var _UNMUTE_PHRASES = ['bat giong doc','bat giong noi','doc lai di','can doc lai','doc tiep di','bat tieng'];

/** Trả về 'mute' | 'unmute' | null nếu tin nhắn khớp lệnh điều khiển giọng đọc. */
function _detectVoiceCommand(text){
  var norm = _stripDiacritics(text.trim());
  if(_MUTE_PHRASES.some(function(p){ return norm.indexOf(p) !== -1; })) return 'mute';
  if(_UNMUTE_PHRASES.some(function(p){ return norm.indexOf(p) !== -1; })) return 'unmute';
  return null;
}


/* ── Priority #1: Gửi feedback lưu vào bộ nhớ dài hạn ── */
function sendFeedback(el, useful){
  var box = el.parentElement, ds = box.dataset;
  if(ds.sent) return;
  ds.sent = '1';
  fetch('/api/feedback',{method:'POST',headers:{'Content-Type':'application/json'},credentials:'same-origin',
    body:JSON.stringify({useful:useful, kind:ds.kind||'chat', subject:ds.subject||'', topic:ds.topic||''})})
  .then(function(r){return r.json();})
  .then(function(d){
    if(d.success){
      box.textContent = useful ? '✅ Cảm ơn góp ý của bạn!'
        : (ds.kind === 'tutor' ? '📝 Đã ghi nhận — lần sau gia sư sẽ giảng chậm và kỹ hơn ở chủ đề này.' : '📝 Đã ghi nhận, AI sẽ cải thiện!');
    }else{
      delete ds.sent;
      box.textContent = '⚠️ ' + (d.error || 'Chưa lưu được, thử lại sau nhé.');
    }
  })
  .catch(function(){ delete ds.sent; });
}

/* ── Trợ lý học tập: chế độ, ôn tập trắc nghiệm ─────────────────────────────────── */
var _TUTOR_MODES = {auto:'🎓 Gia sư: Tự động', tutor:'🎓 Gia sư: Luôn bật', chat:'🎓 Gia sư: Tắt'};
var _tutorMode = 'auto';
try{ _tutorMode = localStorage.getItem('pg_tutor_mode') || 'auto'; }catch(e){}
if(!_TUTOR_MODES[_tutorMode]) _tutorMode = 'auto';
function _syncTutorChip(){
  var c = document.getElementById('tutorChip'); if(!c) return;
  c.textContent = _TUTOR_MODES[_tutorMode];
  c.classList.toggle('on', _tutorMode === 'tutor');
}
function cycleTutorMode(){
  _tutorMode = {auto:'tutor', tutor:'chat', chat:'auto'}[_tutorMode] || 'auto';
  try{ localStorage.setItem('pg_tutor_mode', _tutorMode); }catch(e){}
  _syncTutorChip();
  addChatBubble(_tutorMode === 'tutor' ? '🎓 Đã bật gia sư: mọi câu hỏi sẽ được dạy theo từng bước, gợi ý trước khi cho đáp án.'
              : _tutorMode === 'chat' ? '💬 Đã tắt gia sư: trợ lý trả lời ngắn gọn như bình thường.'
              : '🎓 Gia sư tự động: câu hỏi học tập sẽ được gia sư hướng dẫn, câu khác trả lời bình thường.', 'bot');
}
var _lastQuizTopic = '';
/** Tải KaTeX một lần (~350 KB) khi cần: mở khung chat hoặc gặp công thức đầu tiên. Không tải sẵn lúc mở trang. */
var _mathLib = null;
function _loadMath(){
  if(window.renderMathInElement) return Promise.resolve();
  if(_mathLib) return _mathLib;
  var base = 'https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/';
  function js(f){ return new Promise(function(ok, fail){
    var s = document.createElement('script'); s.src = base + f; s.onload = ok; s.onerror = fail; document.head.appendChild(s);
  }); }
  var css = document.createElement('link'); css.rel = 'stylesheet'; css.href = base + 'katex.min.css'; document.head.appendChild(css);
  _mathLib = js('katex.min.js').then(function(){ return js('contrib/mhchem.min.js'); })
    .then(function(){ return js('contrib/auto-render.min.js'); });
  _mathLib.catch(function(){ _mathLib = null; });      // mất mạng → lần sau thử lại
  return _mathLib;
}
function _renderMath(el){
  if(!/\$|\\\(|\\\[/.test(el.textContent)) return;       // không có công thức → khỏi tải thư viện
  _loadMath().then(function(){
    renderMathInElement(el, {
      delimiters: [
        {left: '$$', right: '$$', display: true},
        {left: '\\[', right: '\\]', display: true},
        {left: '$', right: '$', display: false},
        {left: '\\(', right: '\\)', display: false}
      ],
      throwOnError: false
    });
  }).catch(function(e){ console.warn('KaTeX render error:', e); });
}
function startQuiz(){
  var inp = document.getElementById('chat-input');
  var topic = (inp && inp.value || '').trim();
  if(!topic) topic = window.prompt('Bạn muốn ôn chủ đề gì? (vd: Phương trình bậc hai, Thì hiện tại hoàn thành)', _lastQuizTopic) || '';
  topic = topic.trim();
  if(!topic) return;
  if(inp) inp.value = '';
  _lastQuizTopic = topic;
  addChatBubble('📝 Ôn tập: ' + topic, 'user');
  sv('chat-status', 'Gia sư đang soạn đề...'); showTyping();
  fetch('/api/tutor/quiz', {method:'POST', headers:{'Content-Type':'application/json'}, credentials:'same-origin',
                            body: JSON.stringify({topic: topic, n: 5})})
  .then(function(r){ return r.json(); })
  .then(function(d){
    hideTyping(); sv('chat-status', 'Sẵn sàng');
    if(!d.success || !d.quiz){ addChatBubble('⚠️ ' + (d.error || 'Chưa tạo được đề.'), 'bot'); return; }
    _renderQuiz(d.quiz);
  })
  .catch(function(){ hideTyping(); sv('chat-status', 'Sẵn sàng'); addChatBubble('⚠️ Không kết nối được để tạo đề.', 'bot'); });
}
function _renderQuiz(quiz){
  var log = document.getElementById('chat-log'); if(!log) return;
  var row = document.createElement('div'); row.className = 'chat-row';
  var av = document.createElement('div'); av.className = 'chat-av chat-av-bot'; av.textContent = '🎓';
  var col = document.createElement('div'); col.className = 'chat-bcol';
  var box = document.createElement('div'); box.className = 'qz';
  var h = document.createElement('div'); h.className = 'qz-h';
  h.textContent = 'ÔN TẬP · ' + (quiz.subject || '') + (quiz.topic ? ' · ' + quiz.topic : '') + ' · ' + quiz.questions.length + ' câu';
  box.appendChild(h);
  var results = new Array(quiz.questions.length), done = 0;
  quiz.questions.forEach(function(q, qi){
    var wrap = document.createElement('div');
    var qq = document.createElement('div'); qq.className = 'qz-q'; qq.textContent = 'Câu ' + (qi + 1) + ': ' + q.q;
    wrap.appendChild(qq);
    var btns = [];
    q.options.forEach(function(opt, oi){
      var b = document.createElement('button'); b.type = 'button'; b.className = 'qz-o';
      b.textContent = 'ABCD'.charAt(oi) + '. ' + opt;
      b.onclick = function(){
        if(results[qi] !== undefined) return;
        results[qi] = (oi === q.answer); done++;
        btns.forEach(function(x, xi){ x.disabled = true; if(xi === q.answer) x.classList.add('ok'); });
        if(oi !== q.answer) b.classList.add('bad');
        if(q.explain){ var x = document.createElement('div'); x.className = 'qz-x'; x.textContent = '💡 ' + q.explain; wrap.appendChild(x); _renderMath(x); }
        if(done === quiz.questions.length) _finishQuiz(quiz, results, box);
      };
      btns.push(b); wrap.appendChild(b);
    });
    box.appendChild(wrap);
  });
  col.appendChild(box); row.appendChild(av); row.appendChild(col); log.appendChild(row);
  _renderMath(box);
  log.scrollTop = log.scrollHeight;
}
function _finishQuiz(quiz, results, box){
  var ok = results.filter(Boolean).length, n = results.length;
  var s = document.createElement('div'); s.className = 'qz-sum';
  s.textContent = '🏁 Kết quả: đúng ' + ok + '/' + n + (ok === n ? ' — xuất sắc!' : ok >= n * 0.6 ? ' — khá tốt, ôn thêm câu sai nhé.' : ' — mình cùng ôn lại chủ đề này nhé.');
  box.appendChild(s);
  speakVI('Bạn làm đúng ' + ok + ' trên ' + n + ' câu.');
  fetch('/api/tutor/quiz/result', {method:'POST', headers:{'Content-Type':'application/json'}, credentials:'same-origin',
    body: JSON.stringify({subject: quiz.subject, topic: quiz.topic, results: results})}).catch(function(){});
}

/* ── SỐ LIỆU TÓM TẮT TRÊN THẺ BÁO CÁO ─────────────────────────────────────── */
function _wrStats(st){
  var box = document.getElementById('wr-stats'); if(!box) return;
  box.innerHTML = '';
  if(!st || !st.posture) return;
  var p = st.posture;
  [['Ngồi', (p.present_minutes || 0) + ' phút'], ['Điểm TB', p.avg_score == null ? '--' : p.avg_score],
   ['Bị nhắc', (p.alerts || 0) + ' lần']].forEach(function(it){
    var c = document.createElement('span'); c.className = 'wr-stat';
    c.appendChild(document.createTextNode(it[0] + ' '));
    var b = document.createElement('b'); b.textContent = String(it[1]); c.appendChild(b);
    box.appendChild(c);
  });
}

/* ── BIỂU ĐỒ BÁO CÁO TUẦN + XUẤT EXCEL ─────────────────────────────────────────
   Hai biểu đồ riêng (không hai trục): cột chồng phút ngồi đúng / ngồi sai theo ngày; đường điểm TB 0–100.
   Số liệu lấy trực tiếp /api/reports/weekly/stats (kể cả tuần đang diễn ra). Rê chuột / chạm → chú thích. */
var _WR_DAYS = ['T2','T3','T4','T5','T6','T7','CN'], _WR_FULL = ['Thứ Hai','Thứ Ba','Thứ Tư','Thứ Năm','Thứ Sáu','Thứ Bảy','Chủ nhật'];
var _wrRows = [], _wrSeq = 0;
function _svgEl(tag, attrs, parent){
  var e = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for(var k in attrs) e.setAttribute(k, attrs[k]);
  if(parent) parent.appendChild(e);
  return e;
}
function _niceMax(v){
  if(v <= 0) return 20;
  var p = Math.pow(10, Math.floor(Math.log10(v))), n = v / p;
  var step = n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10;
  return step * p;
}
function _wrTopBar(x, y, w, h, r){          // cột bo 4px ở đầu dữ liệu, gốc vuông trên đường đáy
  r = Math.min(r, w / 2, h);
  return 'M'+x+','+(y+h)+'V'+(y+r)+'Q'+x+','+y+' '+(x+r)+','+y+'H'+(x+w-r)+'Q'+(x+w)+','+y+' '+(x+w)+','+(y+r)+'V'+(y+h)+'Z';
}
function _wrTip(i, evt){
  var tip = document.getElementById('wr-tip'), box = document.getElementById('wr-charts');
  if(!tip || !box) return;
  document.querySelectorAll('#wr-charts .hit').forEach(function(h){ h.classList.toggle('on', +h.getAttribute('data-i') === i); });
  if(i < 0){ tip.hidden = true; return; }
  var r = _wrRows[i];
  tip.innerHTML = '<b>' + r.full + ' ' + r.label + '</b><br>'
    + '<i style="background:var(--viz-1)"></i>Ngồi đúng: <b>' + r.good + '</b> phút<br>'
    + '<i style="background:var(--viz-2)"></i>Ngồi sai: <b>' + r.bad + '</b> phút<br>'
    + 'Tổng: <b>' + r.total + '</b> phút · Điểm TB: <b>' + (r.score == null ? '--' : r.score) + '</b>';
  tip.hidden = false;
  var br = box.getBoundingClientRect(), x = (evt.clientX || br.left) - br.left, y = (evt.clientY || br.top) - br.top;
  var left = Math.min(Math.max(x + 14, 0), br.width - tip.offsetWidth - 4);
  if(x + 14 + tip.offsetWidth > br.width) left = Math.max(0, x - tip.offsetWidth - 14);
  tip.style.left = left + 'px';
  tip.style.top = Math.max(0, y - tip.offsetHeight - 10) + 'px';
}
function _wrHits(svg, x0, step, top, h){
  _wrRows.forEach(function(_, i){
    var hit = _svgEl('rect', {'class':'hit', x: x0 + i*step, y: top, width: step, height: h, 'data-i': i, tabindex: 0,
                              'aria-label': _wrRows[i].full + ' ' + _wrRows[i].label}, svg);
    hit.addEventListener('pointermove', function(e){ _wrTip(i, e); });
    hit.addEventListener('pointerleave', function(){ _wrTip(-1); });
    hit.addEventListener('focus', function(){ var b = hit.getBoundingClientRect(); _wrTip(i, {clientX: b.left + b.width/2, clientY: b.top + 20}); });
    hit.addEventListener('blur', function(){ _wrTip(-1); });
  });
}
function _wrDrawBars(){
  var svg = document.getElementById('wr-c1'); if(!svg) return;
  svg.innerHTML = '';
  var W = 560, H = 180, L = 40, R = 8, T = 10, B = 24, pw = W - L - R, ph = H - T - B;
  var max = _niceMax(Math.max.apply(null, _wrRows.map(function(r){ return r.total; })));
  max = Math.ceil(max / 4) * 4;                                // 4 khoảng chia → vạch trục luôn là số nguyên
  for(var k = 0; k <= 4; k++){
    var v = max * k / 4, y = T + ph - ph * k / 4;
    _svgEl('line', {'class': k ? 'g' : 'b', x1: L, x2: W - R, y1: y, y2: y}, svg);
    _svgEl('text', {x: L - 6, y: y + 3, 'text-anchor': 'end'}, svg).textContent = Math.round(v);
  }
  var step = pw / 7, bw = Math.min(36, step * 0.56);
  _wrRows.forEach(function(r, i){
    var x = L + i * step + (step - bw) / 2, hg = ph * r.good / max, hb = ph * r.bad / max, base = T + ph;
    if(hg > 0){
      var yg = base - hg;
      if(hb > 0) _svgEl('rect', {x: x, y: yg, width: bw, height: hg, fill: 'var(--viz-1)'}, svg);
      else _svgEl('path', {d: _wrTopBar(x, yg, bw, hg, 4), fill: 'var(--viz-1)'}, svg);
    }
    if(hb > 0){
      var yb = base - hg - hb, gap = hg > 0 ? 2 : 0;          // khe 2px giữa hai khối chồng
      _svgEl('path', {d: _wrTopBar(x, yb, bw, Math.max(1, hb - gap), 4), fill: 'var(--viz-2)'}, svg);
    }
    _svgEl('text', {x: L + i * step + step / 2, y: H - 8, 'text-anchor': 'middle'}, svg).textContent = r.short;
  });
  _wrHits(svg, L, step, T, ph);
}
function _wrDrawLine(){
  var svg = document.getElementById('wr-c2'); if(!svg) return;
  svg.innerHTML = '';
  var W = 560, H = 150, L = 40, R = 8, T = 10, B = 24, pw = W - L - R, ph = H - T - B;
  for(var k = 0; k <= 4; k++){
    var y = T + ph - ph * k / 4;
    _svgEl('line', {'class': k ? 'g' : 'b', x1: L, x2: W - R, y1: y, y2: y}, svg);
    _svgEl('text', {x: L - 6, y: y + 3, 'text-anchor': 'end'}, svg).textContent = 25 * k;
  }
  var step = pw / 7, pts = [], seg = '';
  _wrRows.forEach(function(r, i){
    var cx = L + i * step + step / 2;
    _svgEl('text', {x: cx, y: H - 8, 'text-anchor': 'middle'}, svg).textContent = r.short;
    if(r.score == null){ seg += ' '; return; }                 // ngày không ngồi → đứt đoạn, không nối qua
    var cy = T + ph - ph * Math.max(0, Math.min(100, r.score)) / 100;
    seg += (seg && seg.slice(-1) !== ' ' ? 'L' : 'M') + cx + ',' + cy;
    pts.push([cx, cy]);
  });
  _svgEl('path', {d: seg.replace(/ +/g, ''), fill: 'none', stroke: 'var(--viz-1)', 'stroke-width': 2,
                  'stroke-linejoin': 'round', 'stroke-linecap': 'round'}, svg);
  pts.forEach(function(p){ _svgEl('circle', {cx: p[0], cy: p[1], r: 4, fill: 'var(--viz-1)', stroke: 'var(--bg2)', 'stroke-width': 2}, svg); });
  _wrHits(svg, L, step, T, ph);
}
function _wrDrawErrors(counts, names){
  var svg = document.getElementById('wr-c3'); if(!svg) return;
  svg.innerHTML = '';
  var items = Object.keys(counts).map(function(k){ return {code: k, n: +counts[k] || 0}; })
    .filter(function(x){ return x.n > 0; }).sort(function(a, b){ return b.n - a.n; }).slice(0, 8);
  var W = 560, L = 150, R = 40, rowH = 26, T = 4;
  if(!items.length){
    svg.setAttribute('viewBox', '0 0 ' + W + ' 40');
    _svgEl('line', {'class': 'b', x1: L, x2: L, y1: 4, y2: 36}, svg);
    _svgEl('text', {x: L + 10, y: 24}, svg).textContent = 'Chưa bị nhắc lần nào';
    return;
  }
  var H = T * 2 + items.length * rowH, pw = W - L - R, max = Math.max.apply(null, items.map(function(x){ return x.n; }));
  svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
  items.forEach(function(it, i){
    var y = T + i * rowH, bh = 16, w = Math.max(2, pw * it.n / max), name = String(names[it.code] || it.code);
    name = name.charAt(0).toUpperCase() + name.slice(1);
    _svgEl('text', {x: L - 8, y: y + bh / 2 + 4, 'text-anchor': 'end'}, svg).textContent = name;
    var r = Math.min(4, w / 2), x = L, yy = y + (rowH - bh) / 2 - 3;
    var bar = _svgEl('path', {d: 'M' + x + ',' + yy + 'H' + (x + w - r) + 'Q' + (x + w) + ',' + yy + ' ' + (x + w) + ',' + (yy + r)
      + 'V' + (yy + bh - r) + 'Q' + (x + w) + ',' + (yy + bh) + ' ' + (x + w - r) + ',' + (yy + bh) + 'H' + x + 'Z', fill: 'var(--viz-1)'}, svg);
    _svgEl('title', {}, bar).textContent = name + ': ' + it.n + ' lần';
    _svgEl('text', {x: x + w + 6, y: yy + bh / 2 + 4}, svg).textContent = it.n;
  });
  _svgEl('line', {'class': 'b', x1: L, x2: L, y1: T, y2: H - T}, svg);
}
function _wrTable(){
  var t = document.getElementById('wr-tbl'); if(!t) return;
  var esc = function(x){ return String(x); };
  t.innerHTML = '<thead><tr><th>Ngày</th><th>Ngồi đúng</th><th>Ngồi sai</th><th>Tổng (phút)</th><th>Điểm TB</th></tr></thead><tbody>'
    + _wrRows.map(function(r){ return '<tr><td>' + esc(r.full + ' ' + r.label) + '</td><td>' + r.good + '</td><td>' + r.bad
      + '</td><td>' + r.total + '</td><td>' + (r.score == null ? '--' : r.score) + '</td></tr>'; }).join('') + '</tbody>';
}
function _wrChart(week){
  var x = document.getElementById('wr-xlsx');
  if(x) x.href = '/api/reports/weekly/export?week=' + encodeURIComponent(week || 'current');
  var seq = ++_wrSeq;
  fetch('/api/reports/weekly/stats?week=' + encodeURIComponent(week || 'current'), {credentials:'same-origin'})
  .then(function(r){ return r.ok ? r.json() : null; })
  .then(function(d){
    if(seq !== _wrSeq || !d || !d.success) return;
    var daily = (d.stats && d.stats.posture && d.stats.posture.daily) || [];
    _wrRows = daily.map(function(dd, i){
      var total = dd.minutes || 0, bad = Math.min(dd.bad_minutes || 0, total), p = dd.day.split('-');
      return {short: _WR_DAYS[i] || '', full: _WR_FULL[i] || '', label: p[2] + '/' + p[1],
              total: total, bad: bad, good: total - bad, score: dd.avg_score};
    });
    var empty = !_wrRows.some(function(r){ return r.total > 0; });
    var em = document.getElementById('wr-empty'); if(em) em.hidden = !empty;   // biểu đồ vẫn hiện (trục 0), chỉ thêm ghi chú
    _wrStats(d.stats); _wrDrawBars(); _wrDrawLine(); _wrTable();
    _wrDrawErrors((d.stats && d.stats.posture && d.stats.posture.error_counts) || {}, d.error_names || {});
  }).catch(function(){});
}
/* ── THANH TAB DASHBOARD ─────────────────────────────────────────────────
   Giám sát (camera + mô hình 3D cạnh nhau) · Báo cáo & đồ thị · Hẹn giờ · Cài đặt.
   Nhớ tab đang mở (localStorage + #hash), phím ← → Home End, chuyển tab thì cuộn về đầu phần đó. */
var _PG_TABS = ['live', 'report', 'timer', 'settings'];
function pgTab(name, opts){
  opts = opts || {};
  if(_PG_TABS.indexOf(name) === -1) name = 'live';
  _PG_TABS.forEach(function(k){
    var t = document.getElementById('tab-' + k), p = document.getElementById('pane-' + k), on = k === name;
    if(t){ t.setAttribute('aria-selected', on ? 'true' : 'false'); t.tabIndex = on ? 0 : -1; }
    if(p) p.hidden = !on;
  });
  try{ localStorage.setItem('pg_tab', name); }catch(e){}
  if(opts.hash !== false && history.replaceState) history.replaceState(null, '', '#' + name);
  if(opts.focus){ var b = document.getElementById('tab-' + name); if(b) b.focus(); }
  if(opts.scroll !== false){
    var bar = document.getElementById('tabbar');
    if(bar && bar.getBoundingClientRect().top < 70) window.scrollTo({top: bar.offsetTop - 64, behavior: 'smooth'});
  }
  if(name === 'report' && typeof _wrChart === 'function'){
    _wrChart('current');
  }
}
function initTabs(){
  var bar = document.getElementById('tabbar'); if(!bar) return;
  bar.addEventListener('click', function(e){
    var b = e.target.closest('.tab'); if(b) pgTab(b.getAttribute('data-tab'));
  });
  bar.addEventListener('keydown', function(e){
    var i = _PG_TABS.indexOf((document.activeElement && document.activeElement.getAttribute('data-tab')) || '');
    if(i === -1) return;
    var j = e.key === 'ArrowRight' ? (i + 1) % _PG_TABS.length : e.key === 'ArrowLeft' ? (i + _PG_TABS.length - 1) % _PG_TABS.length
          : e.key === 'Home' ? 0 : e.key === 'End' ? _PG_TABS.length - 1 : -1;
    if(j === -1) return;
    e.preventDefault(); pgTab(_PG_TABS[j], {focus: true});
  });
  var start = (location.hash || '').slice(1);
  if(_PG_TABS.indexOf(start) === -1){ try{ start = localStorage.getItem('pg_tab') || 'live'; }catch(e){ start = 'live'; } }
  pgTab(start, {hash: false, scroll: false});
  window.addEventListener('hashchange', function(){
    var h = (location.hash || '').slice(1); if(_PG_TABS.indexOf(h) !== -1) pgTab(h, {hash: false});
  });
}
if(document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initTabs); else initTabs();

/* ── Ô CHỌN KIỂU LIQUID GLASS ────────────────────────────────────────────────
   Thay phần hiển thị của <select class="glass-select"> (danh sách gốc của trình duyệt nền trắng, không tô được).
   <select> vẫn ở đó, ẩn: giữ giá trị, sự kiện change, form. Danh sách gắn vào <body> (thẻ .card cắt phần tràn),
   tự mở lên trên khi gần đáy màn hình. Bàn phím: ↑ ↓ Home End Enter Space Esc Tab. */
function glassSelect(sel){
  if(!sel || sel._gs) return sel && sel._gs;
  var wrap = document.createElement('div'); wrap.className = 'gsel';
  sel.parentNode.insertBefore(wrap, sel); wrap.appendChild(sel);
  sel.tabIndex = -1; sel.setAttribute('aria-hidden', 'true');
  var btn = document.createElement('button'); btn.type = 'button'; btn.className = 'gsel-btn';
  btn.setAttribute('aria-haspopup', 'listbox'); btn.setAttribute('aria-expanded', 'false');
  ['aria-label', 'aria-labelledby'].forEach(function(a){ if(sel.getAttribute(a)) btn.setAttribute(a, sel.getAttribute(a)); });
  var val = document.createElement('span'); val.className = 'gsel-val';
  var chev = document.createElement('span'); chev.className = 'gsel-chev'; chev.setAttribute('aria-hidden', 'true');
  btn.appendChild(val); btn.appendChild(chev); wrap.appendChild(btn);
  var panel = document.createElement('div'); panel.className = 'gsel-panel'; panel.setAttribute('role', 'listbox');
  panel.id = 'gsel-' + (sel.id || Math.random().toString(36).slice(2));
  btn.setAttribute('aria-controls', panel.id);
  var list = document.createElement('div'); list.className = 'gsel-list';
  var cols = parseInt(sel.getAttribute('data-cols') || '0', 10);
  if(cols > 1){ list.classList.add('grid'); list.style.gridTemplateColumns = 'repeat(' + cols + ',minmax(0,1fr))'; }
  panel.appendChild(list);
  document.body.appendChild(panel);
  var open = false, active = -1;                     // active = vị trí trong danh sách hiển thị
  list.addEventListener('scroll', fade, {passive: true});

  function fade(){                                    // mép mờ thay cho thanh cuộn
    list.classList.toggle('fade-t', list.scrollTop > 2);
    list.classList.toggle('fade-b', list.scrollTop + list.clientHeight < list.scrollHeight - 2);
  }
  function items(){ return list.children; }
  function posOf(optIndex){                           // chỉ số <option> → vị trí hiển thị
    var it = items();
    for(var p = 0; p < it.length; p++) if(it[p]._i === optIndex) return p;
    return 0;
  }
  function render(){
    var cur = sel.options[sel.selectedIndex];
    val.textContent = cur ? cur.textContent : '';
    val.classList.toggle('ph', !cur || cur.value === '');
    list.innerHTML = '';
    Array.prototype.forEach.call(sel.options, function(op, i){
      if(cols > 1 && op.value === '') return;         // lưới: bỏ ô "— chọn —"
      var d = document.createElement('div');
      d.className = 'gsel-opt' + (op.value === '' ? ' ph' : '');
      d.id = panel.id + '-' + i; d._i = i; d.setAttribute('role', 'option');
      d.setAttribute('aria-selected', i === sel.selectedIndex ? 'true' : 'false');
      d.textContent = op.textContent;
      d.addEventListener('mousedown', function(e){ e.preventDefault(); });   // giữ focus ở nút
      d.addEventListener('click', function(){ choose(i); });
      d.addEventListener('mousemove', function(){ setActive(posOf(i), false); });
      list.appendChild(d);
    });
    if(open) setActive(active < 0 ? posOf(sel.selectedIndex) : active, false);
  }
  function setActive(p, scroll){
    var it = items();
    if(!it.length) return;
    p = Math.max(0, Math.min(it.length - 1, p));
    if(it[active]) it[active].classList.remove('act');
    active = p; it[p].classList.add('act');
    btn.setAttribute('aria-activedescendant', it[p].id);
    if(scroll !== false) it[p].scrollIntoView({block: 'nearest'});
  }
  function place(){
    var r = btn.getBoundingClientRect(), vh = window.innerHeight;
    var w = Math.max(r.width, cols > 1 ? Math.min(320, window.innerWidth - 16) : 160);
    var want = Math.min(300, list.scrollHeight + 14), below = vh - r.bottom - 10, above = r.top - 10;
    var up = below < Math.min(want, 180) && above > below;
    panel.classList.toggle('up', up);
    panel.style.left = Math.max(8, Math.min(r.left, window.innerWidth - w - 8)) + 'px';
    panel.style.width = w + 'px';
    if(up){ panel.style.top = ''; panel.style.bottom = (vh - r.top + 6) + 'px'; panel.style.maxHeight = Math.min(300, above) + 'px'; }
    else { panel.style.bottom = ''; panel.style.top = (r.bottom + 6) + 'px'; panel.style.maxHeight = Math.min(300, below) + 'px'; }
    fade();
  }
  function show(){
    if(open) return;
    open = true; active = -1; render();
    wrap.classList.add('open'); btn.setAttribute('aria-expanded', 'true');
    place(); setActive(posOf(sel.selectedIndex)); fade();
    requestAnimationFrame(function(){ if(open) panel.classList.add('show'); });   // đã đóng ngay (phím nhanh) → không hiện lại
  }
  function hide(){
    if(!open) return;
    open = false; wrap.classList.remove('open'); btn.setAttribute('aria-expanded', 'false');
    panel.classList.remove('show'); btn.removeAttribute('aria-activedescendant');
  }
  function choose(i){
    if(i !== sel.selectedIndex){ sel.selectedIndex = i; sel.dispatchEvent(new Event('change', {bubbles: true})); }
    render(); hide(); btn.focus();
  }
  btn.addEventListener('click', function(){ open ? hide() : show(); });
  btn.addEventListener('keydown', function(e){
    var n = items().length, k = e.key, row = cols > 1 ? cols : 1;
    var step = {ArrowDown: row, ArrowUp: -row, ArrowRight: cols > 1 ? 1 : 0, ArrowLeft: cols > 1 ? -1 : 0}[k];
    if(step !== undefined && (step !== 0 || k === 'ArrowDown' || k === 'ArrowUp')){
      if(step === 0) return;
      e.preventDefault();
      if(!open){ show(); return; }
      setActive((active < 0 ? posOf(sel.selectedIndex) : active) + step);
    }else if(k === 'Enter' || k === ' '){
      e.preventDefault();
      if(open && active >= 0 && items()[active]) choose(items()[active]._i); else show();
    }else if(open && (k === 'Home' || k === 'End')){
      e.preventDefault(); setActive(k === 'Home' ? 0 : n - 1);
    }else if(k === 'Escape' || k === 'Tab'){
      hide();
    }
  });
  document.addEventListener('pointerdown', function(e){
    if(open && !wrap.contains(e.target) && !panel.contains(e.target)) hide();
  });
  window.addEventListener('resize', function(){ if(open) place(); });
  window.addEventListener('scroll', function(e){ if(open && !panel.contains(e.target)) hide(); }, true);
  sel.addEventListener('change', render);
  sel._gs = {refresh: render, open: show, close: hide};
  render();
  return sel._gs;
}
function gsRefresh(id){ var s = document.getElementById(id); if(s && s._gs) s._gs.refresh(); }
Array.prototype.forEach.call(document.querySelectorAll('select.glass-select'), glassSelect);

_syncTutorChip();
_wrChart('current');

/* ── Priority #2: Báo cáo sức khỏe 7 ngày từ GROQ ── */
function askHealthReport(){
  sv('chat-status','Đang tổng hợp báo cáo 7 ngày...');
  showTyping();
  fetch('/api/health/report')
  .then(function(r){return r.json();})
  .then(function(d){
    hideTyping(); sv('chat-status','Sẵn sàng');
    if(d.success && d.report){
      addChatBubble('📈 BÁO CÁO SỨC KHỎE 7 NGÀY\n\n'+d.report,'bot',null,{kind:'report'});
      speakMixed('Đây là báo cáo sức khỏe 7 ngày của bạn. '+d.report);
    }else{
      addChatBubble('⚠️ Chưa có đủ dữ liệu trong 7 ngày qua. Hãy tiếp tục sử dụng để AI học được thói quen của bạn nhé!','bot');
    }
  })
  .catch(function(){
    hideTyping(); sv('chat-status','Sẵn sàng');
    addChatBubble('⚠️ Không lấy được báo cáo sức khỏe. Thử lại sau nhé!','bot');
  });
}

/* ── TIMER ──────────────────────────────────────────────────── */
var timerInterval=null;
function updateTimerDisplay(remaining){
  var el=document.getElementById('timer-display');
  if(!el)return;
  if(remaining===null||remaining===undefined||remaining<0){
    el.textContent='--:--';
    return;
  }
  var hours = Math.floor(remaining / 3600);
  var mins = Math.floor((remaining % 3600) / 60);
  var secs = remaining % 60;
  
  if (hours > 0) {
    el.textContent=String(hours).padStart(2,'0')+':'+String(mins).padStart(2,'0')+':'+String(secs).padStart(2,'0');
  } else {
    el.textContent=String(mins).padStart(2,'0')+':'+String(secs).padStart(2,'0');
  }
}

function startTimer(){
  var hours = parseInt(document.getElementById('timer-hours').value) || 0;
  var minutes = parseInt(document.getElementById('timer-minutes-input').value) || 0;
  
  var totalMinutes = (hours * 60) + minutes;
  
  if (totalMinutes <= 0) {
    alert('Vui lòng nhập thời gian lớn hơn 0!');
    return;
  }
  if (totalMinutes > 1440) {
    alert('Thời gian tối đa là 24 giờ!');
    return;
  }
  
  fetch('/api/timer/start',{
    method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({hours: hours, minutes: minutes})
  }).then(function(r){return r.json();}).then(function(d){
    if(d.success){
      // Không đếm ngược bằng setInterval riêng nữa: server đẩy timer_remaining qua SSE mỗi giây
      updateTimerDisplay(totalMinutes*60);
    }
  }).catch(function(e){console.error('Start timer failed:',e);});
}

function stopTimer(){
  fetch('/api/timer/stop',{method:'POST'})
    .then(function(r){return r.json();}).then(function(d){
      if(d.success) updateTimerDisplay(null);
    }).catch(function(e){console.error('Stop timer failed:',e);});
}

/* ── HELPERS ─────────────────────────────────────────────────── */
// Chỉ ghi DOM khi giá trị thực sự đổi → tránh layout/paint thừa mỗi bản tin
function sv(id,v){var e=document.getElementById(id);if(!e)return;var s=String(v);if(e.textContent!==s)e.textContent=s;}
function setPill(id,cls,txt){
  var el=document.getElementById(id); if(!el)return;
  var c=(cls==='pill')?'pill':'pill '+cls;
  if(el.className!==c) el.className=c;
  var sp=el.querySelector('span:last-child'); if(sp&&sp.textContent!==txt)sp.textContent=txt;
  if(el.title!==txt) el.title=txt;          // điện thoại chỉ còn icon → chữ đầy đủ ở tooltip
}
function setMet(id,bid,val,thr){
  var el=document.getElementById(id),bar=document.getElementById(bid); if(!el||!bar)return;
  var v=Math.abs(parseFloat(val)||0), tx=v.toFixed(1)+'°';
  if(el.textContent===tx&&el._thr===thr) return;
  el._thr=thr; el.textContent=tx;
  var pct=Math.min(100,(v/thr)*100); bar.style.width=pct+'%';
  if(pct<60){el.className='mc-v mv-ok';bar.style.background='var(--c2)';}
  else if(pct<90){el.className='mc-v mv-w';bar.style.background='var(--c4)';}
  else{el.className='mc-v mv-b';bar.style.background='var(--c3)';}
}
function setScore(n){
  n=Math.max(0,Math.min(100,parseInt(n)||0));
  if(n===setScore._n) return;
  setScore._n=n;
  var circ=document.getElementById('src'),num=document.getElementById('srn'),sub=document.getElementById('srsub');
  if(circ)circ.style.strokeDashoffset=251*(1-n/100);
  if(num)num.textContent=n;
  if(n>=80){if(circ)circ.style.stroke='var(--c2)';if(num)num.style.color='var(--c2)';if(sub)sub.textContent='TƯ THẾ TỐT ✓';}
  else if(n>=50){if(circ)circ.style.stroke='var(--c4)';if(num)num.style.color='var(--c4)';if(sub)sub.textContent='CẦN CHÚ Ý ⚠';}
  else{if(circ)circ.style.stroke='var(--c3)';if(num)num.style.color='var(--c3)';if(sub)sub.textContent='TƯ THẾ XẤU ✗';}
  sv('m-sc',n); var mb=document.getElementById('mb-sc');
  if(mb){mb.style.width=n+'%';mb.style.background=n>=80?'var(--c2)':n>=50?'var(--c4)':'var(--c3)';}
  if(window._set3D)window._set3D(n);
  sv('h-sc',n);
}
function setAlert(bad,reason){
  var k=bad+'|'+(reason||''); if(k===setAlert._k) return; setAlert._k=k;
  var b=document.getElementById('ab');if(!b)return;
  var ic=b.querySelector('.ab-ic'),t=document.getElementById('abt'),s=document.getElementById('abs');
  if(bad==='attention'){b.className='ab ab-warn';if(ic)ic.textContent='👀';if(t){t.textContent='Cần chú ý';t.style.color='var(--c4)';}if(s)s.textContent=reason||'Tư thế chưa phù hợp, đang theo dõi thêm';return;}
  if(bad){b.className='ab ab-bad';if(ic)ic.textContent='⚠️';if(t){t.textContent='Sai tư thế!';t.style.color='var(--c3)';}if(s)s.textContent=reason||'Vui lòng điều chỉnh tư thế';}
  else{b.className='ab ab-ok';if(ic)ic.textContent='✅';if(t){t.textContent='Tư thế tốt';t.style.color='var(--c2)';}if(s)s.textContent=reason||'Không phát hiện lỗi tư thế';}
}
var alertHist=[],prevSt=null;
function addHist(r){
  alertHist.unshift({r:r,t:new Date().toLocaleTimeString('vi-VN')});
  if(alertHist.length>25)alertHist.pop();
  var el=document.getElementById('hist');
  var esc=function(x){return String(x).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});};
  if(el)el.innerHTML=alertHist.map(function(h){return '<div class="hi"><span style="font-size:14px">⚠️</span><span class="hi-r">'+esc(h.r)+'</span><span class="hi-t">'+h.t+'</span></div>';}).join('');
  sv('h-cnt',alertHist.length+' cảnh báo');
}
function syncSl(sid,vid,val,u){if(val==null)return;var e=document.getElementById(sid);if(e)e.value=val;var v=document.getElementById(vid);if(v)v.textContent=val+u;}

/* ── API CAMERA CONTROLS (TỨC THÌ 0MS - KHÔNG DELAY) ─────────── */
function camCtrl(action){
  var btnOn=document.getElementById('btnCamOn');
  var btnOff=document.getElementById('btnCamOff');
  
  // Optimistic UI Update tức thì trong 0 mili-giây
  if(action==='on'){
    if(btnOn) { btnOn.classList.add('active'); btnOn.style.opacity='1'; }
    if(btnOff) { btnOff.classList.remove('active'); }
    setPill('cpill','p-g','Camera On');
  }else if(action==='off'){
    if(btnOff) { btnOff.classList.add('active'); btnOff.style.opacity='1'; }
    if(btnOn) { btnOn.classList.remove('active'); }
    setPill('cpill','pill','Camera Off');
  }

  // Bản cloud (camera trình duyệt): mở/tắt webcam NGAY trong thao tác bấm (Safari/iOS yêu cầu)
  if(window.PGCam && window._pgCameraSource === 'browser'){
    if(action==='on') PGCam.start(); else if(action==='off') PGCam.stop();
  }
  fetch('/api/camera/'+action,{method:'POST'})
    .then(function(r){return r.json();})
    .then(function(d){
      if(d.success){
        console.log('Camera '+action+' success');
      }
    })
    .catch(function(e){console.error('Camera '+action+' failed:',e);});
}

function saveSettings(){
  var d={
    head_tilt:parseFloat(document.getElementById('sl-hd').value),
    hunch_angle:parseFloat(document.getElementById('sl-hn').value),
    shoulder_tilt:parseFloat(document.getElementById('sl-sh').value),
    trunk_lean:parseFloat(document.getElementById('sl-tr').value),
    hip_tilt:parseFloat(document.getElementById('sl-hp').value),
    elbow_max:parseFloat(document.getElementById('sl-el').value),
    required_duration:parseFloat(document.getElementById('sl-du').value),
    cooldown_sec:parseFloat(document.getElementById('sl-cd').value),
    alert_score_threshold:parseFloat(document.getElementById('sl-as').value),
    attention_sec:parseFloat(document.getElementById('sl-at').value),
    alert_hold_sec:parseFloat(document.getElementById('sl-ah').value),
    alert_in_manual:document.getElementById('sl-am').checked?1:0
  };
  fetch('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)})
    .then(function(r){return r.json();}).then(function(){
      var b=document.querySelector('.btn-sv');
      if(b){b.textContent='✅ Da luu!';setTimeout(function(){b.textContent='💾 Lưu Tất Cả Ngưỡng';},2000);}
    }).catch(function(){});
}

/* ── POLLING ─────────────────────────────────────────────────── */
function startPolling(){
  var synced=false, pending=null, rafId=0, fallbackTimer=null;
  // Gộp mọi cập nhật DOM vào một requestAnimationFrame
  function schedule(d){ pending=d; if(!rafId) rafId=requestAnimationFrame(function(){ rafId=0; var x=pending; pending=null; if(x) apply(x); }); }
  function pollOnce(){
    if(document.hidden) return;
    fetch('/api/stats',{credentials:'same-origin'}).then(function(r){
      if(r.status===401){ location.replace('/login'); throw new Error('401'); }   // bản cloud: phiên hết hạn
      return r.json();
    }).then(schedule).catch(function(){});
  }
  function startFallback(){ if(!fallbackTimer) fallbackTimer=setInterval(pollOnce,1000); }
  function stopFallback(){ if(fallbackTimer){ clearInterval(fallbackTimer); fallbackTimer=null; } }
  if(window.EventSource){
    var es=new EventSource('/api/events');
    es.onmessage=function(e){ stopFallback(); try{ schedule(JSON.parse(e.data)); }catch(err){} };
    es.onerror=function(){ startFallback(); };   // EventSource tự kết nối lại; trong lúc đó poll 1s/lần
  }else{
    startFallback();
  }
  pollOnce();

  function apply(d){
    {
      var m=d.last_metrics||{}, s=d.sensor||{};
      var bad=(d.last_status==='BAD_POSTURE'), camOn=d.camera_active;
      
      if(d.alert && d.alert.seq !== window._pgAlertSeq){
        if(window._pgAlertSeq !== undefined) _onPostureEvent(d.alert);
        window._pgAlertSeq = d.alert.seq;
      }else if(d.alert === null && window._pgAlertSeq === undefined){ window._pgAlertSeq = 0; }
      window._pgCameraSource = d.camera_source;
      if(window.PGCam) PGCam.onStats(d);
      if(d.device){
        // Bản cloud: hiện máy đang điều khiển (mã máy · IP) + bấm để đăng xuất
        var dp=document.getElementById('devpill');
        if(dp && dp.style.display==='none') dp.style.display='';
        sv('devpt', d.device.id);
        window._pgDeviceId = d.device.id;
      }
      if(d.edge_online===false && d.camera_source!=='browser'){
        // Bản cloud: PC Mini tắt → không phải lỗi, chỉ là camera chờ
        setPill('cpill','pill','PC Mini đang tắt');
        camOn=false;
      }else{
        setPill('cpill',camOn?'p-g':'pill',camOn?'Camera On':'Camera Off');
      }
      setPill('spill',bad?'p-r':camOn?'p-g':'pill',bad?'SAI TƯ THẾ':camOn?'Tốt':'Chờ...');
      var btnOn=document.getElementById('btnCamOn');
      var btnOff=document.getElementById('btnCamOff');
      if(btnOn){ btnOn.classList.add('active'); btnOn.style.opacity=''; }
      if(btnOff){ btnOff.classList.add('active'); btnOff.style.opacity=''; }

      // Banner: câu cảnh báo theo điểm (có hướng trái/phải) khi đang có đợt sai; lịch sử ghi mỗi đợt một lần
      var warn=!!d.warning_active;
      // Thời gian duy trì tư thế sai: < 5 s tiếp tục theo dõi · 5–15 s cần chú ý · > 15 s cảnh báo
      var stage=d.posture_stage, held=d.bad_hold_sec||0;
      if(warn||stage==='alert') setAlert(true,(warn&&d.alert_text)||d.last_reason);
      else if(stage==='attention') setAlert('attention','Tư thế chưa phù hợp '+Math.floor(held)+' giây — ngồi thẳng lại trước khi bị nhắc nhé');
      else if(stage==='ok') setAlert(false,held>0?'Đang theo dõi tư thế…':(Date.now()<_pgGoodUntil?_pgGoodText:''));
      else if(bad) setAlert(true,d.last_reason);                       // server cũ (chưa có posture_stage)
      else setAlert(false,Date.now()<_pgGoodUntil?_pgGoodText:'');
      if('warning_active' in d){
        // Mỗi câu nhắc mới (kể cả đổi kiểu sai giữa đợt: nghiêng phải → nghiêng trái) ghi một dòng lịch sử
        if(warn&&(!_pgPrevWarn||(d.alert_text&&d.alert_text!==_pgPrevText))) addHist(d.alert_text||d.last_reason||'Sai tư thế');
        _pgPrevText=warn?(d.alert_text||''):'';
      }else if(bad&&prevSt!=='BAD_POSTURE'){       // server cũ (chưa có cảnh báo theo điểm)
        addHist(d.last_reason||'Sai tu the'); if(!d.alert && !('alert' in d)) speakAlert(d.last_reason);
      }
      _pgPrevWarn=warn;
      prevSt=d.last_status;
      setScore(m.posture_score!=null?m.posture_score:100);
      if(window._setPostureMetrics)window._setPostureMetrics(m,m.posture_score!=null?m.posture_score:100);
      setMet('m-hd','mb-hd',m.head_tilt_deg,25); setMet('m-nk','mb-nk',m.neck_angle_deg,30);
      setMet('m-sh','mb-sh',m.shoulder_tilt_deg,20); setMet('m-tr','mb-tr',m.trunk_lean_deg,20);
      setMet('m-hp','mb-hp',m.hip_tilt_deg,15); setMet('m-el','mb-el',m.elbow_angle_l_deg,160);
      setMet('m-er','mb-er',m.elbow_angle_r_deg,160);
      sv('ov-sc','SCORE: '+(m.posture_score!=null?m.posture_score:'--'));
      sv('ov-dur','DUR: '+(d.bad_duration_sec||0)+'s');
      sv('st-fr',d.total_frames||0); sv('st-bd',d.total_bad_postures||0);
      sv('st-al',d.total_alerts||0); sv('st-du',(d.bad_duration_sec||0)+'s');
      sv('h-fr',d.total_frames||0); sv('h-al',d.total_alerts||0);
      sv('ft-st',camOn?(bad?'⚠ Sai tu the':'✓ Dang giam sat'):'Chờ bật camera...');
      sv('mc-st',bad?'⚠ SAI TƯ THẾ':'✓ ỔN ĐỊNH');
      
      if(d.timer_active!==undefined && d.timer_remaining!==undefined){
        updateTimerDisplay(d.timer_active ? d.timer_remaining : null);
      }
      if(window.pgOnStats) pgOnStats(d);       // chế độ 1 / 2 + kết quả phiên học (static/js/pgmode.js)
      
      if(d.settings && window._pgSetThresholds) window._pgSetThresholds(d.settings);
      if(!synced&&d.settings){
        synced=true; var sl=d.settings;
        syncSl('sl-hd','v-hd',sl.head_tilt,'°'); syncSl('sl-hn','v-hn',sl.hunch_angle,'°');
        syncSl('sl-sh','v-sh',sl.shoulder_tilt,'°'); syncSl('sl-tr','v-tr',sl.trunk_lean,'°');
        syncSl('sl-hp','v-hp',sl.hip_tilt,'°'); syncSl('sl-el','v-el',sl.elbow_max,'°');
        syncSl('sl-du','v-du',sl.required_duration,'s'); syncSl('sl-cd','v-cd',sl.cooldown_sec,'s');
        syncSl('sl-as','v-as',sl.alert_score_threshold,''); syncSl('sl-ah','v-ah',sl.alert_hold_sec,'s'); syncSl('sl-at','v-at',sl.attention_sec,'s');
        var am=document.getElementById('sl-am'); if(am&&sl.alert_in_manual!=null) am.checked=sl.alert_in_manual>=0.5;
      }
    }
  }

  // Tự động duy trì và kết nối lại Video Stream trên Điện thoại / Tablet khi đổi tab hoặc mạng chập chờn
  var vf = document.getElementById('vf');
  if(vf){
    var vfReconnectTimer = null;
    // Dự phòng: trình duyệt/webview không hiển thị được MJPEG → tải ảnh tĩnh ~5 khung/giây
    // Chống chớp: chỉ tải khi khung đổi (?since → 204), giải mã xong trong bộ nhớ rồi mới thay vào <img>
    var snapMode = false, snapBusy = false, snapId = null, snapUrl = null, snapDelay = 200;
    function snapLoop(){
      if(!snapMode) return;
      if(!document.hidden && !snapBusy && !window._pgLocalVideo){
        snapBusy = true;
        fetch('/api/current_frame' + (snapId !== null ? '?since=' + snapId : ''), {cache: 'no-store'})
          .then(function(r){
            snapDelay = 200;
            if(r.status === 204 || !r.ok) return null;
            snapId = r.headers.get('X-Frame-Id');
            return r.blob();
          })
          .then(function(blob){
            if(!blob) return;
            var url = URL.createObjectURL(blob), im = new Image();
            im.src = url;
            return (im.decode ? im.decode() : Promise.resolve()).then(function(){
              vf.src = url;
              if(snapUrl) URL.revokeObjectURL(snapUrl);
              snapUrl = url;
            });
          })
          .catch(function(){ snapDelay = Math.min(5000, snapDelay * 2); })   // mất mạng → giãn nhịp
          .then(function(){ snapBusy = false; });
      }
      setTimeout(snapLoop, snapDelay);
    }
    function reconnectVideoStream(){
      if(!vf || snapMode) return;
      vf.src = (vf.getAttribute('data-stream') || '/video_feed') + '?t=' + Date.now();
    }
    // Canh chừng: 2 lần liên tiếp (cách 3s) thấy MJPEG chưa có khung hình khi tab đang hiện → ảnh tĩnh
    var mjpegMisses = 0;
    var mjpegWatch = setInterval(function(){
      if(snapMode){ clearInterval(mjpegWatch); return; }
      if(document.hidden) return;
      mjpegMisses = vf.naturalWidth ? 0 : mjpegMisses + 1;
      if(mjpegMisses >= 2){
        console.info('[Video] MJPEG không hiển thị được → chuyển sang chế độ ảnh tĩnh');
        snapMode = true; vf.onerror = null; clearInterval(mjpegWatch); snapLoop();
      }
    }, 3000);
    reconnectVideoStream();   // gắn luồng video SAU khi trang đã hiển thị
    // Máy này đang tự hiển thị webcam (giữ camera) → ngắt luồng từ server; trả camera → nối lại để xem
    window.addEventListener('pg-local-video', function(e){
      if(snapMode) return;                       // chế độ ảnh tĩnh tự kiểm tra cờ _pgLocalVideo
      if(e.detail){ vf.onerror = null; vf.src = 'data:,'; }
      else{
        vf.onerror = function(){ if(vfReconnectTimer) clearTimeout(vfReconnectTimer); vfReconnectTimer = setTimeout(reconnectVideoStream, 1000); };
        reconnectVideoStream();
      }
    });
    vf.onerror = function(){
      if(vfReconnectTimer) clearTimeout(vfReconnectTimer);
      vfReconnectTimer = setTimeout(reconnectVideoStream, 1000);
    };
    // Ẩn tab → ngắt luồng MJPEG (server ngừng encode khi không còn người xem); hiện lại → nối lại
    document.addEventListener('visibilitychange', function(){
      if(snapMode) return;          // chế độ ảnh tĩnh tự dừng khi tab ẩn
      if(document.hidden){ vf.onerror=null; vf.src='data:,'; }
      else{
        vf.onerror=function(){ if(vfReconnectTimer) clearTimeout(vfReconnectTimer); vfReconnectTimer=setTimeout(reconnectVideoStream,1000); };
        reconnectVideoStream();
      }
    });
  }
}
</script>
<!-- ── BẢNG "MÁY NÀY": tài khoản, mã máy (cho ESP32 / PC Mini), link xem cho người khác ── -->
<div id="devPanel" role="dialog" aria-modal="true" aria-labelledby="dpTitle" onclick="if(event.target===this)closeDevicePanel()">
  <div class="dp-box">
    <div class="dp-h"><span id="dpTitle">🖥️ Máy này</span><button class="dp-x" type="button" onclick="closeDevicePanel()" aria-label="Đóng">×</button></div>
    <div class="dp-sec" id="acctSec">
      <div class="dp-t">Tài khoản</div>
      <div class="dp-s" id="acctState">Đang tải...</div>
      <div class="dp-row" id="acctMake" hidden><a class="dp-btn" href="/login?claim=1">Tạo tài khoản cho máy này (giữ mã máy)</a></div>
      <div id="acctPw" hidden>
        <input class="dp-in" id="pwOld" type="password" placeholder="Mật khẩu hiện tại" autocomplete="current-password" maxlength="128">
        <input class="dp-in" id="pwNew" type="password" placeholder="Mật khẩu mới (ít nhất 8 ký tự)" autocomplete="new-password" maxlength="128">
        <div class="dp-row"><button class="dp-btn" type="button" onclick="changePassword()">Đổi mật khẩu</button></div>
        <div class="dp-msg" id="pwMsg" role="status"></div>
      </div>
    </div>
    <div class="dp-sec">
      <div class="dp-t">Mã máy</div>
      <div class="dp-s">Điền mã này vào <b>SECRET_DEVICE_ID</b> (secrets.h) của ESP32 và <b>DEVICE_ID</b> (.env) của PC Mini.
        Điện thoại, máy tính khác của bạn: đăng nhập cùng tài khoản là vào đúng máy này.</div>
      <div class="dp-id"><code id="dpId">--</code><button class="dp-btn" type="button" onclick="copyDeviceId()">Sao chép</button></div>
    </div>
    <div class="dp-sec" id="shareSec">
      <div class="dp-t">Chia sẻ cho người khác xem</div>
      <div class="dp-s">Gửi link hoặc cho quét QR để bố mẹ, thầy cô xem tư thế, video và báo cáo — không cần tài khoản,
        không điều khiển được máy. Link dùng tới khi bạn bấm Tắt chia sẻ.</div>
      <div id="shareOn" hidden>
        <div id="shareQr"></div>
        <div class="dp-id"><code id="shareUrl" class="dp-url"></code><button class="dp-btn" type="button" onclick="copyShareLink()">Sao chép</button></div>
        <div class="dp-row">
          <button class="dp-btn" type="button" onclick="setShare(true, true)">Đổi link</button>
          <button class="dp-btn dng" type="button" onclick="setShare(false)">Tắt chia sẻ</button>
        </div>
      </div>
      <div class="dp-row" id="shareOff"><button class="dp-btn pri" type="button" onclick="setShare(true)">Tạo link xem</button></div>
      <div class="dp-msg" id="shareMsg" role="status"></div>
      <div class="dp-msg" id="dpMsg" role="status"></div>
    </div>
    <div class="dp-sec">
      <div class="dp-row">
        <a class="dp-btn" href="/login">Mở tài khoản khác</a>
        <button class="dp-btn dng" type="button" onclick="logoutDevice()">Đăng xuất</button>
      </div>
    </div>
  </div>
</div>
<script>
var _qrLibLoading = null;
function _loadQrLib(){
  if(window.qrcode) return Promise.resolve();
  if(!_qrLibLoading) _qrLibLoading = new Promise(function(ok, fail){
    var s = document.createElement('script');
    s.src = 'https://cdnjs.cloudflare.com/ajax/libs/qrcode-generator/1.4.4/qrcode.min.js';
    s.onload = ok; s.onerror = function(){ _qrLibLoading = null; fail(); }; document.head.appendChild(s);
  });
  return _qrLibLoading;
}
function openDevicePanel(){
  document.getElementById('devPanel').classList.add('open');
  fetch('/api/me',{credentials:'same-origin'}).then(function(r){return r.json();}).then(function(me){
    pgApplyAccount(me);
    sv('dpId', me.id);
    if(me.account) loadShare(); else _showShare(null, 'Tạo tài khoản cho máy này trước rồi mới chia sẻ được.');
  }).catch(function(){});
}
function closeDevicePanel(){
  document.getElementById('devPanel').classList.remove('open');
}
function copyDeviceId(){
  var id = document.getElementById('dpId').textContent;
  (navigator.clipboard ? navigator.clipboard.writeText(id) : Promise.reject()).then(function(){
    sv('dpMsg', '📋 Đã sao chép mã máy ' + id);
  }).catch(function(){ sv('dpMsg', 'Mã máy: ' + id + ' (sao chép thủ công)'); });
}
/* ── LINK XEM: một link cố định cho người khác xem, dùng tới khi tắt ── */
function _showShare(url, note){
  document.getElementById('shareOn').hidden = !url;
  document.getElementById('shareOff').hidden = !!url;
  sv('shareUrl', url || '');
  sv('shareMsg', note || '');
  var box = document.getElementById('shareQr'); box.innerHTML = '';
  if(!url) return;
  _loadQrLib().then(function(){
    var q = qrcode(0, 'M'); q.addData(url); q.make();
    box.innerHTML = q.createImgTag(5, 0);
    var img = box.querySelector('img'); if(img) img.alt = 'QR mở link xem máy này';
  }).catch(function(){ box.innerHTML = ''; });
}
function loadShare(){
  fetch('/api/share',{credentials:'same-origin'}).then(function(r){return r.json();})
    .then(function(d){ if(d.success) _showShare(d.url); }).catch(function(){});
}
function setShare(enable, renew){
  if(!enable && !confirm('Tắt chia sẻ? Người đang xem bằng link sẽ không xem được nữa.')) return;
  if(renew && !confirm('Đổi link? Link cũ sẽ không dùng được nữa.')) return;
  fetch('/api/share',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({enable:!!enable, 'new':!!renew})}).then(function(r){return r.json();}).then(function(d){
    if(!d.success){ sv('shareMsg', '⚠️ ' + (d.error || 'Không thực hiện được, thử lại nhé.')); return; }
    _showShare(d.url, d.url ? (renew ? '✅ Đã đổi link — link cũ không dùng được nữa.' : '✅ Đã bật chia sẻ.') : '✅ Đã tắt chia sẻ.');
  }).catch(function(){ sv('shareMsg', '⚠️ Mất kết nối, thử lại nhé.'); });
}
function copyShareLink(){
  var url = document.getElementById('shareUrl').textContent;
  (navigator.clipboard ? navigator.clipboard.writeText(url) : Promise.reject()).then(function(){
    sv('shareMsg', '📋 Đã sao chép link xem');
  }).catch(function(){ sv('shareMsg', 'Sao chép thủ công: ' + url); });
}
document.addEventListener('keydown', function(e){ if(e.key === 'Escape') closeDevicePanel(); });
</script>
<script>
/* ── TÀI KHOẢN, ỨNG DỤNG CÀI ĐẶT (PWA), THANH TAB TRƯỢT + VUỐT CHUYỂN TAB (v16) ───────────────── */
function pgApplyAccount(me){
  if(!me) return;
  var has = !!me.account;
  sv('acctName', has ? me.account : 'Máy ' + me.id);
  sv('acctState', has ? 'Đăng nhập: ' + me.account + ' · máy ' + me.id
                      : 'Máy ' + me.id + ' chưa gắn tài khoản. Tạo tài khoản để đăng nhập máy này ở điện thoại, máy khác.');
  var pw = document.getElementById('acctPw'); if(pw) pw.hidden = !has;
  var mk = document.getElementById('acctMake'); if(mk) mk.hidden = has;
  if(me.viewer){                 // mở bằng link xem: chỉ xem
    document.body.classList.add('pg-viewer');
    sv('viewBannerTx', 'Bạn đang xem máy ' + (me.account ? 'của ' + me.account : me.id) +
       ' bằng link chia sẻ — chỉ xem, không điều khiển được.');
    sv('logoutTx', 'Thoát chế độ xem');
  }
}
function changePassword(){
  var o = document.getElementById('pwOld'), n = document.getElementById('pwNew');
  if(n.value.length < 8){ sv('pwMsg', '⚠️ Mật khẩu mới cần ít nhất 8 ký tự.'); n.focus(); return; }
  fetch('/api/account/password',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({old:o.value, 'new':n.value})}).then(function(r){return r.json();}).then(function(d){
    if(d.success){ o.value = n.value = ''; sv('pwMsg', '✅ Đã đổi mật khẩu. Các máy khác sẽ phải đăng nhập lại.'); }
    else sv('pwMsg', '⚠️ ' + (d.error || 'Không đổi được mật khẩu.'));
  }).catch(function(){ sv('pwMsg', '⚠️ Mất kết nối, thử lại nhé.'); });
}
(function(){
  var standalone = (window.matchMedia && matchMedia('(display-mode: standalone)').matches) || navigator.standalone === true;
  function mark(){ if(standalone) document.body.classList.add('is-app'); }
  if(document.body) mark(); else document.addEventListener('DOMContentLoaded', mark);
  fetch('/api/me',{credentials:'same-origin'}).then(function(r){ return r.ok ? r.json() : null; })
    .then(function(me){ if(me){ pgApplyAccount(me); try{ if(me.account) localStorage.setItem('pg_user', me.account); }catch(e){} } })
    .catch(function(){});
  if('serviceWorker' in navigator) window.addEventListener('load', function(){ navigator.serviceWorker.register('/sw.js').catch(function(){}); });
  var deferred = null;
  window.addEventListener('beforeinstallprompt', function(e){
    e.preventDefault(); deferred = e;
    var b = document.getElementById('installBtn'); if(b) b.hidden = false;
  });
  window.addEventListener('appinstalled', function(){ var b = document.getElementById('installBtn'); if(b) b.hidden = true; deferred = null; });
  var ios = /iphone|ipad|ipod/i.test(navigator.userAgent) && !standalone;
  if(ios) document.addEventListener('DOMContentLoaded', function(){ var b = document.getElementById('installBtn'); if(b) b.hidden = false; });
  window.pgInstall = function(){
    if(deferred){ deferred.prompt(); deferred.userChoice.finally(function(){ deferred = null; }); return; }
    alert(ios ? 'Trên iPhone/iPad: bấm nút Chia sẻ (ô vuông có mũi tên) → "Thêm vào MH chính".'
              : 'Mở menu ⋮ của trình duyệt → "Cài đặt ứng dụng" / "Thêm vào màn hình chính".');
  };
})();
(function(){
  /* Chỉ báo trượt dưới tab đang chọn + chuyển tab có hướng + vuốt ngang để đổi tab */
  var bar, ind, cur = null;
  function tabEl(k){ return document.getElementById('tab-' + k); }
  function place(k, extra){
    var t = tabEl(k); if(!t || !ind) return;
    ind.style.width = t.offsetWidth + 'px';
    ind.style.transform = 'translateX(' + (t.offsetLeft + (extra || 0)) + 'px)';
  }
  function setup(){
    bar = document.getElementById('tabbar'); if(!bar || bar._pgInd) return;
    bar._pgInd = true;
    ind = document.createElement('span'); ind.className = 'tab-ind'; ind.setAttribute('aria-hidden', 'true');
    bar.insertBefore(ind, bar.firstChild); bar.classList.add('has-ind');
    var sel = bar.querySelector('.tab[aria-selected="true"]');
    cur = sel ? sel.getAttribute('data-tab') : 'live';
    place(cur);
    window.addEventListener('resize', function(){ place(cur); });
    if(window.ResizeObserver) new ResizeObserver(function(){ place(cur); }).observe(bar);
    var orig = window.pgTab;
    window.pgTab = function(name, opts){
      var from = _PG_TABS.indexOf(cur), to = _PG_TABS.indexOf(name);
      orig(name, opts);
      var now = bar.querySelector('.tab[aria-selected="true"]');
      var k = now ? now.getAttribute('data-tab') : name;
      var pane = document.getElementById('pane-' + k);
      if(pane && from !== -1 && to !== -1 && from !== to){
        pane.classList.remove('in-l', 'in-r'); void pane.offsetWidth;
        pane.classList.add(to > from ? 'in-l' : 'in-r');
      }
      cur = k; place(cur);
      if(pane && from !== to && matchMedia('(max-width:767px)').matches){
        var top = pane.getBoundingClientRect().top, navH = 64;      // pane mới bắt đầu phía trên màn hình → đưa về đầu
        if(top < navH) window.scrollTo(0, Math.max(0, window.scrollY + top - navH - 8));
      }
      if(navigator.vibrate && opts && opts.swipe) try{ navigator.vibrate(8); }catch(e){}
    };
    initSwipe();
  }
  function blocked(el){
    for(var n = el; n && n !== document.body; n = n.parentElement){
      if(n.matches && n.matches('input,textarea,select,button.gsel-btn,[contenteditable="true"],canvas,#th-w,.no-swipe,#chatPanel,#chatBubbleWrap,#devPanel,#modeAsk,nav,.gsel-panel')) return true;
      var cs = getComputedStyle(n);
      if((cs.overflowX === 'auto' || cs.overflowX === 'scroll') && n.scrollWidth > n.clientWidth + 2) return true;
    }
    return false;
  }
  function initSwipe(){
    var wrap = document.querySelector('.wrap'); if(!wrap) return;
    var x0 = 0, y0 = 0, dx = 0, on = false, decided = false, horiz = false, pane = null, t0 = 0;
    wrap.addEventListener('touchstart', function(e){
      if(e.touches.length !== 1 || blocked(e.target)){ on = false; return; }
      on = true; decided = false; horiz = false; dx = 0; t0 = Date.now();
      x0 = e.touches[0].clientX; y0 = e.touches[0].clientY;
      pane = document.getElementById('pane-' + cur);
    }, {passive: true});
    wrap.addEventListener('touchmove', function(e){
      if(!on) return;
      var mx = e.touches[0].clientX - x0, my = e.touches[0].clientY - y0;
      if(!decided){
        if(Math.abs(mx) < 10 && Math.abs(my) < 10) return;
        decided = true; horiz = Math.abs(mx) > Math.abs(my) * 1.4;
        if(!horiz){ on = false; return; }
        bar.classList.add('dragging'); if(pane) pane.classList.add('dragging');
      }
      var i = _PG_TABS.indexOf(cur);
      dx = mx;
      if((i === 0 && dx > 0) || (i === _PG_TABS.length - 1 && dx < 0)) dx = dx / 3;   // mép đầu/cuối: kéo nặng tay
      if(pane){ pane.style.transform = 'translateX(' + dx * 0.45 + 'px)'; pane.style.opacity = String(1 - Math.min(.35, Math.abs(dx) / 900)); }
      var t = tabEl(cur); if(t) place(cur, -dx / window.innerWidth * t.offsetWidth);
      if(e.cancelable) e.preventDefault();
    }, {passive: false});
    function end(){
      if(!on) return; on = false;
      bar.classList.remove('dragging');
      if(!horiz) return;
      var i = _PG_TABS.indexOf(cur), fast = Math.abs(dx) > 30 && Date.now() - t0 < 250;
      var go = (Math.abs(dx) > Math.min(110, window.innerWidth * 0.22) || fast) ? (dx < 0 ? i + 1 : i - 1) : i;
      if(pane){ pane.classList.remove('dragging'); pane.style.transform = ''; pane.style.opacity = ''; }
      if(go !== i && go >= 0 && go < _PG_TABS.length) pgTab(_PG_TABS[go], {scroll: false, swipe: true});
      else place(cur);
    }
    wrap.addEventListener('touchend', end); wrap.addEventListener('touchcancel', end);
  }
  if(document.readyState === 'loading') document.addEventListener('DOMContentLoaded', setup); else setup();
})();
</script>
</body>
</html>"""


LOGIN_HTML = r"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0,viewport-fit=cover">
<meta name="theme-color" content="#040c18">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="PostureGuard">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" href="/static/icons/icon-192.png" type="image/png">
<link rel="apple-touch-icon" href="/static/icons/apple-touch-icon.png">
<title>Đăng nhập · PostureGuard AI</title>
<style>
:root{--bg:#040c18;--bg2:rgba(9,22,42,.72);--bd:rgba(120,170,220,.16);--bd2:rgba(120,170,220,.26);--c1:#00e5ff;--c2:#00ff88;--c3:#ff4d6d;
  --tx:#e4f2ff;--txm:#8fb0c9;--sans:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif}
*{box-sizing:border-box;margin:0;padding:0}
html,body{min-height:100%;overflow-x:hidden}
body{min-height:100vh;min-height:100dvh;display:flex;align-items:center;justify-content:center;font-family:var(--sans);color:var(--tx);
  padding:calc(16px + env(safe-area-inset-top)) calc(16px + env(safe-area-inset-right)) calc(16px + env(safe-area-inset-bottom)) calc(16px + env(safe-area-inset-left));
  background:radial-gradient(90% 60% at 15% 0%,rgba(0,229,255,.16),transparent 60%),radial-gradient(80% 60% at 100% 100%,rgba(0,255,136,.10),transparent 60%),var(--bg);
  -webkit-tap-highlight-color:transparent}
.box{width:100%;max-width:400px;background:var(--bg2);border:1px solid var(--bd);border-radius:22px;padding:26px 22px 22px;
  backdrop-filter:blur(18px) saturate(140%);-webkit-backdrop-filter:blur(18px) saturate(140%);box-shadow:0 24px 60px rgba(0,0,0,.45),inset 0 1px 0 rgba(255,255,255,.06)}
.logo{display:flex;align-items:center;gap:12px;margin-bottom:20px}
.logo img{width:44px;height:44px;border-radius:12px;flex-shrink:0}
h1{font-size:19px;font-weight:750;letter-spacing:-.01em}
.sub{font-size:13px;color:var(--txm);margin-top:2px;line-height:1.4}
.seg{position:relative;display:grid;grid-template-columns:1fr 1fr;padding:4px;border-radius:14px;background:rgba(255,255,255,.05);border:1px solid var(--bd)}
.seg button{position:relative;z-index:1;border:0;background:transparent;color:var(--txm);font:650 14px/1 var(--sans);min-height:40px;border-radius:10px;cursor:pointer;transition:color .2s}
.seg button[aria-selected="true"]{color:var(--tx)}
.seg-ind{position:absolute;top:4px;bottom:4px;left:4px;width:calc(50% - 4px);border-radius:10px;
  background:linear-gradient(180deg,rgba(0,229,255,.22),rgba(0,229,255,.08));box-shadow:inset 0 0 0 1px rgba(0,229,255,.4);transition:transform .28s cubic-bezier(.2,.8,.2,1)}
.seg[data-mode="register"] .seg-ind{transform:translateX(100%)}
label{display:block;font-size:13px;font-weight:600;margin:16px 0 6px}
.field{position:relative}
input{width:100%;min-height:48px;padding:12px 14px;border-radius:12px;border:1px solid var(--bd2);background:rgba(4,12,24,.7);color:var(--tx);
  font-size:16px;outline:none;transition:border-color .2s,box-shadow .2s}
input:focus{border-color:var(--c1);box-shadow:0 0 0 3px rgba(0,229,255,.16)}
.field input{padding-right:52px}
.eye{position:absolute;right:4px;top:4px;width:44px;height:40px;border:0;border-radius:10px;background:transparent;color:var(--txm);font-size:18px;cursor:pointer}
.hint{font-size:12px;color:var(--txm);margin-top:6px;line-height:1.45}
.reg-only{display:none}
.box[data-mode="register"] .reg-only{display:block}
.primary{width:100%;min-height:50px;margin-top:20px;border:0;border-radius:14px;font:750 16px/1 var(--sans);color:#03101c;cursor:pointer;
  background:linear-gradient(135deg,var(--c2),var(--c1));box-shadow:0 10px 26px rgba(0,229,255,.22)}
.primary:active{transform:scale(.985)}
button:disabled{opacity:.6;cursor:wait}
.err{display:none;margin-top:14px;padding:10px 12px;border-radius:12px;font-size:13px;line-height:1.45;
  border:1px solid rgba(255,77,109,.45);background:rgba(255,77,109,.1);color:#ffc2cc;overflow-wrap:anywhere}
.err.info{border-color:rgba(0,229,255,.4);background:rgba(0,229,255,.08);color:#c8f6ff}
.foot{margin-top:16px;border-top:1px solid var(--bd);padding-top:12px;font-size:12px;color:var(--txm);line-height:1.5}
@media(max-width:360px){.box{padding:22px 16px 18px}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
</style>
</head>
<body>
<form class="box" id="f" data-mode="login" autocomplete="on" novalidate>
  <div class="logo"><img src="/static/icons/icon-192.png" alt=""><div><h1>PostureGuard AI</h1><div class="sub" id="sub">Đăng nhập để xem số liệu tư thế của bạn</div></div></div>
  <div class="seg" id="seg" role="tablist" aria-label="Đăng nhập hoặc đăng ký" data-mode="login">
    <span class="seg-ind" aria-hidden="true"></span>
    <button type="button" role="tab" id="tLogin" aria-selected="true">Đăng nhập</button>
    <button type="button" role="tab" id="tReg" aria-selected="false">Đăng ký</button>
  </div>
  <label for="user">Tên đăng nhập</label>
  <input id="user" name="username" placeholder="vd: giabao" autocapitalize="off" autocorrect="off" spellcheck="false"
         autocomplete="username" maxlength="32" required>
  <div class="hint reg-only">3–32 ký tự: chữ thường không dấu, số, dấu chấm, gạch ngang.</div>
  <label for="pw">Mật khẩu</label>
  <div class="field"><input id="pw" name="password" type="password" autocomplete="current-password" maxlength="128" required>
    <button type="button" class="eye" id="eye" aria-label="Hiện mật khẩu">👁</button></div>
  <div class="reg-only">
    <label for="pw2">Nhập lại mật khẩu</label>
    <input id="pw2" type="password" autocomplete="new-password" maxlength="128">
    <div class="hint">Ít nhất 8 ký tự. Mật khẩu chỉ được lưu dạng mã hoá một chiều.</div>
  </div>
  <button class="primary" id="btn" type="submit">Đăng nhập</button>
  <div class="err" id="err" role="alert"></div>
  <div class="foot">Mỗi tài khoản có một máy. Điện thoại, máy tính khác: đăng nhập cùng tài khoản là xem được.
    Được gửi <b>link xem</b>? Mở link đó là xem ngay, không cần tài khoản.</div>
</form>
<script>
(function(){
  var $=function(id){return document.getElementById(id);};
  var f=$('f'), seg=$('seg'), u=$('user'), p=$('pw'), p2=$('pw2'), b=$('btn'), e=$('err');
  var cid=null, mode='login';
  try{ cid=localStorage.getItem('pg_client_id'); u.value=localStorage.getItem('pg_user')||''; }catch(x){}
  if(!cid){ cid=(Date.now().toString(36)+Math.random().toString(36).slice(2,12)).slice(0,20); }
  function show(text, info){ e.textContent=text; e.className='err'+(info?' info':''); e.style.display='block'; }
  function hide(){ e.style.display='none'; }
  function setMode(m){
    mode=m; f.dataset.mode=m; seg.dataset.mode=m;
    $('tLogin').setAttribute('aria-selected', m==='login'); $('tReg').setAttribute('aria-selected', m==='register');
    b.textContent = m==='login' ? 'Đăng nhập' : 'Tạo tài khoản';
    p.autocomplete = m==='login' ? 'current-password' : 'new-password';
    hide();
  }
  $('tLogin').onclick=function(){ setMode('login'); };
  $('tReg').onclick=function(){ setMode('register'); };
  var sx=null;
  f.addEventListener('touchstart',function(ev){ sx=ev.touches[0].clientX; },{passive:true});
  f.addEventListener('touchend',function(ev){ if(sx===null) return; var dx=ev.changedTouches[0].clientX-sx; sx=null;
    if(Math.abs(dx)>60 && !/INPUT/.test(document.activeElement && document.activeElement.tagName)) setMode(dx<0?'register':'login'); },{passive:true});
  $('eye').onclick=function(){ var t=p.type==='password'?'text':'password'; p.type=t; p2.type=t; };
  function done(d){
    try{ localStorage.setItem('pg_client_id', d.client_id||cid); if(d.account) localStorage.setItem('pg_user', d.account); }catch(x){}
    location.replace('/');
  }
  function post(url, body){
    return fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},credentials:'same-origin',body:JSON.stringify(body)})
      .then(function(r){ return r.json().then(function(d){ return {ok:r.ok, d:d}; }); });
  }
  f.addEventListener('submit', function(ev){
    ev.preventDefault(); hide();
    var name=u.value.trim().toLowerCase();
    if(!name){ show('Bạn nhập tên đăng nhập nhé.'); u.focus(); return; }
    if(!p.value){ show('Bạn nhập mật khẩu nhé.'); p.focus(); return; }
    if(mode==='register'){
      if(!/^[a-z0-9._-]{3,32}$/.test(name)){ show('Tên đăng nhập 3–32 ký tự: chữ thường không dấu, số, dấu chấm, gạch ngang.'); u.focus(); return; }
      if(p.value.length<8){ show('Mật khẩu cần ít nhất 8 ký tự.'); p.focus(); return; }
      if(p.value!==p2.value){ show('Hai lần nhập mật khẩu chưa giống nhau.'); p2.focus(); return; }
    }
    b.disabled=true;
    post(mode==='login'?'/api/account/login':'/api/register',{username:name, password:p.value, client_id:cid})
      .then(function(res){
        if(res.ok && res.d.success){ done(res.d); return; }
        b.disabled=false; show(res.d.error || 'Không thành công, bạn thử lại nhé.');
        if(mode==='login'){ p.value=''; p.focus(); }
      })
      .catch(function(){ b.disabled=false; show('Không kết nối được máy chủ (có thể đang khởi động ~1 phút), bạn thử lại nhé.'); });
  });
  var q=new URLSearchParams(location.search);
  if(q.get('err')==='share') show('Link xem không đúng hoặc chủ máy đã tắt chia sẻ. Bạn xin lại link mới nhé.');
  if(q.get('claim')){
    setMode('register');
    fetch('/api/me',{credentials:'same-origin'}).then(function(r){ return r.ok ? r.json() : null; }).then(function(me){
      if(me && !me.account) show('Trình duyệt này đang mở máy "' + me.id + '". Tạo tài khoản để giữ máy này (ESP32 không phải nạp lại mã).', true);
    }).catch(function(){});
  }
  (u.value ? p : u).focus();
  if('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(function(){});
})();
</script>
</body>
</html>"""
