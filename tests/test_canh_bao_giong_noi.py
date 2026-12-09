"""Bỏ trò chuyện 1-1 bằng giọng nói, GIỮ khung chat và giọng đọc cảnh báo tư thế.
Hàng đợi giọng đọc chạy thật bằng Node (speechSynthesis giả) — offline."""

import json
import os
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dashboard_html import DASHBOARD_HTML as HTML  # noqa: E402

NODE = shutil.which("node")


def _speech_block() -> str:
    start = HTML.index("/* ── GIỌNG ĐỌC CẢNH BÁO TƯ THẾ")
    return HTML[start:HTML.index("function speakAlert(", start)]


HARNESS = r"""
var spoken = [], cur = null, listeners = {}, banner = {hidden: true}, bodyCls = {};
Object.defineProperty(globalThis, "navigator", {value: {userActivation: {hasBeenActive: %(active)s}}, configurable: true});
global.document = {
  getElementById: function(id){ return id === 'ttsBanner' ? banner : null; },
  addEventListener: function(ev, fn){ listeners[ev] = fn; },
  removeEventListener: function(ev){ delete listeners[ev]; },
  body: {classList: {toggle: function(c, on){ bodyCls[c] = on; }}}
};
global.SpeechSynthesisUtterance = function(t){ this.text = t; };
global.speechSynthesis = {getVoices: function(){ return []; }, resume: function(){}, cancel: function(){ cur = null; },
  speak: function(u){ spoken.push(u.text); cur = u; }};
global.window = global;
global._pickBestVoice = function(){ return null; };
var _timers = [];
global.setTimeout = function(fn){ _timers.push(fn); return _timers.length; };
global.clearTimeout = function(){};
%(code)s
function finish(){ var u = cur; cur = null; if(u) u.onend(); var t = _timers.splice(0); t.forEach(function(f){ f(); }); }
initVoice();
var out = {};
%(scenario)s
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "cần Node.js")
class TestHangDoiGiongDoc(unittest.TestCase):
    def _run(self, scenario, active="true"):
        src = HARNESS % {"active": active, "code": _speech_block(), "scenario": scenario}
        r = subprocess.run([NODE, "-e", src], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_khong_cat_cau_dang_doc_va_gioi_han_3(self):
        out = self._run("""
          speakVI('A'); speakVI('B'); speakVI('C'); speakVI('D'); speakVI('E');
          out.first = spoken.slice();
          finish(); finish(); finish(); finish();
          out.all = spoken.slice();
        """)
        self.assertEqual(out["first"], ["A"])                    # câu mới không cắt câu đang đọc
        self.assertEqual(out["all"], ["A", "C", "D", "E"])       # chờ tối đa 3 câu, bỏ câu cũ nhất

    def test_chua_cham_trang_thi_hien_dai_nhac_va_doc_khi_cham(self):
        out = self._run("""
          speakVI('cũ'); speakVI('mới');
          out.before = spoken.slice(); out.banner = !banner.hidden;
          listeners.pointerdown();
          out.after = spoken.slice(); out.bannerAfter = !banner.hidden;
        """, active="false")
        self.assertEqual(out["before"], [])
        self.assertTrue(out["banner"])
        self.assertEqual(out["after"], ["mới"])                  # đọc câu mới nhất ngay trong thao tác
        self.assertFalse(out["bannerAfter"])

    def test_tat_giong_doc_thi_xoa_hang_doi(self):
        out = self._run("""
          speakVI('A'); speakVI('B'); _ttsClear(); _voiceOn = false; speakVI('C'); finish(); finish();
          out.all = spoken.slice();
        """)
        self.assertEqual(out["all"], ["A"])


class TestDaBoTroLyRanhTay(unittest.TestCase):
    def test_khong_con_tro_ly_xin_chao(self):
        for gone in ("/static/js/wake.js", 'id="wpill"', 'id="wakeBanner"', 'id="voiceHud"', 'id="pttBtn"',
                     "function initWakeWordSupport(", "function enableWakeAssistant(", "PGWake.init("):
            with self.subTest(gone=gone):
                self.assertNotIn(gone, HTML)

    def test_khung_chat_giu_nguyen(self):
        for kept in ('id="chat-input"', "function sendChat(", "function toggleMic(", 'id="mathpill"',
                     "read_math: !!window._readMathEnabled", 'id="wr-card"', 'id="voice-badge"'):
            with self.subTest(kept=kept):
                self.assertIn(kept, HTML)

    def test_canh_bao_tu_the_van_doc(self):
        self.assertIn("function speakAlert(reason)", HTML)
        self.assertIn('<div id="ttsBanner"', HTML)
        self.assertIn("if(!_voiceOn) _ttsClear();", HTML)


if __name__ == "__main__":
    unittest.main()
