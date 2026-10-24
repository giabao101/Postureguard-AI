"""Kiểm thử phần xử lý văn bản của chatbot (offline, không gọi Groq)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import groq_chatbot as gc  # noqa: E402


class TestDanhSachThanhCauNoi(unittest.TestCase):
    def test_gach_dau_dong_noi_vao_cau_dan(self):
        src = "Bạn nên:\n- Ngồi thẳng lưng\n- Thả lỏng vai\n- Cho mắt nghỉ 20 giây"
        self.assertEqual(gc.list_to_speech(src),
                         "Bạn nên ngồi thẳng lưng, thả lỏng vai và cho mắt nghỉ 20 giây.")

    def test_danh_sach_danh_so(self):
        src = "Mình gợi ý 3 bài:\n1. Xoay cổ\n2. Kéo giãn vai\n3. Vặn mình"
        self.assertEqual(gc.list_to_speech(src),
                         "Mình gợi ý 3 bài, thứ nhất, xoay cổ; thứ hai, kéo giãn vai; và cuối cùng, vặn mình.")

    def test_khong_pha_ban_hien_thi(self):
        src = "Bạn nên:\n- Ngồi thẳng lưng\n- Thả lỏng vai"
        self.assertEqual(gc._normalize_display(src), "Bạn nên:\n• Ngồi thẳng lưng\n• Thả lỏng vai")

    def test_giu_tu_viet_tat(self):
        self.assertEqual(gc.list_to_speech("Cần:\n- PC\n- USB"), "Cần PC và USB.")

    def test_buoc_giai_toan(self):
        self.assertEqual(gc.list_to_speech("Bước 1: Đặt ẩn\nBước 2: Giải"), "Bước 1: Đặt ẩn. Bước 2: Giải.")

    def test_ban_noi_khong_markdown_khong_latex(self):
        out = gc.to_speech("**Chú ý**: $x^2$ và $$\\int_0^1 x\\,dx$$", read_math=False)
        self.assertNotIn("**", out)
        self.assertNotIn("$", out)
        self.assertIn("x bình phương", out)


class TestNgonNgu(unittest.TestCase):
    def test_phat_hien_tieng_anh(self):
        en = "You should keep your back straight and take a short break every thirty minutes to stretch."
        self.assertTrue(gc._looks_non_vietnamese(en))

    def test_phat_hien_tron_anh_viet(self):
        mixed = ("Bạn nên keep your back straight and relax the shoulders, it is important for the "
                 "spine and you will feel better.")
        self.assertTrue(gc._looks_non_vietnamese(mixed))

    def test_tieng_viet_chuan(self):
        vi = "Bạn nên ngồi thẳng lưng, thả lỏng vai và cứ ba mươi phút thì đứng dậy giãn cơ một chút nhé."
        self.assertFalse(gc._looks_non_vietnamese(vi))

    def test_cau_ngan_khong_ket_luan(self):
        self.assertFalse(gc._looks_non_vietnamese("OK, done."))

    def test_bo_qua_cong_thuc(self):
        self.assertFalse(gc._looks_non_vietnamese("Kết quả: $$\\frac{a+b}{c} = \\sqrt{x^2+y^2}$$ bạn nhé."))

    def test_nhan_dien_ngon_ngu_nguoi_dung(self):
        self.assertEqual(gc.detect_user_language("Tư thế của mình thế nào?"), "vi")
        self.assertEqual(gc.detect_user_language("What is the best sitting posture?"), "en")
        self.assertEqual(gc.detect_user_language("ngoi thang lung the nao"), "vi")

    def test_loc_the_think(self):
        self.assertEqual(gc._strip_think_tags("<think>nháp</think>Xin chào"), "Xin chào")


class TestLichSuLRU(unittest.TestCase):
    def test_gioi_han_200_session(self):
        h = gc.ChatHistory(max_sessions=200, ttl_sec=1800)
        for i in range(250):
            h.append(f"s{i}", "hỏi", "đáp")
        self.assertEqual(len(h), 200)
        self.assertEqual(h.get("s0"), [])
        self.assertTrue(h.get("s249"))

    def test_ttl_30_phut(self):
        now = [1000.0]
        h = gc.ChatHistory(ttl_sec=1800, clock=lambda: now[0])
        h.append("a", "hỏi", "đáp")
        now[0] += 1700
        self.assertTrue(h.get("a"))
        now[0] += 1900
        self.assertEqual(h.get("a"), [])

    def test_giu_toi_da_6_luot(self):
        h = gc.ChatHistory(max_turns=6)
        for i in range(10):
            h.append("x", f"q{i}", f"a{i}")
        hist = h.get("x")
        self.assertEqual(len(hist), 12)
        self.assertEqual(hist[0]["content"], "q4")


class TestPrompt(unittest.TestCase):
    def test_nhac_tu_the_khi_dang_sai(self):
        p = gc._build_system_prompt({"status": "BAD_POSTURE", "reason": "gù lưng"})
        self.assertIn("ĐANG ngồi sai", p)
        self.assertNotIn("ĐANG ngồi sai", gc._build_system_prompt({"status": "GOOD_POSTURE"}))

    def test_che_do_giong_noi_cam_liet_ke(self):
        p = gc._build_system_prompt({}, voice=True)
        self.assertIn("không liệt kê", p)
        self.assertIn("xưng \"mình\"", p.lower())


if __name__ == "__main__":
    unittest.main()
