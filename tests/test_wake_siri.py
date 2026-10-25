"""Kiểm thử hội thoại kiểu Siri: wake word, ý định dừng, đường văn bản /api/voice/ask,
X-Skip-Wake, đồng bộ danh sách wake word giữa wake_engine.py và static/js/wake.js.
Chạy OFFLINE: mọi lệnh gọi Groq đều bị thay bằng hàm giả."""

import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import groq_chatbot  # noqa: E402
import posture_memory  # noqa: E402
import wake_engine as we  # noqa: E402

WAKE_JS = os.path.join(ROOT, "static", "js", "wake.js")

POSITIVE = [
    "Xin chào",
    "Trợ lý ơi bật camera",
    "Trợ lí ơi tư thế của mình thế nào",
    "Posture gard ơi mình bị đau lưng",
    "Hê lô",
    "Hey AI",
    "hey AI, hẹn giờ 30 phút",
    "Hello AI",
    "Hi AI",
    "AI ơi",
    "Chào bạn",
    "Chào trợ lý",
    "Ok AI tắt hẹn giờ",
    "Bot ơi",
    "Alo AI ơi",
    "PostureGuard",
]

NEGATIVE = [
    "Chị ơi",
    "Mình thích hình này",
    "Hại lắm",
    "Hai giờ nữa",
    "Chào mừng các bạn",
    "Chị ơi mở cửa giúp em",
    "Hình như trời sắp mưa",
    "Thích thì làm thôi",
    "Hài quá đi",
]


def _no_llm(*a, **k):
    raise AssertionError("Không được gọi Groq trong test này")


def _js_list(src: str, name: str) -> list[str]:
    m = re.search(r"var\s+" + name + r"\s*=\s*\[(.*?)\];", src, re.S)
    if not m:
        raise AssertionError(f"Không tìm thấy {name} trong wake.js")
    return re.findall(r"'([^']*)'", m.group(1))


class TestWakeWords(unittest.TestCase):
    def test_nhan_dung(self):
        for s in POSITIVE:
            with self.subTest(s=s):
                self.assertTrue(we.detect_wake_word(s).found, s)

    def test_khong_nhan_nham(self):
        for s in NEGATIVE:
            with self.subTest(s=s):
                self.assertFalse(we.detect_wake_word(s).found, s)


