"""Kiểm thử chống "ảo giác" Whisper ("Hãy subscribe cho kênh…") ở 3 lớp — cổng chặn audio rác trong wake.js,
tham số gọi Whisper, hậu xử lý stt_filter — và chất lượng micro (khuếch đại + nén, chọn micro, VAD).
Chạy OFFLINE: client Groq được thay bằng đối tượng giả."""

import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import groq_chatbot  # noqa: E402
import stt_filter as sf  # noqa: E402
import wake_engine as we  # noqa: E402
from dashboard_html import DASHBOARD_HTML as HTML  # noqa: E402

WAKE_JS = os.path.join(ROOT, "static", "js", "wake.js")
HARNESS = os.path.join(ROOT, "tests", "wake_autostart_harness.js")
with open(WAKE_JS, encoding="utf-8") as _f:
    SRC = _f.read()


class TestBoLoc(unittest.TestCase):
    def setUp(self):
        sf.reset()

    def test_cau_rac(self):
        for s in ("Hãy subscribe cho kênh của mình nhé", "đăng ký kênh để ủng hộ", "cảm ơn các bạn đã xem",
                  "thanks for watching", "phụ đề được thực hiện bởi", "Phụ đề được thực hiện bởi Amara.org",
                  "Please subscribe!", "Hẹn gặp lại các bạn trong video tiếp theo"):
            with self.subTest(s=s):
                sf.reset()
                self.assertTrue(sf.is_hallucination(s))

    def test_cau_that_khong_bi_loc(self):
        for s in ("Tư thế của tôi thế nào", "bật camera", "hôm nay trời đẹp", "tạm biệt, hẹn gặp lại",
                  "hẹn giờ 30 phút", "có phải mình đang gù lưng không", "tại sao ngồi lâu lại đau lưng"):
            with self.subTest(s=s):
                sf.reset()
                self.assertFalse(sf.is_hallucination(s, 1.2))

    def test_lap_lai_trong_20s(self):
        self.assertTrue(sf.is_hallucination("Hãy subscribe cho kênh", 1.0, key="a", now=0))
        self.assertTrue(sf.is_hallucination("Hãy subscribe cho kênh", 1.0, key="a", now=5))   # lần 2 vẫn lọc
        self.assertFalse(sf.is_hallucination("cái này hay đấy", 3.0, key="b", now=0))
        self.assertTrue(sf.is_hallucination("cái này hay đấy", 3.0, key="b", now=8))         # lặp y hệt < 20 s
        self.assertFalse(sf.is_hallucination("cái này hay đấy", 3.0, key="b", now=40))       # quá 20 s → giữ

    def test_nhac_lai_lenh_that_khong_bi_loc(self):
        self.assertFalse(sf.is_hallucination("bật camera", 1.0, key="c", now=0))
        self.assertFalse(sf.is_hallucination("bật camera", 1.0, key="c", now=3))

    def test_chi_tu_dem_la_rong(self):
        for s in ("ừ", "ờ", "à", "uh", "ờ à", "ừm", "  "):
            with self.subTest(s=s):
                self.assertTrue(sf.is_hallucination(s))
                self.assertEqual(sf.clean(s), "")

    def test_audio_ngan_va_tu_khoa(self):
        self.assertTrue(sf.is_hallucination("hãy subscribe cho kênh", 1.0))                  # ngắn + rác
        sf.reset()
        self.assertFalse(sf.is_hallucination("subscribe kênh mình bị đau lưng thì ngồi thế nào", 4.0))
        sf.reset()
        self.assertTrue(sf.is_hallucination("subscribe kênh mình bị đau lưng thì ngồi thế nào", 2.0))

    def test_tat_bo_loc_bang_bien_moi_truong(self):
        with mock.patch.dict(os.environ, {"STT_HALLUCINATION_FILTER": "0"}):
            self.assertFalse(sf.is_hallucination("Hãy subscribe cho kênh của mình nhé"))
        self.assertTrue(sf.enabled())


def _fake_client(res):
    calls = []

    def create(**kw):
        calls.append(kw)
        return res
    client = SimpleNamespace(audio=SimpleNamespace(transcriptions=SimpleNamespace(create=create)))
    return client, calls


class TestGoiWhisper(unittest.TestCase):
    def setUp(self):
        sf.reset()

    def _run(self, res):
        client, calls = _fake_client(res)
        with mock.patch.object(groq_chatbot, "_get_client", return_value=client):
            out = groq_chatbot.transcribe_audio_ex(b"x" * 500, "turn.wav", key="t")
        return out, calls

    def test_tham_so_chong_ao_giac(self):
        _, calls = self._run({"text": "bật camera", "language": "vietnamese", "duration": 1.4, "segments": []})
        kw = calls[0]
        self.assertEqual(kw["temperature"], 0.0)
        self.assertEqual(kw["response_format"], "verbose_json")
        self.assertNotIn("subscribe", kw["prompt"].lower())
        self.assertNotIn("kênh", kw["prompt"].lower())
        for bad in ("no_speech_threshold", "condition_on_previous_text"):    # API Groq không có
            self.assertNotIn(bad, kw)

    def test_bo_doan_khong_co_tieng_noi(self):
        res = {"text": "Hãy subscribe cho kênh của mình nhé", "duration": 3.0, "language": "vietnamese",
               "segments": [{"text": "Hãy subscribe cho kênh của mình nhé", "no_speech_prob": 0.92,
                             "avg_logprob": -1.4, "compression_ratio": 1.1}]}
        (text, _), _ = self._run(res)
        self.assertEqual(text, "")

    def test_cau_rac_tu_whisper_thanh_rong(self):
        res = {"text": "Cảm ơn các bạn đã xem", "duration": 1.1, "language": "vietnamese",
               "segments": [{"text": "Cảm ơn các bạn đã xem", "no_speech_prob": 0.2, "avg_logprob": -0.3,
                             "compression_ratio": 1.0}]}
        (text, _), _ = self._run(res)
        self.assertEqual(text, "")

    def test_lap_lai_prompt_thanh_rong(self):
        (text, _), _ = self._run({"text": groq_chatbot.STT_PROMPT, "duration": 2.0, "segments": []})
        self.assertEqual(text, "")

    def test_cau_that_giu_nguyen(self):
        res = {"text": "Tư thế của tôi thế nào", "duration": 1.8, "language": "vietnamese",
               "segments": [{"text": "Tư thế của tôi thế nào", "no_speech_prob": 0.01, "avg_logprob": -0.2,
                             "compression_ratio": 1.0}]}
        (text, lang), _ = self._run(res)
        self.assertEqual((text, lang), ("Tư thế của tôi thế nào", "vi"))


