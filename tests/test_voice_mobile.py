"""Kiểm thử 3 lỗi thực tế: (1) điện thoại treo "Đang nghe" — engine VAD trên điện thoại, mime mp4/webm/ogg,
AudioContext bị treo, micro "chết" 5 s → báo + thử lại, SR "điếc" → VAD, chạm-giữ-để-nói; (2) hội thoại
giọng nói tách khỏi chatbot (session riêng, không chèn bubble); (3) thanh trên cùng gọn trên điện thoại.
Phần hành vi chạy static/js/wake.js THẬT bằng node (tests/wake_autostart_harness.js). Chạy OFFLINE."""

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
from dashboard_html import DASHBOARD_HTML as HTML  # noqa: E402

WAKE_JS = os.path.join(ROOT, "static", "js", "wake.js")
HARNESS = os.path.join(ROOT, "tests", "wake_autostart_harness.js")
with open(WAKE_JS, encoding="utf-8") as _f:
    SRC = _f.read()


def _fn(src: str, name: str, end: str = "\n  }\n") -> str:
    start = src.index(f"function {name}(")
    return src[start:src.index(end, start)]


class TestTachVoiceChat(unittest.TestCase):
    def test_session_rieng(self):
        self.assertIn("sessionId: 'voice-'", SRC)
        self.assertIn("var _chatSessionId = 'web-'", HTML)
        self.assertIn("session_id: S.sessionId", SRC)                    # /api/voice/ask
        self.assertIn("'X-Session-Id': S.sessionId", SRC)                # /api/voice/turn

    def test_voice_khong_chen_bubble_vao_chat(self):
        hooks = HTML[HTML.index("function initWakeWordSupport("):HTML.index("/* ── VOICE HUD")]
        for line in hooks.splitlines():
            if "addChatBubble(" in line or "_openChatPanelWithBounce(" in line:
                with self.subTest(line=line.strip()):
                    self.assertIn("if(_voiceInChat)", line)              # chỉ khi người dùng bật tuỳ chọn
        self.assertIn("_voiceHud(t, '…')", hooks)
        self.assertIn("_voiceHud(null, t)", hooks)
        self.assertIn("isMuted: function(){ return false; }", hooks)     # nút tắt giọng chat không làm câm voice
        state = _fn(HTML, "_onWakeState", "\n}\n")
        self.assertNotIn("addChatBubble", state)                         # lỗi micro → HUD, không vào chat

    def test_tuy_chon_hien_trong_chat_mac_dinh_tat(self):
        self.assertIn('id="voiceInChat"', HTML)
        self.assertIn("var _voiceInChat = false", HTML)
        self.assertIn("localStorage.getItem('pg_voice_in_chat') === '1'", HTML)
        self.assertIn('id="voiceHud"', HTML)
        self.assertIn("function showLastVoice(", HTML)                   # xem lại lời thoại gần nhất

    def test_lich_su_ai_khong_lan(self):
        """Voice và chat gọi AI với session khác nhau → lịch sử hội thoại (ChatHistory) tách riêng."""
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        import api_common

        app = FastAPI()
        app.include_router(api_common.create_common_router(lambda req: {}, lambda req, a, d: None))
        client = TestClient(app)
        with mock.patch.object(groq_chatbot, "get_chat_response", return_value=("Ổn", "Ổn")) as mv, \
                mock.patch.object(api_common, "get_chat_response", return_value=("Ổn", "Ổn")) as mc, \
                mock.patch.object(posture_memory, "get_sessions_for_prompt", return_value=""):
            client.post("/api/voice/ask", json={"text": "tư thế tôi thế nào", "session_id": "voice-abc"})
            client.post("/api/chat", json={"message": "tôi vừa nói gì?", "session_id": "web-xyz"})
        sids = [c.kwargs["session_id"] for c in mv.call_args_list + mc.call_args_list]
        self.assertEqual(len(sids), 2)
        self.assertTrue(sids[0].endswith("voice-abc") and sids[1].endswith("web-xyz"))
        self.assertNotEqual(sids[0], sids[1])
        h = groq_chatbot.ChatHistory()
        h.append(sids[0], "câu nói bằng giọng", "trả lời")
        self.assertEqual(h.get(sids[1]), [])                             # chat không thấy nội dung voice


