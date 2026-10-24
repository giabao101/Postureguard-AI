"""Kiểm thử wake word, cắt câu hỏi và phân loại ý định (offline, không gọi API)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import wake_engine as we  # noqa: E402
import voice_command  # noqa: E402

POSITIVE = [
    ("Xin chào", "xin chao", ""),
    ("xin chào, bật camera giúp mình", "xin chao", "bật camera giúp mình"),
    ("Trợ lý ơi cho mình hỏi tư thế hiện tại thế nào", "tro ly oi", "tư thế hiện tại thế nào"),
    ("Trợ lí ơi tắt camera", "tro ly oi", "tắt camera"),             # Whisper viết "lí"
    ("AI ơi, hẹn giờ 30 phút", "ai oi", "hẹn giờ 30 phút"),
    ("Hello", "hello", ""),
    ("Hello AI what is good posture", "hello ai", "what is good posture"),
    ("Hi AI", "hi ai", ""),
    ("Hey AI, bật cam", "hey ai", "bật cam"),
    ("Posture gard ơi mình bị đau lưng", "posture guard", "mình bị đau lưng"),  # sai chính tả
    ("Xin chầu bạn", "xin chao", ""),                                   # Whisper nghe nhầm dấu
    ("Ok AI tắt hẹn giờ", "ok ai", "tắt hẹn giờ"),
    ("Chào bạn, mấy giờ rồi?", "chao ban", "mấy giờ rồi?"),
    ("Alo AI ơi", "alo ai", ""),
    ("hi", "hi", ""),
]

NEGATIVE = [
    "Chị ơi mở cửa giúp em",
    "Mình thích hình này lắm",
    "Hại lắm đấy",
    "Hai giờ nữa mình đi học",
    "Hài quá đi",
    "Chào mừng các bạn đến với lớp học",
    "Hình như trời sắp mưa",
    "Thích thì làm thôi",
    "Bài này khó quá",
    "Mình đang chill",
    "Nhìn chị kìa",
    "Giai đoạn này hơi mệt",
    "This is a hint",
    "Alo alo một hai ba",
]


class TestWakeWord(unittest.TestCase):
    def test_nhan_dung(self):
        for text, phrase, remainder in POSITIVE:
            with self.subTest(text=text):
                m = we.detect_wake_word(text)
                self.assertTrue(m.found, text)
                self.assertEqual(m.phrase, phrase)
                self.assertEqual(m.remainder, remainder)

    def test_khong_nhan_nham(self):
        for text in NEGATIVE:
            with self.subTest(text=text):
                self.assertFalse(we.detect_wake_word(text).found, text)

    def test_cat_cau_giu_dau_tieng_viet(self):
        # Bản cũ cắt lệch vì dùng vị trí của chuỗi đã bỏ dấu trên chuỗi gốc
        m = we.detect_wake_word("Xin chào, nhắc tôi uống nước")
        self.assertEqual(m.remainder, "nhắc tôi uống nước")

    def test_jaro_winkler(self):
        self.assertAlmostEqual(we.jaro_winkler("martha", "marhta"), 0.961, places=3)
        self.assertEqual(we.jaro_winkler("abc", "abc"), 1.0)
        self.assertEqual(we.jaro_winkler("", "abc"), 0.0)

    def test_lop_tuong_thich_cu(self):
        ok, rest = voice_command.detect_wake_word("Xin chào bật camera")
        self.assertTrue(ok)
        self.assertEqual(rest, "bật camera")


class TestYDinh(unittest.TestCase):
    def test_lenh(self):
        cases = {
            "bật camera giúp mình": "camera_on",
            "tắt cam đi": "camera_off",
            "chuyển sang chế độ thủ công": "set_manual",
            "về chế độ tự động": "set_auto",
            "tắt hẹn giờ": "stop_timer",
            "reset arduino": "reset_arduino",
        }
        for text, action in cases.items():
            with self.subTest(text=text):
                intent, data = we.classify_intent(text, True)
                self.assertEqual(intent, "command")
                self.assertEqual(data["action"], action)

    def test_hen_gio(self):
        for text, minutes in (("hẹn giờ 30 phút", 30), ("đặt giờ 1 tiếng", 60), ("hẹn giờ ba mươi phút", 30),
                              ("hẹn giờ bốn lăm phút", 45), ("hẹn giờ mười lăm phút", 15),
                              ("hẹn giờ 2 giờ", 120)):
            with self.subTest(text=text):
                cmd = we.parse_command(text)
                self.assertIsNotNone(cmd)
                self.assertEqual(cmd["minutes"], minutes)

    def test_khong_nham_lenh(self):
        for text in ("mình bật cười", "tắt cả đèn rồi", "cảm ơn bạn nhiều"):
            with self.subTest(text=text):
                self.assertIsNone(we.parse_command(text))

    def test_cac_loai_y_dinh(self):
        self.assertEqual(we.classify_intent("", True)[0], "wake_only")
        self.assertEqual(we.classify_intent("", False)[0], "none")
        self.assertEqual(we.classify_intent("cảm ơn", True)[0], "chit_chat")
        self.assertEqual(we.classify_intent("tạm biệt", True)[1]["kind"], "bye")
        self.assertEqual(we.classify_intent("tư thế của mình thế nào", True)[0], "question")
        self.assertEqual(we.classify_intent("đau lưng thì sao?", True)[0], "question")


if __name__ == "__main__":
    unittest.main()
