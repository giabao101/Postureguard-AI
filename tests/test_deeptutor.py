"""Trợ lý gia sư DeepTutor: giao thức WebSocket 2.0, giữ phiên, chuyển sang Groq khi lỗi.
Chạy OFFLINE: một server DeepTutor GIẢ (websockets.sync.server) trên 127.0.0.1, Groq bị thay bằng hàm giả."""

import json
import os
import sys
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import deeptutor_client as dt  # noqa: E402
import groq_chatbot as gc  # noqa: E402

from websockets.exceptions import ConnectionClosed  # noqa: E402
from websockets.sync.server import serve  # noqa: E402


class FakeDeepTutor:
    """Backend DeepTutor giả: nhận start_turn, trả session → content… → result → done (như unified_ws.py)."""

    def __init__(self, mode="ok", delay=0.0):
        self.mode, self.delay = mode, delay
        self.received = []
        self.sessions = {}
        self.server = serve(self._handler, "127.0.0.1", 0)
        self.port = self.server.socket.getsockname()[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def close(self):
        self.server.shutdown()

    def _send(self, ws, **ev):
        ev.setdefault("protocol_version", "2.0")
        ws.send(json.dumps(ev, ensure_ascii=False))

    def _handler(self, ws):
        try:
            self._serve(ws)
        except ConnectionClosed:          # client bỏ đi giữa chừng (test quá thời gian) → bình thường
            pass

    def _serve(self, ws):
        self.path = ws.request.path
        self.headers = ws.request.headers          # Headers: tra cứu không phân biệt hoa thường
        for raw in ws:
            msg = json.loads(raw)
            self.received.append(msg)
            if msg.get("protocol_version") != "2.0":
                self._send(ws, type="protocol_error", error_code="unsupported_protocol_version", message="x")
                continue
            if msg["type"] == "ping":
                self._send(ws, type="pong")
                continue
            sid = msg.get("session_id")
            if sid and sid not in self.sessions:
                self._send(ws, type="error", content="Session not found", session_id=sid, turn_id="t0")
                continue
            sid = sid or f"s{len(self.sessions) + 1}"
            self.sessions.setdefault(sid, []).append(msg["content"])
            n = len(self.sessions[sid])
            if self.delay:
                time.sleep(self.delay)
            if self.mode == "no_llm":
                self._send(ws, type="protocol_error", error_code="no_llm_access", message="no model")
                continue
            self._send(ws, type="session", session_id=sid, turn_id="t1", seq=1, timestamp=time.time())
            self._send(ws, type="thinking", content="(đang nghĩ…)", session_id=sid, seq=2, timestamp=time.time())
            self._send(ws, type="content", content="Đạo hàm của x² ", session_id=sid, seq=3, timestamp=time.time())
            self._send(ws, type="content", content=f"là 2x. (lượt {n})", session_id=sid, seq=4, timestamp=time.time())
            if self.mode == "result":
                self._send(ws, type="result", content=f"Đáp án đầy đủ: 2x (lượt {n}).", session_id=sid, seq=5,
                           timestamp=time.time())
            self._send(ws, type="done", session_id=sid, seq=6, timestamp=time.time())


def env(**kw):
    base = {"DEEPTUTOR_URL": "", "DEEPTUTOR_TOKEN": "", "DEEPTUTOR_KEY": "", "DEEPTUTOR_WEB_URL": "",
            "DEEPTUTOR_VOICE": "0", "DEEPTUTOR_TIMEOUT": "10", "DEEPTUTOR_VOICE_TIMEOUT": "5"}
    base.update(kw)
    return mock.patch.dict(os.environ, base)


class TestGiaoThuc(unittest.TestCase):
    def setUp(self):
        self.srv = FakeDeepTutor()
        dt._sessions = dt._SessionMap()

    def tearDown(self):
        self.srv.close()

    def test_url_ws(self):
        self.assertEqual(dt.ws_url("http://pc:8001"), "ws://pc:8001/ws")
        self.assertEqual(dt.ws_url("https://abc.trycloudflare.com/"), "wss://abc.trycloudflare.com/ws")
        self.assertEqual(dt.ws_url("pc:8001", "tk"), "ws://pc:8001/ws?token=tk")
        self.assertEqual(dt.ws_url("http://pc:8001/ws"), "ws://pc:8001/ws")

    def test_hoi_dap_noi_cac_doan_content_dung_giao_thuc(self):
        with env(DEEPTUTOR_URL=self.srv.url):
            text = dt.ask("Đạo hàm của x bình phương?", "web-1")
        self.assertEqual(text, "Đạo hàm của x² là 2x. (lượt 1)")
        sent = self.srv.received[0]
        self.assertEqual(sent["type"], "start_turn")
        self.assertEqual(sent["protocol_version"], "2.0")
        self.assertEqual(sent["capability"], "chat")
        self.assertEqual(sent["language"], "vi")
        self.assertNotIn("session_id", sent)
        self.assertEqual(self.srv.path, "/ws")

    def test_giu_phien_cho_cau_hoi_tiep(self):
        with env(DEEPTUTOR_URL=self.srv.url):
            dt.ask("Câu 1", "web-1")
            text = dt.ask("Còn x³ thì sao?", "web-1")
            other = dt.ask("Câu khác", "web-2")
        self.assertEqual(self.srv.received[1]["session_id"], "s1")
        self.assertIn("lượt 2", text)
        self.assertIn("lượt 1", other)                        # phiên web khác → phiên DeepTutor khác

    def test_uu_tien_su_kien_result(self):
        self.srv.mode = "result"
        with env(DEEPTUTOR_URL=self.srv.url):
            self.assertEqual(dt.ask("x²?", "a"), "Đáp án đầy đủ: 2x (lượt 1).")

    def test_phien_cu_bi_xoa_thi_tao_phien_moi(self):
        with env(DEEPTUTOR_URL=self.srv.url):
            dt._sessions.set("web-1", "khong-ton-tai")
            text = dt.ask("Câu hỏi", "web-1")
        self.assertIn("lượt 1", text)
        self.assertEqual(dt._sessions.get("web-1"), "s1")

    def test_loi_model_va_qua_lau_nem_loi(self):
        self.srv.mode = "no_llm"
        with env(DEEPTUTOR_URL=self.srv.url), self.assertRaises(dt.DeepTutorError):
            dt.ask("x?", "a")
        self.srv.mode, self.srv.delay = "ok", 4.0
        with env(DEEPTUTOR_URL=self.srv.url, DEEPTUTOR_VOICE_TIMEOUT="3"), self.assertRaises(dt.DeepTutorError):
            dt.ask("x?", "b", voice=True)

    def test_khong_ket_noi_duoc(self):
        with env(DEEPTUTOR_URL="http://127.0.0.1:1"), self.assertRaises(dt.DeepTutorError):
            dt.ask("x?", "a")

    def test_token_va_ping(self):
        with env(DEEPTUTOR_URL=self.srv.url, DEEPTUTOR_TOKEN="bi-mat"):
            st = dt.status()
            dt.ask("x?", "a")
        self.assertEqual(st, {"enabled": True, "reachable": True})
        self.assertEqual(self.srv.path, "/ws?token=bi-mat")
        self.assertNotIn("X-PostureGuard-Key", self.srv.headers)

    def test_khoa_caddy_gui_trong_header(self):
        """Bộ cài Oracle: Caddy chỉ mở /pg/ws khi header X-PostureGuard-Key đúng khoá."""
        with env(DEEPTUTOR_URL=self.srv.url + "/pg", DEEPTUTOR_KEY="khoa-bi-mat"):
            self.assertEqual(dt.status(), {"enabled": True, "reachable": True})
            dt.ask("x?", "a")
        self.assertEqual(self.srv.path, "/pg/ws")
        self.assertEqual(self.srv.headers.get("X-PostureGuard-Key"), "khoa-bi-mat")
        with env():
            self.assertEqual(dt.status(), {"enabled": False, "reachable": False})


class TestTichHopChat(unittest.TestCase):
    """get_chat_response: có DeepTutor → hỏi DeepTutor; lỗi → Groq; ảnh → luôn Groq."""

    def setUp(self):
        self.srv = FakeDeepTutor()
        dt._sessions = dt._SessionMap()
        gc._history = gc.ChatHistory()
        self.groq_calls = []
        self.p = mock.patch.object(gc, "_chat_once", side_effect=self._fake_groq)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.srv.close()

    def _fake_groq(self, model, messages, t, n):
        self.groq_calls.append(model)
        return "Groq trả lời."

    def test_chat_di_qua_deeptutor(self):
        with env(DEEPTUTOR_URL=self.srv.url):
            reply, speech = gc.get_chat_response("Giải thích đạo hàm của x bình phương", {"posture_score": 90},
                                                 session_id="web-1")
            self.assertEqual(gc.assistant_provider(), "deeptutor")
        self.assertIn("2x", reply)
        self.assertEqual(self.groq_calls, [])
        self.assertNotIn("PostureGuard", self.srv.received[0]["content"])   # câu không liên quan tư thế

    def test_cau_hoi_tu_the_di_groq(self):
        """Kết hợp: hỏi về tư thế / hệ thống → Groq (có số liệu realtime, nhanh), không sang gia sư."""
        with env(DEEPTUTOR_URL=self.srv.url):
            for q in ("Tư thế của tôi thế nào?", "Sao tôi hay đau lưng khi ngồi lâu?", "Tắt cảnh báo giúp tôi"):
                gc.get_chat_response(q, {"posture_score": 72})
        self.assertEqual(self.srv.received, [])
        self.assertEqual(len(self.groq_calls), 3)

    def test_cau_hoc_tap_co_chu_giong_tu_the_van_sang_gia_su(self):
        with env(DEEPTUTOR_URL=self.srv.url):
            gc.get_chat_response("Tìm toạ độ điểm A, góc nghiêng của đường thẳng d", {})
        self.assertEqual(len(self.srv.received), 1)

    def test_dang_ngoi_sai_hoi_hoc_tap_kem_so_lieu(self):
        with env(DEEPTUTOR_URL=self.srv.url):
            gc.get_chat_response("Giải phương trình x^2 - 4 = 0", {"posture_score": 72, "status": "BAD_POSTURE",
                                                                   "reason": "Thân người nghiêng sang trái"})
        sent = self.srv.received[0]["content"]
        self.assertIn("72/100", sent)
        self.assertIn("nghiêng sang trái", sent)

    def test_giong_noi_mac_dinh_dung_groq(self):
        with env(DEEPTUTOR_URL=self.srv.url):
            gc.get_chat_response("Giải thích đạo hàm", {}, voice=True)
            self.assertFalse(dt.voice_enabled())
        self.assertEqual(self.srv.received, [])
        self.assertTrue(self.groq_calls)

    def test_nut_gia_su_va_api(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        import api_common
        app = FastAPI()
        app.include_router(api_common.create_common_router(lambda r: {}, lambda r, a, d: None))
        with env(DEEPTUTOR_URL=self.srv.url + "/pg", DEEPTUTOR_KEY="k", DEEPTUTOR_WEB_URL="https://1-2-3-4.sslip.io/"):
            d = TestClient(app).get("/api/assistant").json()
        self.assertEqual((d["provider"], d["voice_provider"], d["web_url"]),
                         ("deeptutor", "groq", "https://1-2-3-4.sslip.io"))

    def test_deeptutor_tat_thi_dung_groq(self):
        with env(DEEPTUTOR_URL="http://127.0.0.1:1"):
            reply, _ = gc.get_chat_response("Đạo hàm là gì?", {}, session_id="web-1")
        self.assertEqual(reply, "Groq trả lời.")
        self.assertTrue(self.groq_calls)

    def test_khong_cau_hinh_thi_nhu_cu(self):
        with env():
            reply, _ = gc.get_chat_response("Đạo hàm là gì?", {})
            self.assertEqual(gc.assistant_provider(), "groq")
        self.assertEqual(reply, "Groq trả lời.")
        self.assertEqual(self.srv.received, [])

    def test_anh_van_dung_groq(self):
        with env(DEEPTUTOR_URL=self.srv.url):
            gc.get_chat_response("Ảnh này là gì?", {}, image_data_url="data:image/png;base64,AAAA")
        self.assertEqual(self.srv.received, [])
        self.assertTrue(self.groq_calls)

    def test_giong_noi_rut_gon(self):
        long = ". ".join(f"Câu số {i} giải thích thêm về đạo hàm và ứng dụng của nó" for i in range(12)) + "."
        with mock.patch.object(dt, "ask", return_value=long), env(DEEPTUTOR_URL=self.srv.url, DEEPTUTOR_VOICE="1"):
            reply, speech = gc.get_chat_response("Giảng kỹ về đạo hàm", {}, voice=True)
        self.assertGreater(len(reply), len(speech))
        self.assertLessEqual(len(speech), gc.VOICE_MAX_CHARS + 1)

    def test_reset_xoa_ca_phien_deeptutor(self):
        with env(DEEPTUTOR_URL=self.srv.url):
            gc.get_chat_response("Câu 1", {}, session_id="web-9")
            self.assertEqual(dt._sessions.get("web-9"), "s1")
            gc.reset_history("web-9")
        self.assertIsNone(dt._sessions.get("web-9"))


if __name__ == "__main__":
    unittest.main()