class TestDienThoai(unittest.TestCase):
    def test_mime_fallback_mp4_webm_ogg(self):
        mime = _fn(SRC, "pickMime")
        for t in ("'audio/mp4'", "'audio/webm;codecs=opus'", "'audio/webm'", "'audio/ogg;codecs=opus'"):
            with self.subTest(t=t):
                self.assertIn(t, mime)
        self.assertIn("MediaRecorder.isTypeSupported", mime)
        self.assertIn("S.ios ? ['audio/mp4'", mime)                      # iOS: mp4 trước
        import api_common
        self.assertEqual(api_common.audio_ext("audio/mp4"), "mp4")
        self.assertEqual(api_common.audio_ext("audio/webm;codecs=opus"), "webm")
        self.assertEqual(api_common.audio_ext("audio/ogg;codecs=opus"), "ogg")

    def test_kiem_tra_blob_toi_thieu(self):
        send = _fn(SRC, "sendPrepared")
        self.assertIn("blob.size < 300", send)
        self.assertIn("Bản ghi quá ngắn", send)
        self.assertIn("thử lại đúng 1 lần", send)
        self.assertIn("'Content-Type': blob.type", send)

    def test_timeout_5s_bao_loi_va_thu_lai(self):
        self.assertIn("deadMicMs: 5000", SRC)
        self.assertIn("deafSpeechMs: 5000", SRC)
        self.assertIn("'Không nghe thấy micro — chạm để thử lại'", SRC)
        self.assertIn("function retry(", SRC)
        self.assertIn("btn.textContent = kind === 'dead' ? 'Thử lại'", HTML)
        self.assertIn("PGWake.retry()", HTML)

    def test_dien_thoai_dung_vad_va_resume_audiocontext(self):
        self.assertIn("S.preferSR = !!srClass() && !S.mobile;", SRC)
        self.assertIn("S.ctx.state === 'running'", _fn(SRC, "tick"))
        self.assertIn("S.ctx.resume()", _fn(SRC, "tick"))
        self.assertIn("vadStartMin: 0.012, vadStartFactor: 2.2", SRC)      # đo sau khuếch đại (gain ≥ 1,5)
        self.assertIn("Math.max(CFG.vadStartMin, S.noise * CFG.vadStartFactor)", SRC)

    def test_nut_giu_de_noi(self):
        self.assertIn('id="pttBtn"', HTML)
        self.assertIn("PGWake.pttStart()", HTML)
        self.assertIn("PGWake.pttStop()", HTML)
        stop = _fn(SRC, "pttStop")
        self.assertIn("sendAudio(blob, 0, true, true, ctl)", stop)      # skipWake + inConv
        send = _fn(SRC, "sendPrepared")
        self.assertIn("headers['X-Conversation'] = '1'", send)
        self.assertIn("'/api/voice/turn'", send)

    def test_debug_hien_du_thong_tin(self):
        info = _fn(SRC, "debugInfo")
        for key in ("engine", "mime", "gửi_byte", "chờ_ms", "http", "ý_định", "lỗi_gần_nhất", "audio_ctx"):
            with self.subTest(key=key):
                self.assertIn(key, info)
        self.assertIn("'PTT'", info)
        self.assertIn("function debugPanel(", SRC)
        self.assertIn('id="micTestBtn"', HTML)                            # "Nói thử" 3 giây


class TestNavDienThoai(unittest.TestCase):
    def test_media_640_an_chu_pill_wake(self):
        m = re.search(r"@media\(max-width:640px\)\{(.*?)\n\}", HTML, re.S)
        self.assertIsNotNone(m)
        block = m.group(1)
        self.assertIn("#wpt{display:none}", block)
        self.assertIn("#cpt{display:none}", block)
        self.assertIn(".nav-ic{display:inline}", block)
        self.assertRegex(block, r"#wpill\{[^}]*width:40px")

    def test_khong_mat_thong_tin(self):
        self.assertIn('class="nav-ic"', HTML)
        self.assertIn("if(el.title!==txt) el.title=txt;", HTML)         # tooltip chữ đầy đủ cho pill camera
        self.assertIn("pill.title = label + ' — ' + hint", SRC)          # tooltip trạng thái trợ lý
        self.assertIn('id="wakeStatusT"', HTML)                          # trạng thái đầy đủ trong menu ⚙️
        for i in ("wpill", "wpt", "cpill", "cpt"):
            self.assertEqual(len(re.findall(rf'\bid="{i}"', HTML)), 1)


@unittest.skipUnless(shutil.which("node"), "Không có node")
class TestHanhViDienThoai(unittest.TestCase):
    def _run(self, scenario):
        out = subprocess.run(["node", HARNESS, WAKE_JS, scenario], capture_output=True, text=True,
                             encoding="utf-8", timeout=90)
        self.assertEqual(out.returncode, 0, out.stderr)
        res = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertNotIn("error", res, res.get("error"))
        self.assertTrue(res["checks"])
        for name, ok in res["checks"]:
            with self.subTest(scenario=scenario, buoc=name):
                self.assertTrue(ok, name)

    def test_android_nghe_bang_vad_khong_request_rac(self):
        self._run("androidVad")

    def test_ios_ghi_mp4(self):
        self._run("iosMp4")

    def test_audiocontext_bi_treo(self):
        self._run("suspendedCtx")

    def test_micro_chet_bao_va_thu_lai(self):
        self._run("deadMic")

    def test_sr_diec_chuyen_vad(self):
        self._run("srDeaf")

    def test_cham_giu_de_noi(self):
        self._run("ptt")

    def test_ban_ghi_qua_ngan(self):
        self._run("tinyBlob")


if __name__ == "__main__":
    unittest.main()