class TestIntents(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(groq_chatbot, "get_chat_response", side_effect=_no_llm)
        p.start()
        self.addCleanup(p.stop)

    def test_stop(self):
        for s in ("dừng lại", "im đi", "dừng đọc", "stop", "shut up", "tắt giọng"):
            with self.subTest(s=s):
                self.assertEqual(we.classify_intent(s, True)[0], "stop")
                r = we.process_text_turn(s, {}, skip_wake=True)
                self.assertEqual(r["action"], "stop_speaking")
                self.assertEqual(r["followup_window_sec"], 0)
                self.assertEqual(r["reply"], "")

    def test_stop_kem_wake_word(self):
        r = we.process_text_turn("Trợ lý ơi im đi", {})
        self.assertEqual((r["intent"], r["action"]), ("stop", "stop_speaking"))

    def test_cau_dai_khong_phai_dung(self):
        self.assertFalse(we.is_stop_command("tại sao mình phải dừng lại khi ngồi học lâu vậy bạn"))

    def test_lenh_van_uu_tien(self):
        self.assertEqual(we.classify_intent("tắt hẹn giờ", True)[0], "command")

    def test_process_text_turn_bat_camera_offline(self):
        r = we.process_text_turn("bật camera", {}, skip_wake=True)
        self.assertTrue(r["success"])
        self.assertEqual((r["intent"], r["action"]), ("command", "camera_on"))
        self.assertEqual(r["timings"]["stt_ms"], 0)
        self.assertEqual(r["timings"]["channel"], "text")
        for k in ("text", "reply", "reply_speech", "followup_window_sec", "is_wake_word", "timings"):
            self.assertIn(k, r)

    def test_text_turn_can_wake_word(self):
        self.assertEqual(we.process_text_turn("bật camera", {})["intent"], "none")
        r = we.process_text_turn("Trợ lý ơi bật camera", {})
        self.assertEqual(r["action"], "camera_on")

    def test_wake_only(self):
        r = we.process_text_turn("Trợ lý ơi", {})
        self.assertEqual((r["intent"], r["action"]), ("wake_only", "greeting"))
        self.assertTrue(r["reply"])

    def test_followup_khong_can_wake(self):
        with mock.patch.object(groq_chatbot, "get_chat_response", return_value=("Ngồi thẳng nhé", "Ngồi thẳng nhé")), \
                mock.patch.object(posture_memory, "get_sessions_for_prompt", return_value=""):
            r = we.process_text_turn("thế còn tư thế đứng thì sao", {}, followup=True)
        self.assertEqual((r["intent"], r["action"]), ("question", "chat_reply"))
        self.assertEqual(r["followup_window_sec"], we.FOLLOWUP_WINDOW_SEC)

    def test_tam_biet_dong_cua_so(self):
        r = we.process_text_turn("tạm biệt", {}, followup=True)
        self.assertEqual(r["followup_window_sec"], 0)

    def test_van_ban_trong(self):
        self.assertFalse(we.process_text_turn("   ", {})["success"])


class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        import api_common

        cls.actions = []
        app = FastAPI()
        app.include_router(api_common.create_common_router(
            lambda req: {}, lambda req, a, d: cls.actions.append(a)))
        cls.client = TestClient(app)

    def setUp(self):
        self.actions.clear()
        p = mock.patch.object(groq_chatbot, "get_chat_response", side_effect=_no_llm)
        p.start()
        self.addCleanup(p.stop)

    def test_ask_lenh(self):
        r = self.client.post("/api/voice/ask", json={"text": "bật camera"}).json()
        self.assertEqual(r["action"], "camera_on")
        self.assertEqual(self.actions, ["camera_on"])

    def test_ask_dung_khong_goi_apply(self):
        r = self.client.post("/api/voice/ask", json={"text": "dừng lại"}).json()
        self.assertEqual(r["action"], "stop_speaking")
        self.assertEqual(self.actions, [])

    def test_ask_cau_hoi(self):
        with mock.patch.object(groq_chatbot, "get_chat_response", return_value=("A", "A")), \
                mock.patch.object(posture_memory, "get_sessions_for_prompt", return_value=""):
            r = self.client.post("/api/voice/ask", json={"text": "ngồi bao lâu thì nên đứng dậy"}).json()
        self.assertEqual((r["intent"], r["reply"]), ("question", "A"))

    def test_ask_trong(self):
        self.assertFalse(self.client.post("/api/voice/ask", json={"text": ""}).json()["success"])

    def test_turn_skip_wake(self):
        with mock.patch.object(groq_chatbot, "transcribe_audio_ex", return_value=("bật camera", "vi")):
            r1 = self.client.post("/api/voice/turn", content=b"x" * 500,
                                  headers={"Content-Type": "audio/webm"}).json()
            r2 = self.client.post("/api/voice/turn", content=b"x" * 500,
                                  headers={"Content-Type": "audio/webm", "X-Skip-Wake": "1"}).json()
        self.assertEqual(r1["intent"], "none")
        self.assertEqual(r2["action"], "camera_on")


class TestWakeJs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(WAKE_JS, encoding="utf-8") as f:
            cls.src = f.read()

    def test_dong_bo_danh_sach(self):
        self.assertEqual(_js_list(self.src, "WAKE_PHRASES"), list(we.WAKE_PHRASES))
        self.assertEqual(set(_js_list(self.src, "SHORT_WAKE")), set(we.SHORT_WAKE))
        self.assertEqual(set(_js_list(self.src, "CONTEXT_WORDS")), set(we.CONTEXT_WORDS))
        self.assertEqual(_js_list(self.src, "STOP_PHRASES"), list(we.STOP_PHRASES))

    def test_thanh_phan_bat_buoc(self):
        for needle in ("webkitSpeechRecognition", "continuous = true", "interimResults = true",
                       "maxAlternatives = 1", "'vi-VN'", "AbortController", "createOscillator",
                       "navigator.vibrate", "/api/voice/ask", "/api/voice/turn", "X-Skip-Wake",
                       "X-Followup", "fallbackToVad", "not-allowed", "service-not-allowed", "'network'",
                       "speechSynthesis.cancel", "aria-live", "p95_ms", "onWake"):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.src)

    @unittest.skipUnless(shutil.which("node"), "Không có node")
    def test_js_giong_python(self):
        """Chạy detectWake của wake.js bằng node, so với detect_wake_word của Python."""
        cases = POSITIVE + NEGATIVE + ["xin chào, bật camera giúp mình", "Hello AI what is good posture",
                                       "Xin chầu bạn", "Mình đang chill", "hi"]
        script = ("global.window = {}; require(process.argv[1]);"
                  "const cases = JSON.parse(process.argv[2]);"
                  "console.log(JSON.stringify(cases.map(c => { const m = window.PGWake._detectWake(c);"
                  " return [m.found, m.found ? m.remainder : '']; })));")
        out = subprocess.run(["node", "-e", script, WAKE_JS, json.dumps(cases)],
                             capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout)
        for c, (found, rem) in zip(cases, got):
            py = we.detect_wake_word(c)
            with self.subTest(c=c):
                self.assertEqual(found, py.found)
                if py.found:
                    self.assertEqual(rem, py.remainder)


if __name__ == "__main__":
    unittest.main()
