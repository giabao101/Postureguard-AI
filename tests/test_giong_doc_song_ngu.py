"""Giọng đọc song ngữ Việt / Anh liền mạch (không "khựng" khi gặp từ tiếng Anh) + hàng đợi dùng chung với lời
nhắc tư thế. Chạy thật bằng Node với speechSynthesis giả — offline."""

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


def _block(start, end):
    i = HTML.index(start)
    return HTML[i:HTML.index(end, i)]


VI = {"name": "Microsoft HoaiMy Online (Natural) - Vietnamese (Vietnam)", "lang": "vi-VN"}
EN = {"name": "Microsoft Aria Online (Natural) - English (United States)", "lang": "en-US"}
MULTI = {"name": "Microsoft AvaMultilingual Online (Natural) - English (United States)", "lang": "en-US"}

HARNESS = r"""
var VOICES = %(voices)s, spoken = [], last = null, cancels = 0, _timers = [];
Object.defineProperty(globalThis, "navigator", {value: {userActivation: {hasBeenActive: true}}, configurable: true});
global.window = global;
global.document = {getElementById: function(){ return null; }, addEventListener: function(){},
                   removeEventListener: function(){}, body: {classList: {toggle: function(){}}}};
global.SpeechSynthesisUtterance = function(t){ this.text = t; };
global.speechSynthesis = {getVoices: function(){ return VOICES; }, resume: function(){},
  cancel: function(){ cancels++; last = null; },
  speak: function(u){ spoken.push({text: u.text, voice: u.voice ? u.voice.name : null, lang: u.lang, rate: u.rate}); last = u; }};
global.setTimeout = function(fn){ _timers.push(fn); return _timers.length; };
global.clearTimeout = function(){};
global._updateTtsButtons = function(){};
%(code)s
function finish(){ var u = last; last = null; if(u && u.onend) u.onend(); _timers.splice(0).forEach(function(f){ f(); }); }
initVoice();
var out = {};
%(scenario)s
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "cần Node.js")
class TestDocSongNgu(unittest.TestCase):
    def _run(self, scenario, voices=(VI, EN)):
        code = (_block("/* ── GIỌNG ĐỌC CẢNH BÁO TƯ THẾ", "function speakAlert(")
                + _block("/* ── ĐỌC GIỌNG NÓI SONG NGỮ", "function toggleVoiceMode("))
        src = HARNESS % {"voices": json.dumps(list(voices)), "code": code, "scenario": scenario}
        r = subprocess.run([NODE, "-e", src], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_tu_tieng_anh_ngan_khong_tach_cau(self):
        out = self._run("speakMixed('Bạn mở file JSON trong GitHub nhé.'); out.s = spoken;")
        self.assertEqual(len(out["s"]), 1, "một lượt đọc, không đổi giọng giữa câu")
        self.assertEqual(out["s"][0]["voice"], VI["name"])
        self.assertIn("gít háp", out["s"][0]["text"])
        self.assertIn("dây sơn", out["s"][0]["text"])

    def test_viet_tat_doc_tung_chu_cai(self):
        out = self._run("speakMixed('Gọi API qua Python.'); out.s = spoken;")
        self.assertEqual(len(out["s"]), 1)
        self.assertIn("ây pi ai", out["s"][0]["text"])

    def test_cum_tieng_anh_dai_doi_giong_va_xep_san(self):
        out = self._run("""speakMixed('Câu này nghĩa là: I am a student and I love learning. Hay quá!');
                           out.s = spoken.slice();""")
        langs = [s["lang"] for s in out["s"]]
        self.assertEqual(langs, ["vi-VN", "en-US", "vi-VN"], "cả 3 đoạn xếp vào trình duyệt ngay, không chờ onend")
        self.assertEqual(out["s"][1]["voice"], EN["name"])
        self.assertIn("I am a student", out["s"][1]["text"])
        self.assertEqual({s["rate"] for s in out["s"]}, {1.0}, "hai giọng cùng tốc độ")

    def test_cau_toan_tieng_anh(self):
        out = self._run("speakMixed('Hello, how are you today?'); out.s = spoken;")
        self.assertEqual([(s["lang"], s["text"]) for s in out["s"]], [("en-US", "Hello, how are you today?")])

    def test_giong_multilingual_doc_mot_luot(self):
        out = self._run("speakMixed('Câu này nghĩa là: I am a student and I love learning.'); out.s = spoken;",
                        voices=(VI, EN, MULTI))
        self.assertEqual(len(out["s"]), 1)
        self.assertEqual(out["s"][0]["voice"], MULTI["name"])
        self.assertIn("I am a student", out["s"][0]["text"])

    def test_tieng_viet_thuan_khong_dung_multilingual(self):
        out = self._run("speakMixed('Bạn ngồi thẳng lưng, an toàn hơn.'); out.s = spoken;", voices=(VI, EN, MULTI))
        self.assertEqual(out["s"][0]["voice"], VI["name"])

    def test_che_do_mot_giong_giu_nguyen(self):
        out = self._run("""_bilingualVoiceMode = false;
                           speakMixed('Mở GitHub rồi đọc: I am a student and I love learning.'); out.s = spoken;""")
        self.assertEqual(len(out["s"]), 1)
        self.assertEqual(out["s"][0]["voice"], VI["name"])
        self.assertEqual(out["s"][0]["text"], "Mở GitHub rồi đọc: I am a student and I love learning.")

    def test_khong_co_giong_anh_thi_doc_giong_viet(self):
        out = self._run("speakMixed('Đọc: I am a student and I love learning.'); out.s = spoken;", voices=(VI,))
        self.assertEqual(len(out["s"]), 1)
        self.assertEqual(out["s"][0]["lang"], "vi-VN")

    def test_chat_khong_cat_loi_nhac_tu_the(self):
        out = self._run("""speakVI('Bạn đang gù lưng.'); speakMixed('Chào bạn.');
                           out.before = spoken.map(function(s){ return s.text; }); out.cancels = cancels;
                           finish(); out.after = spoken.map(function(s){ return s.text; });""")
        self.assertEqual(out["before"], ["Bạn đang gù lưng."])
        self.assertEqual(out["cancels"], 0)
        self.assertEqual(out["after"], ["Bạn đang gù lưng.", "Chào bạn."])

    def test_loi_nhac_chen_truoc_cau_tra_loi_dang_cho(self):
        out = self._run("""speakVI('Nhắc 1.'); speakMixed('Trả lời.'); speakVI('Nhắc 2.');
                           finish(); finish(); finish(); out.order = spoken.map(function(s){ return s.text; });""")
        self.assertEqual(out["order"], ["Nhắc 1.", "Nhắc 2.", "Trả lời."])

    def test_cau_tra_loi_moi_thay_cau_cu(self):
        out = self._run("""speakMixed('Câu cũ.'); speakMixed('Câu mới.'); out.cancels = cancels;
                           finish(); finish(); out.order = spoken.map(function(s){ return s.text; });""")
        self.assertEqual(out["cancels"], 1)
        self.assertEqual(out["order"], ["Câu cũ.", "Câu mới."])

    def test_tat_giong_chat_khong_tat_loi_nhac(self):
        out = self._run("""speakMixed('Đang đọc trả lời.'); speakVI('Nhắc tư thế.'); toggleTtsMute();
                           finish(); out.order = spoken.map(function(s){ return s.text; });""")
        self.assertEqual(out["order"], ["Đang đọc trả lời.", "Nhắc tư thế."])


class TestTinh(unittest.TestCase):
    def test_bo_nhanh_pgwake_va_mang_cu(self):
        block = _block("/* ── ĐỌC GIỌNG NÓI SONG NGỮ", "function toggleVoiceMode(")
        self.assertNotIn("PGWake", block)
        self.assertNotIn("_activeTtsUtterances", HTML)
        self.assertIn("_ttsStop();", HTML)                      # bấm mic chat: dừng mọi giọng đọc


if __name__ == "__main__":
    unittest.main()
