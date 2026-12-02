"""Gia sư + quan sát viên (huấn luyện bằng ngữ cảnh): vai gia sư, thẻ META → nhật ký học, hồ sơ lớp,
ôn tập trắc nghiệm, thời gian ngồi theo ngày, báo cáo tuần. Chạy OFFLINE: SQLite tạm + Groq giả."""

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import groq_chatbot as gc  # noqa: E402
import learning  # noqa: E402
import posture_memory  # noqa: E402
import storage  # noqa: E402


class _TempDB(unittest.TestCase):
    """Mỗi test một file SQLite riêng; không có DATABASE_URL."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.env = mock.patch.dict(os.environ, {"POSTURE_DB_PATH": os.path.join(self.dir, "t.db"),
                                                "DATABASE_URL": "", "DEEPTUTOR_URL": ""})
        self.env.start()
        learning._ready.clear()
        gc._tutor_sessions.clear()
        gc._history = gc.ChatHistory()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.dir, ignore_errors=True)


class TestTheMeta(unittest.TestCase):
    def test_tach_the_meta(self):
        text, meta = learning.split_meta('Bước 1: tính $\\Delta$.\n<<META {"subject":"Toán","topic":"PT bậc hai",'
                                         '"kind":"exercise","correct":null}>>')
        self.assertEqual(text, "Bước 1: tính $\\Delta$.")
        self.assertEqual(meta["subject"], "Toán")
        self.assertIsNone(meta["correct"])

    def test_the_hong_hoac_cut_cut(self):
        self.assertEqual(learning.split_meta("Xin chào <<META {sai json}>>"), ("Xin chào", None))
        self.assertEqual(learning.split_meta('Câu trả lời <<META {"subject":"To')[0], "Câu trả lời")
        self.assertEqual(learning.split_meta("Không có thẻ"), ("Không có thẻ", None))


class TestGiaSu(_TempDB):
    def _fake(self, reply):
        self.sent = []

        def chat_once(model, messages, t, n):
            self.sent.append(messages)
            return reply
        return mock.patch.object(gc, "_chat_once", side_effect=chat_once)

    META_OK = ('Đúng rồi! $\\Delta=1$ nên nghiệm là 2 và 3.\n'
               '<<META {"subject":"Toán","topic":"Phương trình bậc hai","kind":"answer_check","correct":true}>>')

    def test_cau_hoc_tap_dung_vai_gia_su_va_ghi_nhat_ky(self):
        learning.set_profile("may1", grade="10", subjects="Toán")
        with self._fake(self.META_OK):
            reply, speech = gc.get_chat_response("Giải phương trình x^2 - 5x + 6 = 0", {}, session_id="s1",
                                                 user_id="may1")
        system = self.sent[0][0]["content"]
        self.assertIn("GIA SƯ", system)
        self.assertIn("lớp 10", system)
        self.assertNotIn("META", reply)
        self.assertNotIn("META", speech)
        ev = learning.study_events("may1", 0, time.time() + 5)
        self.assertEqual([(e["subject"], e["topic"], e["kind"], e["correct"]) for e in ev],
                         [("Toán", "Phương trình bậc hai", "answer_check", 1)])

    def test_tra_loi_tiep_van_la_gia_su_trong_phien(self):
        with self._fake(self.META_OK):
            gc.get_chat_response("Giải phương trình x^2 - 5x + 6 = 0", {}, session_id="s1", user_id="u")
            gc.get_chat_response("Delta = 1, nghiệm là 2 và 3", {}, session_id="s1", user_id="u")
            gc.get_chat_response("Delta = 1", {}, session_id="khac", user_id="u")
        self.assertIn("GIA SƯ", self.sent[1][0]["content"])
        self.assertNotIn("GIA SƯ", self.sent[2][0]["content"])          # phiên khác, không phải câu học tập

    def test_tu_the_va_che_do_tat(self):
        with self._fake("Bạn đang ngồi khá tốt."):
            gc.get_chat_response("Tư thế của tôi thế nào?", {}, session_id="s", user_id="u")
            gc.get_chat_response("Giải phương trình x + 1 = 0", {}, session_id="s2", user_id="u", mode="chat")
            gc.get_chat_response("Kể chuyện cười đi", {}, session_id="s3", user_id="u", mode="tutor")
        self.assertNotIn("GIA SƯ", self.sent[0][0]["content"])
        self.assertNotIn("GIA SƯ", self.sent[1][0]["content"])
        self.assertIn("GIA SƯ", self.sent[2][0]["content"])

    def test_ho_so_va_lich_su_vao_prompt(self):
        learning.record_event("u", "Toán", "Lượng giác", "answer_check", False)
        learning.record_event("u", "Toán", "Lượng giác", "answer_check", False)
        prompt = gc._build_tutor_prompt({"status": "BAD_POSTURE", "reason": "gù lưng"}, "u", voice=True)
        self.assertIn("Lượng giác (2 lần)", prompt)
        self.assertIn("ngồi sai", prompt)
        self.assertIn("GIỌNG NÓI", prompt)
        with self.assertRaises(ValueError):
            learning.set_profile("u", grade="13")


class TestOnTap(_TempDB):
    QUIZ = {"subject": "Toán", "topic": "Phân số", "questions": [
        {"q": "1/2 + 1/2 = ?", "options": ["0", "1", "2", "1/4"], "answer": 1, "explain": "Cộng tử số."},
        {"q": "Thiếu lựa chọn", "options": ["a"], "answer": 0},
        {"q": "2/4 rút gọn?", "options": ["1/2", "2", "4", "1/4"], "answer": 0, "explain": "Chia 2."}]}

    def test_sinh_de_va_loc_cau_hong(self):
        raw = "```json\n" + json.dumps(self.QUIZ, ensure_ascii=False) + "\n```"
        with mock.patch.object(gc, "_chat_any", return_value=raw):
            quiz = gc.generate_quiz("Phân số", "u", n=5)
        self.assertEqual(len(quiz["questions"]), 2)
        self.assertEqual(quiz["questions"][0]["answer"], 1)

    def test_ai_tra_sai_dinh_dang_thu_lai_roi_bo(self):
        with mock.patch.object(gc, "_chat_any", return_value="không phải json") as m:
            self.assertIsNone(gc.generate_quiz("Phân số", "u"))
        self.assertEqual(m.call_count, 2)


class TestThoiGianNgoi(_TempDB):
    def test_gom_theo_phut_va_ngay(self):
        tr = learning.PresenceTracker()
        t0 = learning.week_range(learning.week_key(time.time()))[0] + 10 * 3600     # thứ Hai 10:00
        t = t0
        for i in range(150):                 # 150 khung × 1 s, nửa sau ngồi sai, có 1 khoảng mất mạng 30 s
            t += 30 if i == 100 else 1
            tr.add("u", True, 60 if i >= 75 else 90, i >= 75, now=t)
        tr.flush_all()
        st = learning.week_stats("u", learning.week_key(t0))
        day = st["posture"]["daily"][0]
        self.assertEqual(day["minutes"], round(149 / 60) if 149 / 60 % 1 >= .5 else int(149 / 60))
        self.assertTrue(70 <= day["avg_score"] <= 80)
        self.assertEqual(st["posture"]["present_minutes"], day["minutes"])

    def test_khong_co_nguoi_khong_tinh(self):
        tr = learning.PresenceTracker()
        for i in range(200):
            tr.add("u", False, 100, False, now=1000.0 + i)
        tr.flush_all()
        learning._ensure()
        self.assertEqual(storage.query("SELECT COUNT(*) AS n FROM posture_daily")[0]["n"], 0)


class TestBaoCaoTuan(_TempDB):
    def _seed(self, key):
        start, _ = learning.week_range(key)
        for i, ok in enumerate([True, False, False, True, True]):
            learning.record_event("u", "Toán", "Hàm số" if i < 3 else "Phân số", "quiz", ok, ts=start + 3600 * (i + 1))
        learning.record_event("u", "Tiếng Anh", "Thì hiện tại", "concept", None, ts=start + 90000)
        learning._add_daily("u", learning.local_day(start + 7200), 3600, 3600 * 75, 600)
        with mock.patch("time.time", return_value=start + 5000):
            posture_memory.init_db()
            posture_memory.log_posture_errors(["HUNCHED_BACK"], 60, "gù", "u")

    def test_so_lieu_tuan(self):
        key = learning.week_key()
        self._seed(key)
        st = learning.week_stats("u", key)
        self.assertEqual(st["posture"]["present_minutes"], 60)
        self.assertEqual(st["posture"]["avg_score"], 75)
        self.assertEqual(st["posture"]["alerts"], 1)
        self.assertEqual(st["study"]["events"], 6)
        self.assertEqual((st["study"]["quiz_correct"], st["study"]["quiz_total"]), (3, 5))
        self.assertEqual(st["study"]["weak"][0]["topic"], "Toán: Hàm số")
        self.assertTrue(learning.has_data(st))

    def test_viet_bao_cao_va_luu(self):
        key = learning.week_key()
        self._seed(key)
        seen = {}

        def fake(prompt):
            seen["p"] = prompt
            return "1. Tổng quan tuần\n" + "Bạn học khá đều, giữ vững nhé. " * 5
        rep = learning.generate_report("u", key, chat=fake)
        self.assertIn("Toán: Hàm số (1/3)", seen["p"])
        self.assertIn("gù lưng 1 lần", seen["p"])
        self.assertIn("Tổng quan", rep["report"])
        self.assertEqual(learning.list_reports("u")[0]["week"], key)

    def test_ai_loi_dung_bao_cao_du_phong(self):
        key = learning.week_key()
        self._seed(key)

        def boom(prompt):
            raise RuntimeError("Groq lỗi")
        rep = learning.generate_report("u", key, chat=boom)
        self.assertIn("5. Kế hoạch tuần tới", rep["report"])
        self.assertIn("Toán: Hàm số", rep["report"])

    def test_tu_viet_tuan_truoc_mot_lan(self):
        last = learning.previous_week(learning.week_key())
        self._seed(last)
        calls = []
        chat = lambda p: calls.append(1) or "Báo cáo tuần đầy đủ. " * 10       # noqa: E731
        self.assertIsNotNone(learning.ensure_last_week("u", chat=chat))
        self.assertIsNone(learning.ensure_last_week("u", chat=chat))
        self.assertEqual(len(calls), 1)
        self.assertIsNone(learning.ensure_last_week("nguoi-khac", chat=chat))   # không có số liệu → không viết

    def test_tuan_viet_nam(self):
        self.assertEqual(learning.previous_week("2026-W01"), "2025-W52")
        s, e = learning.week_range("2026-W49")
        self.assertEqual(e - s, 7 * 86400)
        self.assertEqual(learning.local_day(s), "2026-11-30")             # thứ Hai, giờ Việt Nam
        self.assertIn("30/11", learning.week_label("2026-W49"))


class TestAPI(_TempDB):
    def setUp(self):
        super().setUp()
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        import api_common
        app = FastAPI()
        app.include_router(api_common.create_common_router(lambda r: {}, lambda r, a, d: None,
                                                           user_of=lambda r: "may-test"))
        self.c = TestClient(app)

    def test_ho_so(self):
        self.assertTrue(self.c.post("/api/learner", json={"grade": "9", "subjects": "Toán, Anh"}).json()["success"])
        self.assertEqual(self.c.get("/api/learner").json()["profile"]["grade"], "9")
        self.assertFalse(self.c.post("/api/learner", json={"grade": "99"}).json()["success"])

    def test_ket_qua_on_tap_va_bao_cao(self):
        r = self.c.post("/api/tutor/quiz/result", json={"subject": "Toán", "topic": "Phân số",
                                                         "results": [True, False, True]}).json()
        self.assertEqual((r["correct"], r["total"]), (2, 3))
        with mock.patch.object(gc, "observer_chat", return_value="Báo cáo tuần chi tiết. " * 10):
            rep = self.c.post("/api/reports/weekly/generate", json={"week": "current"}).json()
        self.assertTrue(rep["success"])
        self.assertEqual(rep["report"]["stats"]["study"]["quiz_total"], 3)
        lst = self.c.get("/api/reports/weekly").json()
        self.assertEqual(lst["storage"], "sqlite")
        self.assertEqual(lst["reports"][0]["week"], lst["current_week"])
        self.assertFalse(self.c.post("/api/reports/weekly/generate", json={"week": "abc"}).json()["success"])

    def test_chat_truyen_che_do(self):
        with mock.patch.object(gc, "_chat_once", return_value="Ok.\n<<META {\"subject\":\"Khác\",\"topic\":\"Chung\","
                                                              "\"kind\":\"question\",\"correct\":null}>>") as m:
            d = self.c.post("/api/chat", json={"message": "Kể chuyện", "mode": "tutor"}).json()
        self.assertEqual(d["reply"], "Ok.")
        self.assertIn("GIA SƯ", m.call_args[0][1][0]["content"])


class TestDanhGiaCauTraLoi(TestAPI):
    """Lỗi cũ: 👍/👎 gắn vào lần nhắc tư thế gần nhất → chưa bị nhắc lần nào thì "Chưa có log nào để gắn feedback"."""

    def test_danh_gia_khi_chua_co_lan_nhac_nao(self):
        d = self.c.post("/api/feedback", json={"useful": True, "kind": "chat"}).json()
        self.assertTrue(d["success"])
        rows = learning.feedback_rows("may-test", 0, time.time() + 5)
        self.assertEqual([(r["useful"], r["kind"]) for r in rows], [(1, "chat")])

    def test_che_gia_su_thi_lan_sau_giang_cham_hon(self):
        self.c.post("/api/feedback", json={"useful": False, "kind": "tutor", "subject": "Toán", "topic": "Tích phân"})
        ctx = learning.learning_context("may-test")
        self.assertIn("CHƯA HỮU ÍCH", ctx)
        self.assertIn("Toán: Tích phân", ctx)
        self.assertIn("Tích phân", gc._build_tutor_prompt({}, "may-test", voice=False))

    def test_chat_tra_ve_loai_cau_tra_loi(self):
        meta = '\n<<META {"subject":"Toán","topic":"Tích phân","kind":"concept","correct":null}>>'
        with mock.patch.object(gc, "_chat_once", return_value="Tích phân là diện tích." + meta):
            d = self.c.post("/api/chat", json={"message": "Giảng giúp mình tích phân", "session_id": "x"}).json()
        self.assertEqual(d["turn"], {"kind": "tutor", "subject": "Toán", "topic": "Tích phân"})
        with mock.patch.object(gc, "_chat_once", return_value="Chào bạn!"):
            d = self.c.post("/api/chat", json={"message": "Chào", "session_id": "y"}).json()
        self.assertEqual(d["turn"]["kind"], "chat")

    def test_bao_cao_tuan_dem_danh_gia(self):
        for ok in (True, True, False):
            learning.record_feedback("may-test", ok, "chat")
        st = learning.week_stats("may-test", learning.week_key())
        self.assertEqual(st["feedback"], {"useful": 2, "not_useful": 1})
        self.assertIn("2 hữu ích, 1 chưa hữu ích", learning._stats_text(st))


class TestPostgresSQL(unittest.TestCase):
    """Bản Postgres (Neon) không chạy được offline — kiểm tra phần đổi câu SQL và nhận diện cấu hình."""

    def test_doi_dau_hoi(self):
        self.assertEqual(storage._pg_sql("SELECT * FROM t WHERE a=? AND b=?"), "SELECT * FROM t WHERE a=%s AND b=%s")

    def test_nhan_dien(self):
        with mock.patch.dict(os.environ, {"DATABASE_URL": "postgresql://u:p@ep-x.neon.tech/db?sslmode=require"}):
            self.assertTrue(storage.is_postgres())
            self.assertEqual(storage.backend_name(), "postgres")
        with mock.patch.dict(os.environ, {"DATABASE_URL": ""}):
            self.assertFalse(storage.is_postgres())


if __name__ == "__main__":
    unittest.main()
