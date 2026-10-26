"""Kiểm thử trợ lý giọng nói TỰ BẬT (không cần bấm nút mic): quyền đã cấp → bật ngay; chưa cấp → chờ
một thao tác bất kỳ (một lần); tôn trọng trạng thái đã tắt; mic khung chat tạm dừng / tiếp tục trợ lý;
nhận dạng tự bật lại có backoff; tab ẩn; hàng đợi giọng đọc dùng chung với cảnh báo tư thế.
Phần hành vi chạy static/js/wake.js THẬT bằng node (tests/wake_autostart_harness.js); không có node thì
chỉ chạy phần kiểm tra tĩnh. Chạy OFFLINE."""

import json
import os
import re
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import wake_engine as we  # noqa: E402
from dashboard_html import DASHBOARD_HTML as HTML  # noqa: E402

WAKE_JS = os.path.join(ROOT, "static", "js", "wake.js")
HARNESS = os.path.join(ROOT, "tests", "wake_autostart_harness.js")

with open(WAKE_JS, encoding="utf-8") as _f:
    SRC = _f.read()


def _fn(name: str) -> str:
    """Thân một hàm trong wake.js (đến dòng '  }' đầu tiên ở cùng mức thụt lề)."""
    start = SRC.index(f"function {name}(")
    return SRC[start:SRC.index("\n  }\n", start)]


class TestTinh(unittest.TestCase):
    def test_1_quyen_da_cap_thi_enable_khong_can_bam(self):
        body = _fn("autoStart")
        self.assertIn("navigator.permissions.query({ name: 'microphone' })", body)
        self.assertRegex(body, r"st === 'granted'\) \{ enable\(\); return; \}")
        self.assertIn("autoStart();", _fn("init"))                    # gọi ngay khi init, không chờ click

    def test_2_cho_thao_tac_dau_tien_mot_lan(self):
        events = _fn("armEvents")
        for ev in ("'pointerdown'", "'touchstart'", "'keydown'", "'scroll'"):
            with self.subTest(ev=ev):
                self.assertIn(ev, events)
        self.assertIn("passive: true", _fn("arm"))
        self.assertIn("disarm();", _fn("onFirstInteraction"))          # gỡ listener → chỉ chạy một lần
        self.assertIn("removeEventListener", _fn("disarm"))

    def test_3_khong_co_nut_tat_luon_tu_bat(self):
        """Trợ lý luôn sẵn sàng khi vào trang: không có nút / mục menu tắt, không nhớ trạng thái "đã tắt"."""
        self.assertNotIn("pg_wake_on", SRC)
        self.assertNotIn("userOff", SRC)
        self.assertIn("pill.addEventListener('click', activate)", SRC)   # chạm pill chỉ để BẬT
        self.assertIn("S.enabled ? Promise.resolve(true) : enable()", _fn("activate"))   # đang chạy → không tắt
        self.assertNotIn('id="wakeToggle"', HTML)
        self.assertNotIn("PGWake.toggle", HTML)
        self.assertNotIn("PGWake.disable", HTML)

    def test_4_mic_chat_pause_resume(self):
        self.assertIn("PGWake.pause('manual-mic')", HTML)
        self.assertIn("PGWake.resume('manual-mic')", HTML)
        self.assertIn("replied.then(function(){ if(_wakeModeEnabled) _startDesktopWakeListening(); })", HTML)
        pause = _fn("pause")
        self.assertIn("stopRecorder();", pause)                         # không 2 luồng cùng ghi âm
        self.assertIn("abortPending();", pause)                         # huỷ lượt wake đang chờ

    def test_5_backoff_va_no_speech(self):
        self.assertIn("srBackoffMs: [300, 1000, 3000]", SRC)
        self.assertIn("srMaxFails: 5", SRC)
        err = _fn("onSRError")
        self.assertIn("err === 'no-speech' || err === 'aborted'", err)
        self.assertIn("err === 'not-allowed' || err === 'service-not-allowed'", err)
        self.assertIn("CFG.srBackoffMs[Math.min(S.srFails - 1", SRC)

    def test_ui_trang_thai_va_dai_nhac(self):
        for text in ("Đang nghe — nói Xin chào", "Đang hội thoại", "Đang nghĩ…",
                     "Cần quyền micro (chạm để bật)", "Tạm dừng", "Lỗi micro"):
            with self.subTest(text=text):
                self.assertIn(text, SRC)
        self.assertIn('id="wakeBanner"', HTML)
        self.assertIn("Chạm vào bất kỳ đâu để bật trợ lý giọng nói", SRC)
        self.assertIn("onBanner: _onWakeBanner", HTML)
        # không dùng alert()/confirm() chặn trong luồng trợ lý (hộp thoại hẹn giờ cũ không thuộc phần này)
        banner_fn = HTML[HTML.index("function _onWakeBanner("):HTML.index("function enableWakeAssistant(")]
        for src in (SRC, banner_fn):
            self.assertNotRegex(src, r"(?<![\w.])(alert|confirm)\(")

    def test_debug_co_du_thong_tin(self):
        info = _fn("debugInfo")
        for key in ("quyền_micro", "engine", "wake_gần_nhất", "lỗi_gần_nhất", "số_lượt", "p50_ms", "p95_ms"):
            with self.subTest(key=key):
                self.assertIn(key, info)

    def test_danh_sach_wake_khop_server(self):
        m = re.search(r"var WAKE_PHRASES = \[(.*?)\];", SRC, re.S)
        self.assertEqual(re.findall(r"'([^']*)'", m.group(1)), list(we.WAKE_PHRASES))

    def test_near_wake_xin_loi_thay_vi_im_lang(self):
        for s in ("sin chào", "hây AI"):
            with self.subTest(s=s):
                self.assertTrue(we.is_near_wake(s))
                r = we.process_text_turn(s, {})
                self.assertEqual(r["intent"], "none")
                self.assertTrue(r["near_wake"])
        for s in ("chị ơi", "hại lắm", "hai giờ nữa", "anh ơi", "xin lỗi", "ok ạ", "mình thích hình này"):
            with self.subTest(s=s):
                self.assertFalse(we.is_near_wake(s))
        self.assertIn("res.near_wake", SRC)


@unittest.skipUnless(shutil.which("node"), "Không có node")
class TestHanhVi(unittest.TestCase):
    def _run(self, scenario):
        out = subprocess.run(["node", HARNESS, WAKE_JS, scenario], capture_output=True, text=True,
                             encoding="utf-8", timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        res = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertNotIn("error", res, res.get("error"))
        self.assertTrue(res["checks"])
        for name, ok in res["checks"]:
            with self.subTest(scenario=scenario, buoc=name):
                self.assertTrue(ok, name)

    def test_quyen_da_cap_tu_bat_ngay(self):
        self._run("granted")

    def test_chua_cap_quyen_cho_mot_cham(self):
        self._run("prompt")

    def test_bi_chan_micro(self):
        self._run("denied")

    def test_khong_tat_duoc(self):
        self._run("alwaysOn")

    def test_mic_chat_doc_lap(self):
        self._run("manualMic")

    def test_backoff_nhan_dang(self):
        self._run("backoff")

    def test_no_speech_aborted_not_allowed(self):
        self._run("noSpeech")

    def test_tab_an_roi_quay_lai(self):
        self._run("hidden")

    def test_hang_doi_giong_doc_chung(self):
        self._run("alertQueue")


if __name__ == "__main__":
    unittest.main()
