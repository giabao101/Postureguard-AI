"""Bảo đảm bộ chấm chất lượng hội thoại hoạt động đúng (offline)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chat_quality_check as cq  # noqa: E402


class TestBoCham(unittest.TestCase):
    def test_du_20_cau(self):
        self.assertEqual(len(cq.CASES), 20)

    def test_cau_tra_loi_tot(self):
        r = cq.check_reply("Bạn ngồi khá ổn, điểm 85. Nhớ thả lỏng vai nhé.", "Bạn ngồi khá ổn.", "vi", True)
        self.assertTrue(all(r.values()), r)

    def test_bat_loi(self):
        r = cq.check_reply("**Là một AI**, tôi là trợ lý.\n- a\n- b", "$x^2$", "vi", True)
        for k in ("KHONG_MARKDOWN", "GIONG_NOI", "XUNG_HO", "DO_DAI"):
            self.assertFalse(r[k], k)

    def test_khong_dau(self):
        r = cq.check_reply("Ban nen ngoi thang lung va tha long vai nhe, moi ba muoi phut dung day.", "x", "vi", False)
        self.assertFalse(r["CO_DAU"])

    def test_tieng_anh(self):
        r = cq.check_reply("Keep your back straight and your screen at eye level.", "Keep it.", "en", False)
        self.assertTrue(r["NGON_NGU"])


if __name__ == "__main__":
    unittest.main()
