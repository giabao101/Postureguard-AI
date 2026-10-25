"""
dashboard_html.py — Giao diện web PostureGuard (tách khỏi app_hybrid.py)
Dùng chung cho app_hybrid.py (chạy local) và cloud_server.py (Render).
"""

DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>PostureGuard AI v15</title>
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;500;600;700&family=Space+Mono:ital,wght@0,400;0,700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/katex.min.css">
<!-- KaTeX tải defer (chỉ cần khi có tin nhắn chat); three.js lazy-load khi khung 3D vào màn hình.
     Đã bỏ Vanta (nền sóng), GSAP và VanillaTilt — thay bằng CSS nhẹ. -->
<script defer src="https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/katex.min.js"></script>
<script defer src="https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/contrib/auto-render.min.js"></script>
<script defer src="https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/contrib/mhchem.min.js"></script>
<script defer src="/static/js/wake.js"></script>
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
/* NAV */
nav{position:fixed;top:0;left:0;right:0;height:56px;z-index:1000;display:flex;align-items:center;justify-content:space-between;padding:0 18px;background:rgba(4,12,24,.95);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border-bottom:1px solid var(--bd)}
.logo{display:flex;align-items:center;gap:10px;min-width:0;flex-shrink:0}
.logo-ic{width:34px;height:34px;border-radius:9px;background:linear-gradient(135deg,rgba(0,229,255,.15),rgba(0,255,136,.25));border:1px solid rgba(0,229,255,.5);display:flex;align-items:center;justify-content:center;color:var(--c1);flex-shrink:0;box-shadow:0 0 14px rgba(0,229,255,.3)}
.logo-ic:hover{box-shadow:0 0 20px rgba(0,229,255,.6);transform:scale(1.04)}
.logo-n{font:800 13px/1.2 var(--sans);letter-spacing:.02em;background:linear-gradient(135deg,var(--tx) 30%,var(--c1) 100%);-webkit-background-clip:text;-webkit-text-fill-color:transparent;white-space:nowrap}
.logo-s{font:10px/1.3 var(--mono);color:var(--txm);letter-spacing:.02em;white-space:nowrap}
.nav-r{display:flex;align-items:center;gap:6px;flex-wrap:nowrap;justify-content:flex-end;max-width:calc(100vw - 160px);overflow-x:auto;-webkit-overflow-scrolling:touch;padding:2px 4px 5px;scrollbar-width:thin;scrollbar-color:var(--c1) rgba(10,24,48,.6);touch-action:pan-x}
.nav-r::-webkit-scrollbar{height:3.5px}
.nav-r::-webkit-scrollbar-track{background:rgba(10,24,48,.6);border-radius:99px}
.nav-r::-webkit-scrollbar-thumb{background:linear-gradient(90deg,var(--c1),var(--c2));border-radius:99px;box-shadow:0 0 6px rgba(0,229,255,.6)}
.pill{padding:4px 9px;border-radius:99px;font:700 10px/1 var(--mono);display:flex;align-items:center;gap:5px;border:1px solid var(--bd2);color:var(--txm);background:rgba(10,24,48,.6);backdrop-filter:blur(8px);white-space:nowrap;transition:all .25s;box-shadow:0 2px 6px rgba(0,0,0,.2);flex-shrink:0}
.p-g{border-color:rgba(0,255,136,.4);color:var(--c2);background:rgba(0,255,136,.09);box-shadow:0 0 10px rgba(0,255,136,.2)}
.p-conv{animation:pgConv 1.8s ease-in-out infinite}
@keyframes pgConv{0%,100%{box-shadow:0 0 6px rgba(0,255,136,.25)}50%{box-shadow:0 0 16px rgba(0,255,136,.65)}}
@media (prefers-reduced-motion: reduce){.p-conv{animation:none}}
.p-r{border-color:rgba(255,77,109,.45);color:var(--c3);background:rgba(255,77,109,.1);animation:brd 1.8s ease-in-out infinite;box-shadow:0 0 12px rgba(255,77,109,.25)}
@keyframes brd{0%,100%{border-color:rgba(255,77,109,.35);box-shadow:0 0 8px rgba(255,77,109,.2)}50%{border-color:rgba(255,77,109,.8);box-shadow:0 0 16px rgba(255,77,109,.45)}}
.p-a{border-color:rgba(255,179,71,.4);color:var(--c4);background:rgba(255,179,71,.09);box-shadow:0 0 10px rgba(255,179,71,.2)}
.bk{width:6px;height:6px;border-radius:50%;background:currentColor;box-shadow:0 0 8px currentColor;animation:bk 1.4s ease-in-out infinite;flex-shrink:0}
@keyframes bk{0%,100%{opacity:1;transform:scale(1)}50%{opacity:.3;transform:scale(.75)}}
#clk{font:700 11px/1 var(--mono);color:var(--c1);background:rgba(0,229,255,.06);border:1px solid rgba(0,229,255,.2);padding:4px 8px;border-radius:7px;letter-spacing:.04em;white-space:nowrap;flex-shrink:0}
/* VOICE BADGE */
#voice-badge{font:700 10px/1 var(--mono);padding:4px 10px;border-radius:99px;border:1px solid rgba(0,229,255,.35);color:var(--c1);background:rgba(0,229,255,.08);cursor:pointer;transition:all .25s;display:flex;align-items:center;gap:5px;white-space:nowrap;flex-shrink:0}
#voice-badge:hover{background:rgba(0,229,255,.18);box-shadow:0 0 12px rgba(0,229,255,.35)}
#ard-reset{font:700 10px/1 var(--mono);padding:4px 10px;border-radius:99px;border:1px solid var(--bd2);color:var(--txm);background:rgba(255,255,255,.04);cursor:pointer;transition:all .25s;display:flex;align-items:center;gap:5px;white-space:nowrap;flex-shrink:0}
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
.chs{font:11px/1 var(--mono);color:var(--txm)}
/* GRID LAYOUTS */
.g2{display:grid;gap:12px}
.g2-16{grid-template-columns:1.6fr 1fr}
.g2-eq{grid-template-columns:1fr 1fr}
.g4{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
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
/* 3D VIEWER */
#th-w{border-radius:var(--r);overflow:hidden;aspect-ratio:1;position:relative;background:var(--bg3);border:1px solid var(--bd)}
#th-w canvas{width:100%!important;height:100%!important;display:block}
.th-hint{position:absolute;bottom:8px;left:50%;transform:translateX(-50%);font:10px/1 var(--mono);color:var(--txf);pointer-events:none;letter-spacing:.1em;white-space:nowrap}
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
@media(max-width:1024px){
  .g2-16{grid-template-columns:1fr}
  .g2-eq{grid-template-columns:1fr}
}
@media(max-width:768px){
  nav{padding:0 12px;height:56px}
  .nav-r{max-width:calc(100vw - 140px);justify-content:flex-start}
  #hero{padding:68px 12px 14px;min-height:145px}
  .g4{grid-template-columns:1fr 1fr}
  .set-g{grid-template-columns:1fr}
}
@media(max-width:500px){
  nav{padding:0 10px;height:56px}
  .nav-r{max-width:calc(100vw - 110px);justify-content:flex-start}
  .h-title{font-size:20px}
  .h-sts{gap:8px}
  .h-sts > div{padding:5px 12px;min-width:70px}
  .hsi-n{font-size:16px}
  .g4{grid-template-columns:1fr}
}
/* ── BẢNG "MÁY NÀY" ─────────────────────────────────────────────────────── */
#devPanel{position:fixed;inset:0;z-index:20000;display:none;align-items:center;justify-content:center;padding:16px;background:rgba(2,6,14,.72)}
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
.dp-code{font:800 34px/1 var(--mono);letter-spacing:.18em;text-align:center;color:var(--c2);margin:10px 0 6px}
#dpQr{display:flex;justify-content:center;margin:8px 0}
#dpQr img{width:180px;height:180px;image-rendering:pixelated;background:#fff;padding:8px;border-radius:10px}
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
  nav,.pill,.h-sts>div,.tag{backdrop-filter:none!important;-webkit-backdrop-filter:none!important}
  .card:hover{box-shadow:none}
  .pill,.p-g,.p-a,.p-r,.logo-ic,.h-sts>div{box-shadow:none!important}
  .p-r,.ab-bad,.bk{animation:none!important}
  .h-title{text-shadow:none}
}
@media (prefers-reduced-motion:reduce){
  *,*::before,*::after{animation-duration:.001ms!important;animation-iteration-count:1!important;transition-duration:.001ms!important}
}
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
    <div><div class="logo-n">BẢO VỆ DÁNG NGỒI</div><div class="logo-s">Hệ Thống Giám Sát Tư Thế AI · 2 Chế Độ</div></div>
  </div>
  <div class="nav-r">
    <div class="pill" id="cpill"><div class="bk"></div><span id="cpt">Camera</span></div>
    <div class="pill" id="spill"><div class="bk"></div><span id="spt">Đang tải...</span></div>
    <div class="pill" id="apill"><span>🔌</span><span id="apt">Arduino</span></div>
    <div class="pill" id="mpill"><span>🔹</span><span id="mpt">Auto</span></div>
    <div class="pill" id="wpill" title="Bật/tắt trợ lý giọng nói rảnh tay"><span>🎙️</span><span id="wpt" aria-live="polite">Mic tắt — chạm để bật trợ lý giọng nói</span></div>
    <div class="pill" id="mathpill" role="button" tabindex="0" onclick="toggleReadMath()" title="Cách đọc công thức khi trả lời bằng giọng nói"><span>∑</span><span id="mathpt">Công thức: đọc ngắn</span></div>
    <div class="pill" id="devpill" role="button" tabindex="0" onclick="openDevicePanel()" title="Máy này: mã cho ESP32, liên kết điện thoại, đặt PIN" style="display:none"><span>🖥️</span><span id="devpt">--</span></div>
    <div id="voice-badge" onclick="toggleVoiceBadge()">🔊 <span id="vbadge-t">Voice ON</span></div>
    <div id="ard-reset" onclick="resetArduino()">🔄 Reset Arduino</div>
    <div id="clk">--:--:--</div>
  </div>
