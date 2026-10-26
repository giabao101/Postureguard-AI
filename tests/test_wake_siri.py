"""Kiểm thử hội thoại kiểu Siri: wake word, phiên hội thoại nhiều lượt, ý định dừng / kết thúc,
đường văn bản /api/voice/ask, X-Skip-Wake / X-Conversation, đồng bộ danh sách từ giữa
wake_engine.py và static/js/wake.js.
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
        """"Im đi / dừng lại" chỉ dừng ĐỌC, phiên hội thoại vẫn mở."""
        for s in ("im đi", "dừng lại", "dừng đọc", "stop", "shut up", "tắt giọng", "dừng lại đi"):
            with self.subTest(s=s):
                self.assertEqual(we.classify_intent(s, True)[0], "stop")
                r = we.process_text_turn(s, {}, skip_wake=True)
                self.assertEqual(r["action"], "stop_speaking")
                self.assertEqual(r["reply"], "")
                self.assertTrue(r["conversation"])

    def test_exit(self):
        for s in ("tạm biệt", "thôi", "thôi nhé", "kết thúc", "cảm ơn hết",
                  "cảm ơn nhé, tạm biệt", "tạm biệt bạn nhé"):
            with self.subTest(s=s):
                r = we.process_text_turn(s, {}, followup=True)
                self.assertEqual((r["intent"], r["action"]), ("exit", "end_conversation"))
                self.assertEqual(r["followup_window_sec"], 0)
                self.assertFalse(r["conversation"])
                self.assertTrue(r["reply"])

    def test_exit_khong_nhan_nham_cau_hoi(self):
        for s in ("tại sao phải dừng lại khi ngồi lâu", "thôi được rồi giải thích lại đi",
                  "dừng lại có tốt không", "tạm biệt tiếng anh là gì"):
            with self.subTest(s=s):
                self.assertFalse(we.is_exit_command(s))

    def test_stop_kem_wake_word(self):
        r = we.process_text_turn("Trợ lý ơi im đi", {})
        self.assertEqual((r["intent"], r["action"]), ("stop", "stop_speaking"))

    def test_cau_dai_khong_phai_dung(self):
        self.assertFalse(we.is_stop_command("tại sao mình phải dừng lại khi ngồi học lâu vậy bạn"))

    def test_cau_hoi_ngan_khong_phai_dung(self):
        """Câu hỏi có từ "dừng lại" / "stop" vẫn là câu hỏi, không bị nuốt thành lệnh dừng."""
        for s in ("dừng lại có tốt không", "stop là gì", "dừng lại?"):
            with self.subTest(s=s):
                self.assertFalse(we.is_stop_command(s))
                self.assertEqual(we.classify_intent(s, True)[0], "question")

    def test_cau_ngan_khong_dau_hoi_van_la_cau_hoi(self):
        for s in ("đau lưng", "còn cổ", "ngồi lâu", "vậy hả"):
            with self.subTest(s=s):
                self.assertEqual(we.classify_intent(s, True)[0], "question")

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

    def _with_llm(self, fn, reply="Bạn đang ngồi khá thẳng, giữ vậy nhé.", side_effect=None):
        with mock.patch.object(groq_chatbot, "get_chat_response",
                               return_value=(reply, reply), side_effect=side_effect) as m, \
                mock.patch.object(posture_memory, "get_sessions_for_prompt", return_value=""):
            return fn(), m

    def test_hang_so_phien(self):
        self.assertEqual(we.CONVERSATION_IDLE_SEC, 28)
        self.assertEqual(we.FOLLOWUP_WINDOW_SEC, we.CONVERSATION_IDLE_SEC)   # tên cũ vẫn dùng được

    def test_trong_phien_hoi_tu_the_text(self):
        r, m = self._with_llm(lambda: we.process_text_turn("tư thế của tôi thế nào", {}, followup=True))
        self.assertEqual((r["intent"], r["action"]), ("question", "chat_reply"))
        self.assertTrue(r["reply"].strip())
        self.assertTrue(r["conversation"])
        self.assertEqual(r["conversation_idle_sec"], we.CONVERSATION_IDLE_SEC)
        self.assertTrue(m.call_args.kwargs.get("voice"))

    def test_trong_phien_hoi_tu_the_audio(self):
        with mock.patch.object(groq_chatbot, "transcribe_audio_ex", return_value=("tư thế của tôi thế nào", "vi")):
            r, _ = self._with_llm(lambda: we.process_turn(b"x" * 500, "turn.webm", {}, followup=True))
        self.assertEqual((r["intent"], r["action"]), ("question", "chat_reply"))
        self.assertTrue(r["reply"].strip())

    def test_cau_noi_trong_phien_la_cau_hoi(self):
        for s in ("còn cách khắc phục thì sao?", "giải thích kỹ hơn", "thế còn đau cổ", "mấy giờ rồi",
                  "2+2 bằng mấy"):
            with self.subTest(s=s):
                r, _ = self._with_llm(lambda: we.process_text_turn(s, {}, followup=True))
                self.assertEqual(r["intent"], "question")
                self.assertEqual(r["action"], "chat_reply")

    def test_ngoai_phien_khong_wake_thi_im_lang(self):
        r = we.process_text_turn("tư thế của tôi thế nào", {})
        self.assertEqual(r["intent"], "none")
        self.assertFalse(r["conversation"])
        self.assertEqual(r["reply"], "")

    def test_trong_phien_khong_wake_van_tra_loi(self):
        r, m = self._with_llm(lambda: we.process_text_turn("hôm nay nên tập bài gì cho lưng", {}, followup=True))
        self.assertTrue(m.called)
        self.assertTrue(r["reply"])

    def test_hoi_ngay_trong_cau_wake(self):
        for s in ("Xin chào, tư thế của tôi thế nào?", "Hey PostureGuard, 2+2 bằng mấy?",
                  "Hey Posture Guard ơi 2+2 bằng mấy"):
            with self.subTest(s=s):
                r, m = self._with_llm(lambda: we.process_text_turn(s, {}))
                self.assertEqual(r["intent"], "question")
                self.assertTrue(r["is_wake_word"])
                self.assertNotIn("guard", m.call_args.args[0].lower())

    def test_llm_loi_hoac_rong_thi_xin_loi(self):
        r, _ = self._with_llm(lambda: we.process_text_turn("tại sao bầu trời màu xanh", {}, followup=True),
                              side_effect=RuntimeError("mất mạng"))
        self.assertEqual(r["intent"], "question")
        self.assertIn("chưa trả lời được", r["reply"])
        r, _ = self._with_llm(lambda: we.process_text_turn("tại sao bầu trời màu xanh", {}, followup=True),
                              reply="")
        self.assertIn("chưa trả lời được", r["reply"])

    def test_tam_biet_dong_cua_so(self):
        r = we.process_text_turn("tạm biệt", {}, followup=True)
        self.assertEqual(r["followup_window_sec"], 0)
        self.assertEqual(r["action"], "end_conversation")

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
        r = self.client.post("/api/voice/ask", json={"text": "im đi"}).json()
        self.assertEqual(r["action"], "stop_speaking")
        r = self.client.post("/api/voice/ask", json={"text": "tạm biệt", "conversation": True}).json()
        self.assertEqual(r["action"], "end_conversation")
        self.assertFalse(r["conversation"])
        self.assertEqual(self.actions, [])

    def test_ask_ngoai_phien_can_wake(self):
        r = self.client.post("/api/voice/ask", json={"text": "tư thế của tôi thế nào", "skip_wake": False}).json()
        self.assertEqual(r["intent"], "none")

    def test_turn_x_conversation(self):
        with mock.patch.object(groq_chatbot, "transcribe_audio_ex", return_value=("tư thế của tôi thế nào", "vi")), \
                mock.patch.object(groq_chatbot, "get_chat_response", return_value=("Ổn", "Ổn")), \
                mock.patch.object(posture_memory, "get_sessions_for_prompt", return_value=""):
            hdr = {"Content-Type": "audio/webm"}
            r0 = self.client.post("/api/voice/turn", content=b"x" * 500, headers=hdr).json()
            r1 = self.client.post("/api/voice/turn", content=b"x" * 500,
                                  headers={**hdr, "X-Conversation": "1"}).json()
            r2 = self.client.post("/api/voice/turn", content=b"x" * 500,
                                  headers={**hdr, "X-Followup": "1"}).json()   # tên cũ vẫn nhận
        self.assertEqual(r0["intent"], "none")
        for r in (r1, r2):
            self.assertEqual((r["intent"], r["reply"]), ("question", "Ổn"))
            self.assertTrue(r["conversation"])
            self.assertEqual(r["conversation_idle_sec"], we.CONVERSATION_IDLE_SEC)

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
        self.assertEqual(_js_list(self.src, "EXIT_PHRASES"), list(we.EXIT_PHRASES))
        self.assertEqual(set(_js_list(self.src, "TAIL_PARTICLES")), set(we._TAIL_PARTICLES))
        self.assertEqual(_js_list(self.src, "EXIT_QUESTION_MARKERS"), list(we._COMMAND_QUESTION_MARKERS))
        m = re.search(r"convIdleMs:\s*(\d+)", self.src)
        self.assertEqual(int(m.group(1)), we.CONVERSATION_IDLE_SEC * 1000)

    def test_thanh_phan_bat_buoc(self):
        for needle in ("webkitSpeechRecognition", "continuous = true", "interimResults = true",
                       "maxAlternatives = 1", "'vi-VN'", "AbortController", "createOscillator",
                       "navigator.vibrate", "/api/voice/ask", "/api/voice/turn", "X-Skip-Wake",
                       "X-Followup", "fallbackToVad", "not-allowed", "service-not-allowed", "srBackoffMs",
                       "speechSynthesis.cancel", "aria-live", "p95_ms", "onWake",
                       "X-Conversation", "openConversation", "closeConversation", "end_conversation",
                       "onConversation", "chưa trả lời được", "debug=1", "stop_speaking", "p50_ms",
                       "'listening'", "'followup'"):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.src)

    @unittest.skipUnless(shutil.which("node"), "Không có node")
    def test_luong_hoi_thoai_trong_trinh_duyet_gia(self):
        """wake.js chạy với mic / nhận dạng / giọng đọc / mạng giả, AudioContext bị chặn (suspended):
        gọi tên → chuông + mở phiên; 3 câu liên tiếp không lặp tên; "dừng lại"; "tạm biệt"; hết giờ phiên;
        TTS kẹt không làm trợ lý điếc."""
        harness = os.path.join(ROOT, "tests", "wake_flow_harness.js")
        out = subprocess.run(["node", harness, WAKE_JS], capture_output=True, text=True,
                             encoding="utf-8", timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        res = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertNotIn("error", res, res.get("error"))
        for name, ok in res["checks"]:
            with self.subTest(buoc=name):
                self.assertTrue(ok, name)
        self.assertGreaterEqual(len(res["checks"]), 15)

    @unittest.skipUnless(shutil.which("node"), "Không có node")
    def test_js_giong_python(self):
        """Chạy detectWake của wake.js bằng node, so với detect_wake_word của Python."""
        cases = POSITIVE + NEGATIVE + ["xin chào, bật camera giúp mình", "Hello AI what is good posture",
                                       "Xin chầu bạn", "Mình đang chill", "hi"]
        cases += ["tạm biệt", "thôi nhé", "dừng lại", "cảm ơn nhé, tạm biệt", "tại sao phải dừng lại",
                  "im đi", "dừng đọc đi", "thôi được rồi giải thích lại đi", "dừng lại có tốt không",
                  "stop là gì", "dừng lại?", "dừng lại đi"]
        script = ("global.window = {}; require(process.argv[1]);"
                  "const cases = JSON.parse(process.argv[2]), W = window.PGWake;"
                  "console.log(JSON.stringify(cases.map(c => { const m = W._detectWake(c);"
                  " return [m.found, m.found ? m.remainder : '', W._isStop(c), W._isExit(c)]; })));")
        out = subprocess.run(["node", "-e", script, WAKE_JS, json.dumps(cases)],
                             capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout)
        for c, (found, rem, stop, ext) in zip(cases, got):
            py = we.detect_wake_word(c)
            with self.subTest(c=c):
                self.assertEqual(found, py.found)
                if py.found:
                    self.assertEqual(rem, py.remainder)
                self.assertEqual(stop, we.is_stop_command(c))
                self.assertEqual(ext, we.is_exit_command(c))


if __name__ == "__main__":
    unittest.main()