class TestWakeEngine(unittest.TestCase):
    def setUp(self):
        sf.reset()
        p = mock.patch.object(groq_chatbot, "get_chat_response",
                              side_effect=AssertionError("câu rác không được tới AI"))
        p.start()
        self.addCleanup(p.stop)

    def test_text_rac_trong_phien_khong_toi_ai(self):
        r = we.process_text_turn("Hãy subscribe cho kênh của mình nhé", {}, followup=True, skip_wake=True)
        self.assertFalse(r["success"])
        self.assertEqual(r["error"], "Mình chưa nghe rõ, bạn nói lại giúp mình nhé.")
        self.assertEqual(r.get("reply", ""), "")

    def test_audio_rac_khong_toi_ai(self):
        with mock.patch.object(groq_chatbot, "transcribe_audio_ex", return_value=("", "vi")) as m:
            r = we.process_turn(b"x" * 500, "turn.wav", {}, session_id="voice-1", followup=True)
        self.assertFalse(r["success"])
        self.assertIn("chưa nghe rõ", r["error"])
        self.assertEqual(m.call_args.kwargs.get("key"), "voice-1")       # luật lặp lại theo phiên


class TestWakeJsTinh(unittest.TestCase):
    def test_khuech_dai_va_nen(self):
        for needle in ("createGain()", "createDynamicsCompressor()", "createMediaStreamDestination()",
                       "comp.threshold.value = -24", "comp.ratio.value = 3", "comp.attack.value = 0.003",
                       "comp.release.value = 0.25", "gainMin: 1.5, gainMax: 4.0", "gainEveryMs: 300",
                       "recBitrate: 128000", "audioBitsPerSecond: CFG.recBitrate"):
            with self.subTest(needle=needle):
                self.assertIn(needle, SRC)

    def test_mime_mp4_webm(self):
        self.assertIn("S.ios ? ['audio/mp4'", SRC)
        self.assertIn("'audio/webm;codecs=opus'", SRC)
        self.assertIn("MediaRecorder.isTypeSupported", SRC)

    def test_cong_chan_audio_rac(self):
        for needle in ("minUtterMs: 600", "gateLoudFrames: 8", "gateRmsFactor: 1.6",
                       "avgRms < S.noise * CFG.gateRmsFactor", "S.uttLoud < CFG.gateLoudFrames",
                       "'Chưa nghe thấy giọng nói'", "function prepareAudio(", "function encodeWav(",
                       "if (S.srResults === uttResultsAtStart) { S.dropped++; noVoice(); return; }"):
            with self.subTest(needle=needle):
                self.assertIn(needle, SRC)

    def test_vad_nhay_hon(self):
        for needle in ("vadStartMin: 0.012, vadStartFactor: 2.2", "vadEndMin: 0.010, vadEndFactor: 1.8",
                       "startMs: 120", "endSilenceMs: 700", "maxUtterMs: 9000", "weakHintMs: 8000",
                       "Micro yếu — vào ⚙️ chọn micro khác hoặc nói gần hơn"):
            with self.subTest(needle=needle):
                self.assertIn(needle, SRC)

    def test_chon_micro(self):
        for needle in ("lsGet('pg_mic_device')", "deviceId = { exact: dev }", "a.sampleRate = 48000",
                       "echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1",
                       "return gum({ audio: true })", "function setMic(", "enumerateDevices"):
            with self.subTest(needle=needle):
                self.assertIn(needle, SRC)
        self.assertIn('id="micSelect"', HTML)
        self.assertIn("PGWake.setMic(id)", HTML)

    def test_thanh_am_luong_va_debug(self):
        self.assertIn('id="vhudLevel"', HTML)
        self.assertIn("PGWake.level * 100", HTML)
        info = SRC[SRC.index("function debugInfo("):SRC.index("\n  }\n", SRC.index("function debugInfo("))]
        for key in ("micro:", "sample_rate:", "gain:", "rms_câu:", "gửi_byte:", "transcript:"):
            with self.subTest(key=key):
                self.assertIn(key, info)
        self.assertIn("if (DEBUG) S.net.text", SRC)                        # lời nhận về chỉ ở chế độ gỡ lỗi


@unittest.skipUnless(shutil.which("node"), "Không có node")
class TestHanhVi(unittest.TestCase):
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

    def test_tieng_ngan_khong_gui(self):
        self._run("quietGate")

    def test_sr_khong_ra_chu_thi_khong_gui_whisper(self):
        self._run("srNoText")


if __name__ == "__main__":
    unittest.main()