</nav>
<div id="hero">
  <div id="vbg"></div>
  <div class="hero-in">
    <div class="h-title">BẢO VỆ TƯ THẾ VỚI AI</div>
    <div class="h-sts">
      <div><div class="hsi-n" id="h-fr">0</div><div class="hsi-l">FRAMES</div></div>
      <div><div class="hsi-n" id="h-al">0</div><div class="hsi-l">CANH BAO</div></div>
      <div><div class="hsi-n" id="h-sc">100</div><div class="hsi-l">SCORE</div></div>
    </div>
  </div>
</div>
<div class="wrap">
  <div class="g2 g2-16" style="margin-bottom:12px">
    <div style="display:flex;flex-direction:column;gap:11px">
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
          <button class="btn-on" id="btnCamOn" onclick="camCtrl('on')" disabled>▶ Bat Camera</button>
          <button class="btn-off" id="btnCamOff" onclick="camCtrl('off')" disabled>■ Tat Camera</button>
          <div class="lg-navbar" id="modeSwitcher">
            <div class="lg-pill"></div>
            <button class="lg-nav-btn active" id="modeBtnAuto" onclick="setModeSwitch('auto')">🔹<span>Tự động</span></button>
            <button class="lg-nav-btn" id="modeBtnManual" onclick="setModeSwitch('manual')">🔴<span>Thủ công</span></button>
          </div>
        </div>
      </div>
      <div class="card">
        <div class="ch"><span class="cht">📋 LỊCH SỬ CẢNH BÁO</span><span class="chs" id="h-cnt">0 cảnh báo</span></div>
        <div class="hist" id="hist"><div style="text-align:center;padding:18px;color:var(--txf);font:12px/1 var(--mono)">Chưa có cảnh báo...</div></div>
      </div>
    </div>
    <div style="display:flex;flex-direction:column;gap:11px">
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
      <!-- TIMER CARD -->
      <div class="card">
        <div class="ch"><span class="cht">⏱️ TIMER LÀM VIỆC</span></div>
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
      <div class="card">
        <div class="ch"><span class="cht">📡 ARDUINO SENSOR</span><span class="chs" id="ard-p">Chưa kết nối</span></div>
        <div class="sns">
          <div class="snc"><div class="snn" id="sn-d" style="color:var(--c1)">--</div><div class="snl">CM</div></div>
          <div class="snc"><div class="snn" id="sn-s" style="color:var(--c2)">--</div><div class="snl">SCORE</div></div>
          <div class="snc"><div class="snn" id="sn-st" style="color:var(--txm)">--</div><div class="snl">STATUS</div></div>
          <div class="snc"><div class="snn" id="sn-ir" style="color:var(--c4)">--|--</div><div class="snl">IR L|R</div></div>
        </div>
        <div class="d-bar"><div class="d-fill" id="df"></div></div>
        <div style="display:flex;justify-content:space-between;font:10px/1 var(--mono);color:var(--txf);padding:3px 12px 10px">
          <span>10cm</span><span>55cm</span><span>100cm+</span>
        </div>
      </div>
    </div>
  </div>
  <div class="card" style="margin-bottom:12px">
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
  <div class="g2 g2-16" style="margin-bottom:12px">
    <div class="card">
      <div class="ch"><span class="cht">🧍 MÔ HÌNH NGƯỜI NGỒI 3D</span><span class="chs">↻ KÉO ĐỂ XOAY</span></div>
      <div style="padding:12px;display:grid;grid-template-columns:1fr 1fr;gap:14px;align-items:start">
        <div id="th-w"><div class="th-hint">↻ Kéo để xoay</div></div>
        <div>
          <p style="font:700 14px/1 var(--sans);margin-bottom:8px">Mô hình người ngồi 3D</p>
          <p style="font:13px/1.7 var(--sans);color:var(--txm);margin-bottom:12px">Skeleton 3D theo dõi tư thế thời gian thực. Xanh = đúng, Đỏ = sai.</p>
          <ul style="list-style:none;display:flex;flex-direction:column;gap:8px;font:13px/1 var(--sans);color:var(--txm)">
            <li style="display:flex;align-items:center;gap:7px">
              <span style="width:17px;height:17px;border-radius:5px;background:rgba(0,255,136,.12);border:1px solid rgba(0,255,136,.4);color:var(--c2);font-size:10px;display:flex;align-items:center;justify-content:center;flex-shrink:0">✓</span>
              7 điểm khớp xương (COCO pose)
            </li>
            <li style="display:flex;align-items:center;gap:7px">
              <span style="width:17px;height:17px;border-radius:5px;background:rgba(0,255,136,.12);border:1px solid rgba(0,255,136,.4);color:var(--c2);font-size:10px;display:flex;align-items:center;justify-content:center;flex-shrink:0">✓</span>
              Màu đổi theo Score thực tế
            </li>
            <li style="display:flex;align-items:center;gap:7px">
              <span style="width:17px;height:17px;border-radius:5px;background:rgba(0,255,136,.12);border:1px solid rgba(0,255,136,.4);color:var(--c2);font-size:10px;display:flex;align-items:center;justify-content:center;flex-shrink:0">✓</span>
              Rung khi phát hiện sai tư thế
            </li>
            <li style="display:flex;align-items:center;gap:7px">
              <span style="width:17px;height:17px;border-radius:5px;background:rgba(0,255,136,.12);border:1px solid rgba(0,255,136,.4);color:var(--c2);font-size:10px;display:flex;align-items:center;justify-content:center;flex-shrink:0">✓</span>
              Web Speech API tiếng Việt
            </li>
          </ul>
        </div>
      </div>
    </div>
    <div class="card">
      <div class="ch"><span class="cht">⚙️ CÀI ĐẶT NGƯỠNG</span></div>
      <div class="set-g">
        <div>
          <div class="sg-ttl">— ĐẦU & CỔ —</div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Nghiêng đầu tối đa</span><span class="sl-v" id="v-hd">14°</span></div><input type="range" id="sl-hd" min="5" max="45" value="14" oninput="document.getElementById('v-hd').textContent=this.value+'°'"></div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Gù lưng / cong cổ</span><span class="sl-v" id="v-hn">25°</span></div><input type="range" id="sl-hn" min="5" max="60" value="25" oninput="document.getElementById('v-hn').textContent=this.value+'°'"></div>
          <div class="sg-ttl" style="margin-top:13px">— VAI & THÂN —</div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Lệch vai tối đa</span><span class="sl-v" id="v-sh">12°</span></div><input type="range" id="sl-sh" min="3" max="40" value="12" oninput="document.getElementById('v-sh').textContent=this.value+'°'"></div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Nghiêng thân</span><span class="sl-v" id="v-tr">18°</span></div><input type="range" id="sl-tr" min="5" max="45" value="18" oninput="document.getElementById('v-tr').textContent=this.value+'°'"></div>
        </div>
        <div>
          <div class="sg-ttl">— HÔNG & TAY —</div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Lệch hông</span><span class="sl-v" id="v-hp">10°</span></div><input type="range" id="sl-hp" min="3" max="30" value="10" oninput="document.getElementById('v-hp').textContent=this.value+'°'"></div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Khuỷu tay duỗi</span><span class="sl-v" id="v-el">145°</span></div><input type="range" id="sl-el" min="100" max="175" value="145" oninput="document.getElementById('v-el').textContent=this.value+'°'"></div>
          <div class="sg-ttl" style="margin-top:13px">— THỜI GIAN —</div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Xác nhận sai (s)</span><span class="sl-v" id="v-du">5s</span></div><input type="range" id="sl-du" min="1" max="30" value="5" oninput="document.getElementById('v-du').textContent=this.value+'s'"></div>
          <div class="sl-row"><div class="sl-hd"><span class="sl-lb">Cooldown cảnh báo (s)</span><span class="sl-v" id="v-cd">10s</span></div><input type="range" id="sl-cd" min="3" max="120" value="10" oninput="document.getElementById('v-cd').textContent=this.value+'s'"></div>
          <button class="btn-sv" onclick="saveSettings()">💾 Lưu Tất Cả Ngưỡng</button>
        </div>
      </div>
    </div>
  </div>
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
      <span class="cht"><span class="chat-hd-ic">🤖</span>TRỢ LÝ AI (Groq)</span>
      <span style="display:flex;align-items:center;gap:8px">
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
      <div class="chat-chip" onclick="askHealthReport()">📈 Báo cáo sức khỏe 7 ngày</div>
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
      el.style.opacity='0';
      el.style.transition='opacity .5s';
      setTimeout(function(){el.style.display='none'; boot();},520);
    },280);
  }
  // Không đợi window.load: luồng MJPEG/phông chữ có thể giữ trang "đang tải" mãi (Firefox, webview)
  var fired=false; function once(){ if(!fired){ fired=true; done(); } }
  if(document.readyState==='complete') once();
  else{
    window.addEventListener('load', once);
    var arm=function(){ setTimeout(once, 1200); };
    if(document.readyState==='loading') document.addEventListener('DOMContentLoaded', arm); else arm();
  }
})();

/* ── BOOT ──────────────────────────────────────────────────── */
function boot(){
  document.querySelectorAll('nav,#hero .hero-in').forEach(function(el){ el.classList.add('pg-in'); });
  _lazyInitThree();
  _initReadMath();
  initVoice();
  initChatVoice();
  initBounceEffects();
  initWakeWordSupport();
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
  if(!confirm('Rời máy này? Lần mở sau trình duyệt sẽ được cấp một máy mới (trừ khi bạn đăng nhập lại bằng tên + PIN hoặc mã liên kết).')) return;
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
    s.onload = function(){ try{ initThree(); }catch(e){ console.warn('[3D] Lỗi khởi tạo:', e); } };
    document.head.appendChild(s);
  }
  if(!('IntersectionObserver' in window)){ load(); return; }
  var io = new IntersectionObserver(function(entries){
    if(entries[0].isIntersecting){ io.disconnect(); load(); }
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

/* ── THREE.JS 3D HUMAN ──────────────────────────────────────── */
/* ── THREE.JS 3D HUMAN ANATOMY & REAL-TIME POSTURE TRACKER ──────────── */
function initThree(){
  var wrap=document.getElementById('th-w');
  if(!wrap||typeof THREE==='undefined')return;
  var W=wrap.clientWidth||300;
  var _mobile = matchMedia('(max-width:768px),(hover:none)').matches;
  var renderer=new THREE.WebGLRenderer({antialias:!_mobile,alpha:true,powerPreference:'low-power'});
  renderer.setSize(W,W); renderer.setPixelRatio(Math.min(devicePixelRatio,_mobile?1:1.5));
  renderer.shadowMap.enabled=!_mobile;
  renderer.setClearColor(0x000000,0); wrap.prepend(renderer.domElement);
  // drop-shadow CSS trên canvas WebGL bắt trình duyệt lọc lại MỖI khung hình → chỉ giữ trên desktop
  if(!_mobile) renderer.domElement.style.filter='drop-shadow(0 0 6px rgba(0,229,255,.45))';
  var _onScreen = true;
  if('IntersectionObserver' in window){
    new IntersectionObserver(function(e){ _onScreen = e[0].isIntersecting; }).observe(wrap);
  }

  var scene=new THREE.Scene();
  var cam=new THREE.PerspectiveCamera(36,1,0.1,80);
  cam.position.set(0,2.1,7.2); cam.lookAt(0,0.95,0);

  scene.add(new THREE.AmbientLight(0x1a2938,1.4));
  var dL=new THREE.DirectionalLight(0x00e5ff,1.8); dL.position.set(2.5,5,4); scene.add(dL);
  var dL2=new THREE.DirectionalLight(0x0066ff,0.8); dL2.position.set(-3,2,-2); scene.add(dL2);
  var ptL=new THREE.PointLight(0x00e5ff,2.2,16); ptL.position.set(0,2.8,3); scene.add(ptL);

  var C_OK=0x00e5ff, C_WARN=0xffb347, C_BAD=0xff1a3a;
  var mats=[];

  function mkSolid(c,op){
    var m=new THREE.MeshPhongMaterial({
      color:c, emissive:c, emissiveIntensity:0.18,
      transparent:true, opacity:op||0.25, shininess:90, specular:0x00ffff
    });
    mats.push(m); return m;
  }
  function mkWire(c,op){
    var m=new THREE.MeshBasicMaterial({color:c, wireframe:true, transparent:true, opacity:op||0.65});
    mats.push(m); return m;
  }
  function addMesh(geo,mat,grp,px,py,pz,sx,sy,sz){
    var mesh=new THREE.Mesh(geo,mat);
    mesh.position.set(px||0,py||0,pz||0);
    if(sx)mesh.scale.set(sx,sy||sx,sz||sx);
    grp.add(mesh); return mesh;
  }
  function bodyPart(geo,grp,px,py,pz,sx,sy,sz){
    var s=mkSolid(C_OK,0.22), w=mkWire(C_OK,0.68);
    var m1=addMesh(geo,s,grp,px,py,pz,sx,sy,sz);
    var m2=addMesh(geo,w,grp,px,py,pz,(sx||1)*1.02,(sy||sx||1)*1.02,(sz||sx||1)*1.02);
    return {solid:m1, wire:m2};
  }

  var gSph=new THREE.SphereGeometry(1,14,10);
  var gCyl=new THREE.CylinderGeometry(1,1,1,12,2);
  var gBox=new THREE.BoxGeometry(1,1,1);

  var root=new THREE.Group(); root.position.set(0,0,0); scene.add(root);

  /* ── 1. GHẾ CÔNG THÁI HỌC (ERGONOMIC CHAIR) ── */
  var chairGrp=new THREE.Group(); root.add(chairGrp);
  var chairMat=new THREE.MeshPhongMaterial({color:0x122438, emissive:0x091422, transparent:true, opacity:0.6, shininess:30});
  var chairWireMat=new THREE.MeshBasicMaterial({color:0x00e5ff, wireframe:true, transparent:true, opacity:0.25});
  mats.push(chairWireMat);

  function addChairMesh(geo,px,py,pz,sx,sy,sz){
    var m=new THREE.Mesh(geo,chairMat); m.position.set(px,py,pz);
    if(sx)m.scale.set(sx,sy||1,sz||1); chairGrp.add(m);
    var mw=new THREE.Mesh(geo,chairWireMat); mw.position.set(px,py,pz);
    if(sx)mw.scale.set((sx||1)*1.01,(sy||1)*1.01,(sz||1)*1.01); chairGrp.add(mw);
  }
  // Đệm ngồi
  addChairMesh(new THREE.BoxGeometry(1,1,1), 0,0.92,0, 1.15,0.12,1.05);
  // Tựa lưng cong công thái học đỡ thắt lưng (Lumbar Support)
  addChairMesh(new THREE.BoxGeometry(1,1,1), 0,1.55,-0.48, 1.05,0.95,0.10);
  addChairMesh(new THREE.CylinderGeometry(0.12,0.12,0.9,8), 0,1.25,-0.42, 1.0,1,1);
  // Tay vịn 2 bên
  [-0.60, 0.60].forEach(function(x){
    addChairMesh(new THREE.BoxGeometry(1,1,1), x,1.22,-0.05, 0.12,0.06,0.7);
    addChairMesh(new THREE.CylinderGeometry(0.04,0.04,0.32,6), x,1.06,-0.05);
  });
  // Trục nâng thủy lực
  addChairMesh(new THREE.CylinderGeometry(0.06,0.06,0.85,10), 0,0.46,0);
  // Chân đế xoay 5 nhánh
  for(var i=0; i<5; i++){
    var ang = (i * 2 * Math.PI) / 5;
    var leg = new THREE.Mesh(new THREE.CylinderGeometry(0.03,0.03,0.65,6), chairMat);
    leg.rotation.z = Math.PI / 2;
    leg.rotation.y = ang;
    leg.position.set(Math.cos(ang)*0.3, 0.08, Math.sin(ang)*0.3);
    chairGrp.add(leg);
    // Bánh xe
    var wheel = new THREE.Mesh(new THREE.SphereGeometry(0.05,6,6), chairMat);
    wheel.position.set(Math.cos(ang)*0.6, 0.05, Math.sin(ang)*0.6);
    chairGrp.add(wheel);
  }

  /* ── 2. CƠ THỂ NGƯỜI CHUẨN GIẢI PHẪU (HUMAN ANATOMY) ── */
  var pelvisGrp=new THREE.Group(); pelvisGrp.position.set(0,1.02,0); root.add(pelvisGrp);
  // Xương chậu (Pelvis)
  bodyPart(gSph, pelvisGrp, 0,0,0, 0.42,0.22,0.34);

  // Chân trái & Chân phải (Đùi nằm ngang trên mặt ghế, Cẳng chân vuông góc xuống sàn)
  [ {x:-0.24, s:-1}, {x:0.24, s:1} ].forEach(function(side){
    var thighGrp=new THREE.Group(); thighGrp.position.set(side.x, -0.05, 0.05); pelvisGrp.add(thighGrp);
    thighGrp.rotation.x = Math.PI / 2; // Đùi gập 90 độ tư thế ngồi
    bodyPart(gCyl, thighGrp, 0, 0.32, 0, 0.16, 0.65, 0.16); // Xương đùi (Femur)
    bodyPart(gSph, thighGrp, 0, 0.66, 0, 0.13, 0.13, 0.13); // Khớp gối (Knee)

    var calfGrp=new THREE.Group(); calfGrp.position.set(0, 0.68, 0); thighGrp.add(calfGrp);
    calfGrp.rotation.x = -Math.PI / 2; // Cẳng chân buông thẳng xuống
    bodyPart(gCyl, calfGrp, 0, -0.32, 0, 0.11, 0.60, 0.11); // Cẳng chân (Tibia)
    bodyPart(gBox, calfGrp, 0, -0.66, 0.08, 0.16, 0.10, 0.34); // Bàn chân (Foot)
  });

  // Cột sống & Thân người (Spine & Torso)
  var spineGrp=new THREE.Group(); spineGrp.position.set(0, 0.08, 0); pelvisGrp.add(spineGrp);

  // Đốt sống thắt lưng & ngực (Spine Vertebrae)
  var spineSegments = [];
  for(var v=0; v<5; v++){
    var vert = bodyPart(gCyl, spineGrp, 0, 0.12 + v*0.18, -0.02 - v*0.015, 0.09, 0.12, 0.09);
    spineSegments.push(vert);
  }

  // Lồng ngực giải phẫu (Ribcage & Chest)
  var ribcageGeo = new THREE.SphereGeometry(1, 14, 10);
  bodyPart(ribcageGeo, spineGrp, 0, 0.58, 0.02, 0.44, 0.48, 0.36);
  // Xương ức (Sternum)
  bodyPart(gCyl, spineGrp, 0, 0.62, 0.32, 0.06, 0.42, 0.04);

  // Khung vai (Shoulder Clavicle Frame)
  var shoulderGrp=new THREE.Group(); shoulderGrp.position.set(0, 0.95, 0); spineGrp.add(shoulderGrp);
  // Xương đòn & bả vai
  bodyPart(gCyl, shoulderGrp, 0, 0.02, 0, 0.08, 1.25, 0.08);
  shoulderGrp.children[shoulderGrp.children.length-2].rotation.z = Math.PI / 2;
  shoulderGrp.children[shoulderGrp.children.length-1].rotation.z = Math.PI / 2;
  bodyPart(gSph, shoulderGrp, -0.58, 0.02, 0, 0.16, 0.16, 0.16); // Khớp vai trái
  bodyPart(gSph, shoulderGrp,  0.58, 0.02, 0, 0.16, 0.16, 0.16); // Khớp vai phải

  // Hai cánh tay (Arms - Upper Arm, Forearm, Hands in typing posture)
  var lArmGrp=new THREE.Group(); lArmGrp.position.set(-0.60, 0, 0); shoulderGrp.add(lArmGrp);
  bodyPart(gCyl, lArmGrp, 0, -0.26, 0, 0.11, 0.48, 0.11); // Bắp tay trái
  bodyPart(gSph, lArmGrp, 0, -0.52, 0, 0.10, 0.10, 0.10); // Khuỷu tay trái
  var lForearmGrp=new THREE.Group(); lForearmGrp.position.set(0, -0.52, 0); lArmGrp.add(lForearmGrp);
  lForearmGrp.rotation.x = -Math.PI / 2.3; // Cẳng tay hướng về bàn phím
  lForearmGrp.rotation.y = -0.25;
  bodyPart(gCyl, lForearmGrp, 0, -0.24, 0, 0.09, 0.46, 0.09); // Cẳng tay trái
  bodyPart(gBox, lForearmGrp, 0, -0.52, 0, 0.14, 0.06, 0.18); // Bàn tay trái

  var rArmGrp=new THREE.Group(); rArmGrp.position.set(0.60, 0, 0); shoulderGrp.add(rArmGrp);
  bodyPart(gCyl, rArmGrp, 0, -0.26, 0, 0.11, 0.48, 0.11); // Bắp tay phải
  bodyPart(gSph, rArmGrp, 0, -0.52, 0, 0.10, 0.10, 0.10); // Khuỷu tay phải
  var rForearmGrp=new THREE.Group(); rForearmGrp.position.set(0, -0.52, 0); rArmGrp.add(rForearmGrp);
  rForearmGrp.rotation.x = -Math.PI / 2.3; // Cẳng tay hướng về bàn phím
  rForearmGrp.rotation.y = 0.25;
  bodyPart(gCyl, rForearmGrp, 0, -0.24, 0, 0.09, 0.46, 0.09); // Cẳng tay phải
  bodyPart(gBox, rForearmGrp, 0, -0.52, 0, 0.14, 0.06, 0.18); // Bàn tay phải

  // Cổ & Đốt sống cổ (Neck)
  var neckGrp=new THREE.Group(); neckGrp.position.set(0, 0.20, 0); shoulderGrp.add(neckGrp);
  bodyPart(gCyl, neckGrp, 0, 0.12, 0, 0.10, 0.26, 0.10);

  // Đầu & Khuôn mặt (Head & Face Anatomy)
  var headGrp=new THREE.Group(); headGrp.position.set(0, 0.32, 0); neckGrp.add(headGrp);
  // Hộp sọ (Cranium)
  bodyPart(gSph, headGrp, 0, 0.02, 0, 0.30, 0.35, 0.28);
  // Khuôn mặt & Xương gò má
  bodyPart(gSph, headGrp, 0, 0.06, 0.20, 0.18, 0.14, 0.12);
  // Cằm & Xương hàm (Jaw)
  bodyPart(gSph, headGrp, 0, -0.16, 0.12, 0.18, 0.14, 0.16);
  // Mắt Cyberpunk Hologram phát sáng
  var eyeMat=new THREE.MeshBasicMaterial({color:0x00ffff, transparent:true, opacity:0.95});
  mats.push(eyeMat);
  var eyeGeo=new THREE.SphereGeometry(0.042, 8, 6);
  addMesh(eyeGeo, eyeMat, headGrp, -0.11, 0.06, 0.25);
  addMesh(eyeGeo, eyeMat, headGrp,  0.11, 0.06, 0.25);
  // Tai 2 bên
  bodyPart(gSph, headGrp, -0.30, 0.02, 0, 0.04, 0.10, 0.07);
  bodyPart(gSph, headGrp,  0.30, 0.02, 0, 0.04, 0.10, 0.07);

  // Bụi hạt phát sáng không gian (Ambient Particles)
  var pa=new Float32Array(150);
  for(var i=0; i<150; i++) pa[i]=(Math.random()-0.5)*11;
  var pg=new THREE.BufferGeometry();
  pg.setAttribute('position', new THREE.BufferAttribute(pa,3));
  scene.add(new THREE.Points(pg, new THREE.PointsMaterial({color:0x00cfff, size:0.045, transparent:true, opacity:0.35})));

  // Kéo chuột để xoay góc nhìn 3D
  var drag=false, lx=0, ly=0, ry=-0.12, rx=0.04;
  renderer.domElement.addEventListener('mousedown', function(e){drag=true; lx=e.clientX; ly=e.clientY;});
  window.addEventListener('mousemove', function(e){if(!drag)return; ry+=(e.clientX-lx)*0.012; rx+=(e.clientY-ly)*0.012; lx=e.clientX; ly=e.clientY;});
  window.addEventListener('mouseup', function(){drag=false;});
  renderer.domElement.addEventListener('touchstart', function(e){lx=e.touches[0].clientX; ly=e.touches[0].clientY;}, {passive:true});
  renderer.domElement.addEventListener('touchmove', function(e){ry+=(e.touches[0].clientX-lx)*0.012; rx+=(e.touches[0].clientY-ly)*0.012; lx=e.touches[0].clientX; ly=e.touches[0].clientY;}, {passive:true});

  // ── XỬ LÝ GÓC THỜI GIAN THỰC CÓ DẤU (REAL-TIME SIGNED ROTATION) ──
  var D2R=Math.PI/180;
  var tHead=0, tNeck=0, tSh=0, tTr=0, tHip=0, curSc=100;
  var cHead=0, cNeck=0, cSh=0, cTr=0, cHip=0;

  window._setPostureMetrics=function(m, sc){
    curSc = (sc != null) ? sc : 100;
    // Dùng góc CÓ DẤU: âm (-) = nghiêng sang phải người dùng, dương (+) = nghiêng sang trái người dùng
    var rawHead = (m.head_tilt_signed_deg != null) ? m.head_tilt_signed_deg : (m.head_tilt_deg || 0);
    var rawSh   = (m.shoulder_tilt_signed_deg != null) ? m.shoulder_tilt_signed_deg : (m.shoulder_tilt_deg || 0);
    var rawTr   = (m.trunk_lean_signed_deg != null) ? m.trunk_lean_signed_deg : (m.trunk_lean_deg || 0);
    var rawHip  = (m.hip_tilt_signed_deg != null) ? m.hip_tilt_signed_deg : (m.hip_tilt_deg || 0);
    // v15: góc là TƯƠNG ĐỐI (đầu so với vai, vai so với thân, thân so với camera).
    // Gập người về trước ước lượng từ độ tụt của đầu so với mức ngồi chuẩn (0,42 bề rộng vai).
    var rise = m.head_rise_ratio;
    var rawNeck = (rise != null && rise > 0) ? Math.max(0, Math.min(1, (0.42 - rise) / 0.42)) * 50
                                             : ((m.neck_angle_deg != null) ? m.neck_angle_deg : 0);

    tHead = rawHead * D2R;
    tNeck = rawNeck * D2R;
    tSh   = rawSh   * D2R;
    tTr   = rawTr   * D2R;
    tHip  = rawHip  * D2R;
  };
  window._set3D=function(s){ curSc=s; };

  var T=0;
  var _prevBad=null, _prevCol=null;

  (function anim(){
    requestAnimationFrame(anim);
    if(document.hidden || !_onScreen) return; // ẩn tab hoặc cuộn khỏi màn hình → không vẽ
    T += 0.012;
    var LF = 0.14; // Hệ số Lerp làm mượt chuyển động tức thì

    cHead += (tHead - cHead) * LF;
    cNeck += (tNeck - cNeck) * LF;
    cSh   += (tSh   - cSh)   * LF;
    cTr   += (tTr   - cTr)   * LF;
    cHip  += (tHip  - cHip)  * LF;

    /* ── ĐIỀU KHIỂN CÁC KHỚP XƯƠNG THỜI GIAN THỰC THEO NGƯỜI DÙNG ── */
    // 1. Thân & Cột sống: nghiêng Z theo thân (cTr), uốn cong X theo gù lưng (cNeck)
    // Cây khớp: pelvis → spine → shoulder → neck → head (góc quay là góc CỤC BỘ so với khớp cha)
    // 4. Hông / xương chậu (so với camera)
    pelvisGrp.rotation.z = -cHip * 0.45;
    // 1. Thân: muốn góc thế giới = −cTr → bù lại phần nghiêng của khớp cha (pelvis)
    spineGrp.rotation.z = -cTr + cHip * 0.45;
    spineGrp.rotation.x = cNeck * 0.40;

    // 2. Khung vai: lệch vai so với thân
    shoulderGrp.rotation.z = -cSh * 0.85;

    // 3. Cổ & đầu: cúi theo độ gập, nghiêng đầu so với đường vai
    neckGrp.rotation.x = cNeck * 0.50;
    headGrp.rotation.z = -cHead;
    headGrp.rotation.x = cNeck * 0.25;

    // 5. Hai cánh tay bù góc vai để tay buông tự nhiên
    lArmGrp.rotation.z = cSh * 0.35;
    rArmGrp.rotation.z = -cSh * 0.35;

    // Góc quay toàn cảnh do người dùng kéo chuột
    root.rotation.y = ry;
    root.rotation.x = Math.max(-0.4, Math.min(0.4, rx));

    /* ── ĐỔI MÀU HOLOGRAM THEO ĐIỂM TƯ THẾ THỰC TẾ ── */
    var bad = (curSc < 60);
    var warn = (curSc >= 60 && curSc < 80);
    var col = bad ? C_BAD : (warn ? C_WARN : C_OK);

    if(bad || warn || _prevBad !== bad || _prevCol !== col){
      var pulse = bad ? (0.60 + 0.25*Math.sin(T*4.5)) : (warn ? (0.55 + 0.15*Math.sin(T*3)) : 0.65);
      var solidOp = bad ? (0.35 + 0.15*Math.sin(T*4.5)) : 0.22;
      mats.forEach(function(m){
        if(m.wireframe){ m.color.setHex(col); m.opacity = pulse; }
        else if(m.isMeshPhongMaterial){
          m.color.setHex(col); m.emissive.setHex(col);
          m.emissiveIntensity = bad ? (0.3 + 0.2*Math.sin(T*4.5)) : 0.16;
          m.opacity = solidOp;
        }
      });
      ptL.color.setHex(col); ptL.intensity = bad ? (2.8 + 1.0*Math.sin(T*4.5)) : 2.2;
      dL.color.setHex(col);
      _prevBad = bad; _prevCol = col;
    }

    renderer.render(scene, cam);
  })();

  new ResizeObserver(function(){ var w=wrap.clientWidth; renderer.setSize(w,w); }).observe(wrap);
}

/* ── WEB SPEECH API ────────────────────────────────────────── */
var _voiceOn=true, _speaking=false, _lastSpoken=0, _COOL=12000;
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
function initVoice(){
  if(!window.speechSynthesis){console.warn('Speech synthesis not supported');return;}
  speechSynthesis.getVoices();
  if(speechSynthesis.onvoiceschanged!==undefined)speechSynthesis.onvoiceschanged=function(){speechSynthesis.getVoices();};
}
function speakVI(text){
  if(!_voiceOn||_speaking||!window.speechSynthesis)return;
  var now=Date.now(); if(now-_lastSpoken<_COOL)return;
  _lastSpoken=now; _speaking=true;
  var u=new SpeechSynthesisUtterance(text);
  u.lang='vi-VN'; u.rate=0.88; u.pitch=1; u.volume=1;
  var voices=speechSynthesis.getVoices();
  var vi=voices.find(function(v){return v.lang==='vi-VN'||v.lang.startsWith('vi');});
  if(vi)u.voice=vi;
  u.onend=function(){_speaking=false;};
  u.onerror=function(){_speaking=false;};
  speechSynthesis.cancel();
  speechSynthesis.speak(u);
}
function speakAlert(reason){
  var key=reason||'DEFAULT';
  var msg=_VI_MSGS[key]||_VI_MSGS['DEFAULT'];
  speakVI(msg);
}
var voiceOnGlobal=true;
function toggleVoiceBadge(){
  voiceOnGlobal=!voiceOnGlobal; _voiceOn=voiceOnGlobal;
  var el=document.getElementById('vbadge-t');
  if(el)el.textContent=voiceOnGlobal?'Voice ON':'Voice OFF';
  var b=document.getElementById('voice-badge');
  if(b)b.style.opacity=voiceOnGlobal?'1':'0.45';
  fetch('/api/voice/toggle',{method:'POST'}).catch(function(){});
}

function resetArduino(){
  if(!confirm('Reset kết nối Arduino?')) return;
  fetch('/api/arduino/reset',{method:'POST'})
    .then(function(r){return r.json();})
    .then(function(d){console.log('Arduino reset:',d);})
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

  // Tạm dừng giọng đọc bot & tạm dừng lắng nghe nền nếu có
  if(window.speechSynthesis) speechSynthesis.cancel();
  if(_wakeModeEnabled) _stopWakeListening();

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
        if(d.success && d.text && d.text.trim()){
          var inp = document.getElementById('chat-input');
          if(inp) inp.value = d.text.trim();
          sendChat();
        } else {
          addChatBubble('🎤 Chưa nghe rõ giọng nói. Hãy nói to và gần micro hơn một chút nhé!', 'bot');
        }
        if(_wakeModeEnabled) setTimeout(_startDesktopWakeListening, 500);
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

/* ── HỘI THOẠI RẢNH TAY KIỂU SIRI ─────────────────────────────────────────
   Toàn bộ logic nằm trong /static/js/wake.js: gọi tên → mở PHIÊN HỘI THOẠI (28 s im lặng mới đóng),
   trong phiên hỏi gì cũng được; SpeechRecognition → /api/voice/ask, dự phòng VAD → /api/voice/turn. Các tên hàm dưới đây giữ lại để toggleMic() cũ vẫn gọi được. */
var _wakeModeEnabled = true;
function _stopWakeListening(){ if(window.PGWake) PGWake.pause('manual-mic'); }
function _startDesktopWakeListening(){ if(window.PGWake) PGWake.resume('manual-mic'); }
function _updateWakeStatusPill(){}

function _applyVoiceAction(action, data){
  if(action === 'camera_on'){
    var btnOn = document.getElementById('btnCamOn');
    if(btnOn){ btnOn.disabled = false; btnOn.classList.add('active'); }
    setPill('mpill', 'pill-manual', '🔴 Manual');
    setPill('cpill', 'p-g', 'Camera On');
  }else if(action === 'camera_off'){
    setPill('cpill', 'pill', 'Camera Off');
  }else if(action === 'start_timer'){
    updateTimerDisplay(((data && data.minutes) || 30) * 60);
  }else if(action === 'stop_timer'){
    updateTimerDisplay(null);
  }
}

function initWakeWordSupport(){
  if(!window.PGWake){ console.warn('[Wake] Chưa tải được /static/js/wake.js'); return; }
  PGWake.init({
    pill: 'wpill', pillText: 'wpt',
    onWake: function(){ _openChatPanelWithBounce(); },     // nghe thấy "Trợ lý ơi" → mở phiên hội thoại
    onConversation: function(open, why){
      // Trong phiên: hỏi gì cũng được, không cần gọi tên lại
      sv('chat-status', open ? '🎙️ Đang hội thoại — hỏi gì cũng được' :
                        (why === 'timeout' ? 'Đã kết thúc hội thoại' : 'Sẵn sàng'));
    },
    onStop: function(){ if(window.speechSynthesis) speechSynthesis.cancel(); },
    onUserText: function(t){ _openChatPanelWithBounce(); addChatBubble(t, 'user'); },
    onReply: function(t){
      _openChatPanelWithBounce(); addChatBubble(t, 'bot');
      if(navigator.vibrate) navigator.vibrate([40, 50, 40]);
    },
    onAction: _applyVoiceAction,
    pickVoice: function(lang){
      return window.speechSynthesis ? _pickBestVoice(speechSynthesis.getVoices(), lang || 'vi') : null;
    },
    readMath: function(){ return !!window._readMathEnabled; },
    isMuted: function(){ return !!window._ttsMuted; }
  });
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

function addChatBubble(text, who, imageDataUrl){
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
  if(!isUser && window.renderMathInElement){
    try{
      renderMathInElement(bubble, {
        delimiters: [
          {left: '$$', right: '$$', display: true},
          {left: '\\[', right: '\\]', display: true},
          {left: '$', right: '$', display: false},
          {left: '\\(', right: '\\)', display: false}
        ],
        throwOnError: false
      });
    }catch(e){ console.warn('KaTeX render error:', e); }
  }

  var time = document.createElement('span');
  time.className = 'chat-time';
  time.textContent = _chatTimeNow();

  col.appendChild(bubble);
  col.appendChild(time);
  // ── Priority #1: feedback cho lờ i khuyên của AI ──
  if(!isUser){
    var fb=document.createElement('div');
    fb.className='chat-fb';
    fb.innerHTML='<span class="chat-fb-btn" onclick="sendFeedback(this,true)" title="Lờ i khuyên này hữu ích">👍 Hữu ích</span>'
                +'<span class="chat-fb-btn" onclick="sendFeedback(this,false)" title="Lờ i khuyên này chưa hữu ích">👎</span>';
    col.appendChild(fb);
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

function toggleChatPanel(){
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

  fetch('/api/chat', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({message: text, session_id: _chatSessionId, image: imageToSend || undefined,
                          read_math: !!window._readMathEnabled})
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
    addChatBubble(reply, 'bot');
    speakMixed(replySpeech);
  })
  .catch(function(e){
    hideTyping();
    sv('chat-status', 'Lỗi kết nối');
    addChatBubble('Không thể kết nối tới máy chủ chatbot.', 'bot');
  });
}

/* ── ĐỌC GIỌNG NÓI SONG NGỮ (Việt/Anh tự chuyển giọng theo từng đoạn) ──── */
var _ttsMuted = false;           // true = đã tắt giọng đọc (lệnh "không cần đọc" hoặc bấm nút)
var _bilingualVoiceMode = true;  // true = song ngữ tự chuyển giọng | false = một giọng Việt duy nhất

// Danh sách thuật ngữ/tên riêng chắc chắn nên đọc bằng giọng Anh (so khớp không phân biệt hoa/thường)
var _EN_TERMS = ['Groq','PostureGuard','LaTeX','Markdown','KaTeX','Chrome','Edge','OpenAI','Google',
  'GitHub','Python','JavaScript','Windows','MacOS','Linux','WiFi','Bluetooth','Arduino',
  'YOLO','Compound','Llama','GPT','ChatGPT','FastAPI','OpenCV','Claude','Anthropic','Qwen',
  'API','SDK','JSON','HTML','CSS','URL','HTTP','HTTPS','CPU','GPU','RAM','SSD','AI','ML'];
var _EN_TERMS_LOWER = _EN_TERMS.map(function(w){ return w.toLowerCase(); });


function _wordLangClass(word){
  var lower = word.toLowerCase();
  if(_EN_TERMS_LOWER.indexOf(lower) !== -1) return 'en';        // khớp danh sách thuật ngữ/tên riêng đã biết
  if(/^[A-Z]{2,6}$/.test(word)) return 'en';                     // chữ viết hoa toàn bộ kiểu acronym (API, CPU, GPT...)
  return 'vi';                                                    // mặc định: tiếng Việt (an toàn, tránh đọc sai)
}

/** Tách văn bản thành các đoạn liền mạch theo ngôn ngữ (vi/en) để đọc bằng giọng phù hợp. */
function _splitByLanguage(text){
  var tokens = text.match(/[\p{L}\p{N}]+|[^\p{L}\p{N}]+/gu) || [text];
  var segments = [];
  var currentLang = 'vi';
  var buffer = '';
  tokens.forEach(function(tok){
    var isWord = /[\p{L}\p{N}]/u.test(tok);
    var cls = isWord ? _wordLangClass(tok) : 'neutral';
    if(cls === 'neutral' || cls === currentLang){
      buffer += tok;
    }else{
      if(buffer) segments.push({text: buffer, en: currentLang === 'en'});
      currentLang = cls;
      buffer = tok;
    }
  });
  if(buffer) segments.push({text: buffer, en: currentLang === 'en'});
  return segments;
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

var _ttsNoEnglishVoiceWarned = false;
window._activeTtsUtterances = [];

function speakMixed(text){
  if(!window.speechSynthesis || !text) return;
  speechSynthesis.cancel();
  if(_ttsMuted) return;

  window.speechSynthesis.resume();
  var voices = speechSynthesis.getVoices();
  var viVoice = _pickBestVoice(voices, 'vi');
  var enVoice = _pickBestVoice(voices, 'en-us') || _pickBestVoice(voices, 'en');

  if(!enVoice && !_ttsNoEnglishVoiceWarned && _bilingualVoiceMode){
    _ttsNoEnglishVoiceWarned = true;
    console.warn('[Voice] Chưa có voice English, dùng fallback tiếng Việt');
  }

  window._activeTtsUtterances = [];

  if(!_bilingualVoiceMode){
    var uAll = new SpeechSynthesisUtterance(text);
    uAll.rate = 0.97; uAll.pitch = 1.0; uAll.lang = 'vi-VN';
    if(viVoice) uAll.voice = viVoice;
    window._activeTtsUtterances.push(uAll);
    uAll.onend = function(){ window._activeTtsUtterances = []; };
    uAll.onerror = function(){ window._activeTtsUtterances = []; };
    window.speechSynthesis.resume();
    speechSynthesis.speak(uAll);
    return;
  }

  var segments = _splitByLanguage(text);
  segments.forEach(function(seg, sIdx){
    if(!seg.text || !seg.text.trim()) return;
    var u = new SpeechSynthesisUtterance(seg.text);
    if(seg.en && enVoice){
      u.lang = 'en-US'; u.voice = enVoice; u.rate = 1.0; u.pitch = 1.0;
    }else{
      u.lang = 'vi-VN'; if(viVoice) u.voice = viVoice; u.rate = 0.97; u.pitch = 1.0;
    }
    window._activeTtsUtterances.push(u);
    if(sIdx === segments.length - 1){
      u.onend = function(){ window._activeTtsUtterances = []; };
      u.onerror = function(){ window._activeTtsUtterances = []; };
    }
    window.speechSynthesis.resume();
    speechSynthesis.speak(u);
  });
}

function toggleTtsMute(){
  _ttsMuted = !_ttsMuted;
  if(_ttsMuted && window.speechSynthesis) speechSynthesis.cancel();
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
  fetch('/api/feedback',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({useful:useful})})
  .then(function(r){return r.json();})
  .then(function(d){
    if(d.success){
      el.parentElement.innerHTML=useful?'✅ Cảm ơn góp ý của bạn!':'📝 Đã ghi nhận, AI sẽ cải thiện!';
    }else{
      el.parentElement.innerHTML='⚠️ Chưa có log nào để gắn feedback';
    }
  })
  .catch(function(){});
}

/* ── Priority #2: Báo cáo sức khỏe 7 ngày từ GROQ ── */
function askHealthReport(){
  sv('chat-status','Đang tổng hợp báo cáo 7 ngày...');
  showTyping();
  fetch('/api/health/report')
  .then(function(r){return r.json();})
  .then(function(d){
    hideTyping(); sv('chat-status','Sẵn sàng');
    if(d.success && d.report){
      addChatBubble('📈 BÁO CÁO SỨC KHỎE 7 NGÀY\n\n'+d.report,'bot');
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
}
function setMet(id,bid,val,thr){
  var el=document.getElementById(id),bar=document.getElementById(bid); if(!el||!bar)return;
  var v=Math.abs(parseFloat(val)||0); el.textContent=v.toFixed(1)+'°';
  var pct=Math.min(100,(v/thr)*100); bar.style.width=pct+'%';
  if(pct<60){el.className='mc-v mv-ok';bar.style.background='var(--c2)';}
  else if(pct<90){el.className='mc-v mv-w';bar.style.background='var(--c4)';}
  else{el.className='mc-v mv-b';bar.style.background='var(--c3)';}
}
function setScore(n){
  n=Math.max(0,Math.min(100,parseInt(n)||0));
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
  var b=document.getElementById('ab');if(!b)return;
  var ic=b.querySelector('.ab-ic'),t=document.getElementById('abt'),s=document.getElementById('abs');
  if(bad){b.className='ab ab-bad';if(ic)ic.textContent='⚠️';if(t){t.textContent='Sai tư thế!';t.style.color='var(--c3)';}if(s)s.textContent=reason||'Vui lòng điều chỉnh tư thế';}
  else{b.className='ab ab-ok';if(ic)ic.textContent='✅';if(t){t.textContent='Tư thế tốt';t.style.color='var(--c2)';}if(s)s.textContent='Không phát hiện lỗi tư thế';}
}
var alertHist=[],prevSt=null;
function addHist(r){
  alertHist.unshift({r:r,t:new Date().toLocaleTimeString('vi-VN')});
  if(alertHist.length>25)alertHist.pop();
  var el=document.getElementById('hist');
  if(el)el.innerHTML=alertHist.map(function(h){return '<div class="hi"><span style="font-size:14px">⚠️</span><span class="hi-r">'+h.r+'</span><span class="hi-t">'+h.t+'</span></div>';}).join('');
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

var _isManualActive = false;
function toggleManual(){
  _isManualActive = !_isManualActive;
  var btnOn=document.getElementById('btnCamOn');
  var btnOff=document.getElementById('btnCamOff');

  // Optimistic UI Update tức thì trong 0 mili-giây
  if(_isManualActive){
    if(btnOn) { btnOn.disabled=false; btnOn.classList.add('active'); btnOn.style.opacity='1'; }
    if(btnOff) { btnOff.disabled=false; btnOff.classList.add('active'); btnOff.style.opacity='1'; }
    setPill('mpill','pill-manual','🔴 Manual');
  }else{
    if(btnOn) { btnOn.disabled=true; btnOn.classList.remove('active'); btnOn.style.opacity='0.5'; }
    if(btnOff) { btnOff.disabled=true; btnOff.classList.remove('active'); btnOff.style.opacity='0.5'; }
    setPill('mpill','pill','🔹 Auto');
  }
  _syncModeSwitcherUI();

  fetch('/api/camera/manual/toggle',{method:'POST'})
    .then(function(r){return r.json();})
    .then(function(d){
      _isManualActive = !!d.manual_mode;
      _syncModeSwitcherUI();
    })
    .catch(function(){});
}

/** Bấm vào 1 trong 2 ô của thanh Liquid Glass Tự động/Thủ công. */
function setModeSwitch(target){
  var wantManual = (target === 'manual');
  if(wantManual === _isManualActive){ _syncModeSwitcherUI(); return; } // đã đúng trạng thái rồi
  toggleManual(); // hàm hiện có — tự đảo trạng thái + gọi API + cập nhật UI
}

/** Đồng bộ vị trí viên nhộng trượt + trạng thái active theo _isManualActive hiện tại. */
function _syncModeSwitcherUI(){
  var nav = document.getElementById('modeSwitcher');
  var btnAuto = document.getElementById('modeBtnAuto');
  var btnManual = document.getElementById('modeBtnManual');
  if(!nav) return;
  nav.classList.toggle('pos-1', _isManualActive);
  if(btnAuto) btnAuto.classList.toggle('active', !_isManualActive);
  if(btnManual) btnManual.classList.toggle('active', _isManualActive);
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
    cooldown_sec:parseFloat(document.getElementById('sl-cd').value)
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
      var manual=d.manual_mode;
      
      if(d.alert && d.alert.seq !== window._pgAlertSeq){
        if(window._pgAlertSeq !== undefined){
          if(d.alert.kind === 'timer_alert') speakVI('Hết giờ làm việc rồi, đứng dậy đi lại và nghỉ ngơi một chút nhé.');
          else speakAlert((d.alert.types && d.alert.types[0]) || d.alert.reason);
        }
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
      if(d.edge_online===false){
        // Bản cloud: PC Mini tắt → không phải lỗi, chỉ là camera chờ
        setPill('cpill','pill','PC Mini đang tắt');
        camOn=false;
      }else{
        setPill('cpill',camOn?'p-g':'pill',camOn?'Camera On':'Camera Off');
      }
      setPill('spill',bad?'p-r':camOn?'p-g':'pill',bad?'SAI TƯ THẾ':camOn?'Tốt':'Chờ...');
      setPill('apill',s.connected?'p-a':'pill',s.connected?'Arduino OK':'No Arduino');
      setPill('mpill',manual?'pill-manual':'pill',manual?'🔴 Manual':'🔹 Auto');
      _isManualActive = !!manual;
      _syncModeSwitcherUI();
      
      var btnOn=document.getElementById('btnCamOn');
      var btnOff=document.getElementById('btnCamOff');
      if(manual){
        btnOn.disabled=false;
        btnOn.classList.add('active');
        btnOff.disabled=false;
        btnOff.classList.add('active');
      }else{
        btnOn.disabled=true;
        btnOn.classList.remove('active');
        btnOff.disabled=true;
        btnOff.classList.remove('active');
      }
      
      sv('ard-p',s.port||'Chưa kết nối');
      if(bad){
        setAlert(true,d.last_reason);
        if(prevSt!=='BAD_POSTURE'){addHist(d.last_reason||'Sai tu the'); if(!d.alert && !('alert' in d)) speakAlert(d.last_reason);}
      }else setAlert(false,'');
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
      sv('sn-d',s.distance_cm>0?s.distance_cm+'cm':'--'); sv('sn-s',s.score||'--');
      sv('sn-st',s.status||'--'); sv('sn-ir',(s.ir_left||'?')+'|'+(s.ir_right||'?'));
      var dp=s.distance_cm>0?Math.min(100,Math.max(0,(s.distance_cm-10)/90*100)):50;
      var df=document.getElementById('df'); if(df)df.style.width=dp+'%';
      sv('ft-st',camOn?(bad?'⚠ Sai tu the':'✓ Dang giam sat'):'Chờ bật camera...');
      sv('mc-st',bad?'⚠ SAI TƯ THẾ':'✓ ỔN ĐỊNH');
      
      if(d.timer_active!==undefined && d.timer_remaining!==undefined){
        updateTimerDisplay(d.timer_active ? d.timer_remaining : null);
      }
      
      if(!synced&&d.settings){
        synced=true; var sl=d.settings;
        syncSl('sl-hd','v-hd',sl.head_tilt,'°'); syncSl('sl-hn','v-hn',sl.hunch_angle,'°');
        syncSl('sl-sh','v-sh',sl.shoulder_tilt,'°'); syncSl('sl-tr','v-tr',sl.trunk_lean,'°');
        syncSl('sl-hp','v-hp',sl.hip_tilt,'°'); syncSl('sl-el','v-el',sl.elbow_max,'°');
        syncSl('sl-du','v-du',sl.required_duration,'s'); syncSl('sl-cd','v-cd',sl.cooldown_sec,'s');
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
<!-- ── BẢNG "MÁY NÀY": mã máy (cho ESP32), liên kết điện thoại bằng QR/mã 6 số, PIN dự phòng ── -->
<div id="devPanel" role="dialog" aria-modal="true" aria-labelledby="dpTitle" onclick="if(event.target===this)closeDevicePanel()">
  <div class="dp-box">
    <div class="dp-h"><span id="dpTitle">🖥️ Máy này</span><button class="dp-x" type="button" onclick="closeDevicePanel()" aria-label="Đóng">×</button></div>
    <div class="dp-sec">
      <div class="dp-t">Mã máy</div>
      <div class="dp-s">Trình duyệt này tự được nhận diện — không cần đăng nhập. Điền mã này vào <b>DEVICE_ID</b> của ESP32.</div>
      <div class="dp-id"><code id="dpId">--</code><button class="dp-btn" type="button" onclick="copyDeviceId()">Sao chép</button></div>
    </div>
    <div class="dp-sec">
      <div class="dp-t">Thêm điện thoại / máy khác</div>
      <div class="dp-s">Quét QR bằng camera điện thoại, hoặc nhập mã 6 số ở trang /login. Mã dùng 1 lần, hết hạn sau 5 phút.</div>
      <div id="dpLink" style="display:none">
        <div class="dp-code" id="dpCode">------</div>
        <div id="dpQr"></div>
        <div class="dp-s" style="text-align:center" id="dpExp"></div>
      </div>
      <div class="dp-row"><button class="dp-btn pri" type="button" onclick="createLinkCode()">Tạo mã liên kết</button></div>
    </div>
    <div class="dp-sec">
      <div class="dp-t">Đặt tên &amp; PIN (dự phòng)</div>
      <div class="dp-s" id="dpPinState">Đặt PIN để đăng nhập lại được nếu trình duyệt bị xoá dữ liệu.</div>
      <input class="dp-in" id="dpName" placeholder="Tên máy (để trống = giữ mã hiện tại)" autocomplete="off" maxlength="40">
      <input class="dp-in" id="dpPin" type="password" inputmode="numeric" placeholder="PIN mới (ít nhất 4 ký tự)" autocomplete="new-password" maxlength="32">
      <div class="dp-row"><button class="dp-btn" type="button" onclick="saveDevicePin()">Lưu tên &amp; PIN</button></div>
      <div class="dp-msg" id="dpMsg"></div>
    </div>
    <div class="dp-sec">
      <div class="dp-row">
        <a class="dp-btn" href="/login">Mở máy khác</a>
        <button class="dp-btn dng" type="button" onclick="logoutDevice()">Rời máy này</button>
      </div>
    </div>
  </div>
</div>
<script>
var _qrLibLoading = null, _linkTimer = null;
function _loadQrLib(){
  if(window.qrcode) return Promise.resolve();
  if(!_qrLibLoading) _qrLibLoading = new Promise(function(ok, fail){
    var s = document.createElement('script');
    s.src = 'https://cdnjs.cloudflare.com/ajax/libs/qrcode-generator/1.4.4/qrcode.min.js';
    s.onload = ok; s.onerror = fail; document.head.appendChild(s);
  });
  return _qrLibLoading;
}
function openDevicePanel(){
  document.getElementById('devPanel').classList.add('open');
  fetch('/api/me',{credentials:'same-origin'}).then(function(r){return r.json();}).then(function(me){
    sv('dpId', me.id);
    document.getElementById('dpName').placeholder = 'Tên máy (để trống = giữ "' + me.id + '")';
    sv('dpPinState', me.has_pin ? '✅ Máy đã có PIN — đăng nhập lại ở /login bằng tên + PIN.'
                                : 'Chưa có PIN. Đặt PIN để đăng nhập lại được nếu trình duyệt bị xoá dữ liệu.');
  }).catch(function(){});
}
function closeDevicePanel(){
  document.getElementById('devPanel').classList.remove('open');
  if(_linkTimer){ clearInterval(_linkTimer); _linkTimer = null; }
}
function copyDeviceId(){
  var id = document.getElementById('dpId').textContent;
  (navigator.clipboard ? navigator.clipboard.writeText(id) : Promise.reject()).then(function(){
    sv('dpMsg', '📋 Đã sao chép mã máy ' + id);
  }).catch(function(){ sv('dpMsg', 'Mã máy: ' + id + ' (sao chép thủ công)'); });
}
function createLinkCode(){
  fetch('/api/link/create',{method:'POST',credentials:'same-origin'}).then(function(r){return r.json();}).then(function(d){
    if(!d.success) return;
    document.getElementById('dpLink').style.display = '';
    sv('dpCode', d.code.slice(0,3) + ' ' + d.code.slice(3));
    var box = document.getElementById('dpQr'); box.innerHTML = '';
    _loadQrLib().then(function(){
      var q = qrcode(0, 'M'); q.addData(d.url); q.make();
      box.innerHTML = q.createImgTag(5, 0);
      var img = box.querySelector('img'); if(img) img.alt = 'QR liên kết tới máy này';
    }).catch(function(){ box.textContent = d.url; });
    var left = d.expires_in;
    if(_linkTimer) clearInterval(_linkTimer);
    sv('dpExp', 'Còn 5:00');
    _linkTimer = setInterval(function(){
      left--;
      sv('dpExp', left > 0 ? 'Còn ' + Math.floor(left/60) + ':' + String(left%60).padStart(2,'0') : 'Mã đã hết hạn — tạo mã mới');
      if(left <= 0){ clearInterval(_linkTimer); _linkTimer = null; }
    }, 1000);
  }).catch(function(){ sv('dpMsg', 'Không tạo được mã, thử lại nhé.'); });
}
function saveDevicePin(){
  var name = document.getElementById('dpName').value.trim(), pin = document.getElementById('dpPin').value;
  fetch('/api/device/setup',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({name:name, pin:pin})}).then(function(r){return r.json();}).then(function(d){
    if(d.success){
      sv('dpMsg', '✅ Đã lưu. Máy: ' + d.device.id + '. Đăng nhập lại ở /login bằng tên + PIN này.');
      sv('dpId', d.device.id); sv('devpt', d.device.id); document.getElementById('dpPin').value = '';
      try{ localStorage.setItem('pg_machine', d.device.id); }catch(e){}
    } else sv('dpMsg', '⚠️ ' + (d.error || 'Không lưu được'));
  }).catch(function(){ sv('dpMsg', '⚠️ Mất kết nối, thử lại nhé.'); });
}
document.addEventListener('keydown', function(e){ if(e.key === 'Escape') closeDevicePanel(); });
</script>
</body>
</html>"""


LOGIN_HTML = r"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>Đăng nhập PostureGuard</title>
<style>
:root{--bg:#040c18;--bg2:#071122;--bd:#172840;--bd2:#1e3350;--c1:#00e5ff;--c2:#00ff88;--c3:#ff4d6d;
  --tx:#e4f2ff;--txm:#7aa3c0;--sans:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif}
*{box-sizing:border-box;margin:0;padding:0}
body{min-height:100vh;display:flex;align-items:center;justify-content:center;padding:16px;font-family:var(--sans);
  color:var(--tx);background:radial-gradient(120% 90% at 50% 0%,rgba(0,229,255,.10),transparent 60%),var(--bg)}
.box{width:100%;max-width:380px;background:var(--bg2);border:1px solid var(--bd);border-radius:16px;padding:28px 24px}
.logo{display:flex;align-items:center;gap:10px;margin-bottom:22px}
.logo-ic{width:38px;height:38px;border-radius:10px;display:flex;align-items:center;justify-content:center;font-size:20px;
  background:linear-gradient(135deg,rgba(0,229,255,.15),rgba(0,255,136,.25));border:1px solid rgba(0,229,255,.5)}
h1{font-size:18px;font-weight:700}
.sub{font-size:13px;color:var(--txm);margin-top:2px}
label{display:block;font-size:13px;font-weight:600;margin:16px 0 6px}
input{width:100%;padding:12px 14px;border-radius:10px;border:1px solid var(--bd2);background:#0a1830;color:var(--tx);
  font-size:16px;outline:none}
input:focus{border-color:var(--c1);box-shadow:0 0 0 3px rgba(0,229,255,.15)}
.hint{font-size:12px;color:var(--txm);margin-top:6px;line-height:1.45}
.btns{display:flex;gap:10px;margin-top:22px}
button{flex:1;padding:13px;border-radius:10px;font-size:15px;font-weight:700;cursor:pointer}
#btn{border:0;color:#040c18;background:linear-gradient(135deg,var(--c2),var(--c1))}
#create{background:transparent;color:var(--c1);border:1px solid rgba(0,229,255,.45)}
button:disabled{opacity:.6;cursor:wait}
.err{display:none;margin-top:14px;padding:10px 12px;border-radius:10px;font-size:13px;line-height:1.4;
  border:1px solid rgba(255,77,109,.45);background:rgba(255,77,109,.1);color:#ffb3c0}
.err.info{border-color:rgba(0,229,255,.4);background:rgba(0,229,255,.08);color:#bdf3ff}
.foot{margin-top:18px;font-size:12px;color:var(--txm);line-height:1.5}
.or{display:flex;align-items:center;gap:10px;margin:22px 0 4px;color:var(--txm);font-size:12px}
.or:before,.or:after{content:"";flex:1;height:1px;background:var(--bd)}
#code{letter-spacing:.3em;text-align:center;font-size:22px;font-weight:700}
#linkbtn{margin-top:10px;width:100%;border:1px solid rgba(0,255,136,.45);background:transparent;color:var(--c2)}
.back{display:block;text-align:center;margin-top:16px;color:var(--c1);font-size:13px;text-decoration:none}
</style>
</head>
<body>
<form class="box" id="f" autocomplete="on">
  <div class="logo"><div class="logo-ic">🛡️</div><div><h1>PostureGuard AI</h1><div class="sub">Không bắt buộc đăng nhập — mở trang chủ là máy tự được nhận diện</div></div></div>
  <label for="code">Có mã liên kết 6 số?</label>
  <input id="code" inputmode="numeric" autocomplete="one-time-code" maxlength="7" placeholder="123 456">
  <button id="linkbtn" type="button">Vào bằng mã liên kết</button>
  <div class="or">hoặc đăng nhập máy đã đặt PIN</div>
  <label for="machine">Tên máy</label>
  <input id="machine" name="username" placeholder="vd: laptop-cua-vy" autocapitalize="off" autocorrect="off"
         spellcheck="false" autocomplete="username" maxlength="40" required>
  <div class="hint">Tự đặt tên dễ nhớ (chữ không dấu, số, dấu gạch ngang). ESP32 dùng đúng tên này.</div>
  <label for="pin">Mã PIN</label>
  <input id="pin" name="password" type="password" inputmode="numeric" autocomplete="current-password"
         placeholder="Ít nhất 4 ký tự" minlength="4" maxlength="32" required>
  <div class="btns">
    <button id="btn" type="submit">Đăng nhập</button>
    <button id="create" type="button">Tạo máy mới</button>
  </div>
  <div class="err" id="err" role="alert"></div>
  <div class="foot">Mã liên kết: mở trang trên máy đang dùng → bấm nhãn 🖥️ → <b>Tạo mã liên kết</b> (hoặc quét QR).
    Tên + PIN: đặt trong cùng bảng đó, dùng khi trình duyệt bị xoá dữ liệu.</div>
  <a class="back" href="/">← Về máy của trình duyệt này</a>
</form>
<script>
(function(){
  var f=document.getElementById('f'), m=document.getElementById('machine'), p=document.getElementById('pin'),
      b=document.getElementById('btn'), c=document.getElementById('create'), e=document.getElementById('err');
  var cid=null;
  try{ cid=localStorage.getItem('pg_client_id'); m.value=localStorage.getItem('pg_machine')||''; }catch(x){}
  if(!cid){ cid=(Date.now().toString(36)+Math.random().toString(36).slice(2,12)).slice(0,20); }
  (m.value ? p : m).focus();
  function show(text, info){ e.textContent=text; e.className='err'+(info?' info':''); e.style.display='block'; }
  function busy(on){ b.disabled=c.disabled=on; }
  function go(create){
    if(!f.reportValidity()) return;
    e.style.display='none'; busy(true);
    fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},credentials:'same-origin',
      body:JSON.stringify({machine:m.value.trim(), pin:p.value, create:create, client_id:cid})})
      .then(function(r){ return r.json().then(function(d){ return {ok:r.ok, d:d}; }); })
      .then(function(res){
        if(res.ok && res.d.success){
          try{ localStorage.setItem('pg_machine', m.value.trim()); localStorage.setItem('pg_client_id', res.d.client_id||cid); }catch(x){}
          location.replace('/');
          return;
        }
        busy(false);
        if(res.d.need_create){ show(res.d.error, true); c.focus(); }
        else { show(res.d.error || 'Đăng nhập không thành công.'); p.value=''; p.focus(); }
      })
      .catch(function(){ busy(false); show('Không kết nối được máy chủ (có thể đang khởi động ~1 phút), bạn thử lại nhé.'); });
  }
  var code=document.getElementById('code'), lb=document.getElementById('linkbtn');
  var q=new URLSearchParams(location.search).get('err');
  if(q==='link') show('Mã liên kết/QR sai hoặc đã hết hạn — tạo mã mới trên máy kia nhé.');
  if(q==='limit') show('Mạng này vừa tạo quá nhiều máy mới. Dùng mã liên kết hoặc tên + PIN, hay thử lại sau 1 giờ.');
  function useCode(){
    var v=code.value.replace(/\D/g,'');
    if(v.length!==6){ show('Mã liên kết gồm 6 chữ số.'); code.focus(); return; }
    lb.disabled=true; e.style.display='none';
    fetch('/api/link/use',{method:'POST',headers:{'Content-Type':'application/json'},credentials:'same-origin',
      body:JSON.stringify({code:v})}).then(function(r){ return r.json(); }).then(function(d){
        if(d.success){ try{ localStorage.setItem('pg_client_id', d.client_id); }catch(x){} location.replace('/'); return; }
        lb.disabled=false; show(d.error||'Mã không đúng.'); code.select();
      }).catch(function(){ lb.disabled=false; show('Không kết nối được máy chủ, thử lại nhé.'); });
  }
  lb.addEventListener('click', useCode);
  code.addEventListener('input', function(){ if(code.value.replace(/\D/g,'').length===6) useCode(); });
  f.addEventListener('submit', function(ev){ ev.preventDefault(); go(false); });
  c.addEventListener('click', function(){ go(true); });
})();
</script>
</body>
</html>"""
