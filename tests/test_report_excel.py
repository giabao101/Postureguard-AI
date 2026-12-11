"""Biểu đồ báo cáo tuần + xuất Excel: /api/reports/weekly/stats, /api/reports/weekly/export, report_excel.
Chạy OFFLINE: SQLite tạm, không gọi Groq."""

import io
import os
import re
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from openpyxl import load_workbook  # noqa: E402

import learning  # noqa: E402
import report_excel  # noqa: E402
import test_tutor_observer as _tto  # noqa: E402   (import module, không kéo lớp test cũ vào chạy lại)

_TempDB = _tto._TempDB

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _seed(user, key):
    start, _ = learning.week_range(key)
    learning._add_daily(user, learning.local_day(start + 7200), 3600, 3600 * 75, 600)            # T2: 60', sai 10'
    learning._add_daily(user, learning.local_day(start + 2 * 86400 + 7200), 1800, 1800 * 90, 0)  # T4: 30'


class TestBangTheoNgay(_TempDB):
    def test_dong_theo_ngay(self):
        key = learning.week_key()
        _seed("u", key)
        rows = report_excel.daily_rows(learning.week_stats("u", key))
        self.assertEqual(len(rows), 7)
        self.assertEqual([r["weekday"] for r in rows][:3], ["Thứ Hai", "Thứ Ba", "Thứ Tư"])
        self.assertEqual((rows[0]["good"], rows[0]["bad"], rows[0]["total"], rows[0]["avg_score"]), (50, 10, 60, 75))
        self.assertEqual((rows[1]["total"], rows[1]["avg_score"]), (0, None))
        self.assertEqual(rows[2]["good"], 30)

    def test_sai_khong_vuot_tong(self):
        st = {"posture": {"daily": [{"day": "2026-12-07", "minutes": 5, "bad_minutes": 9, "avg_score": 40}]}}
        r = report_excel.daily_rows(st)[0]
        self.assertEqual((r["good"], r["bad"]), (0, 5))


class TestFileExcel(_TempDB):
    def _wb(self, report=""):
        key = learning.week_key()
        _seed("u", key)
        st = learning.week_stats("u", key)
        st["posture"]["error_counts"] = {"HUNCHED_BACK": 4, "HEAD_TILT": 2}
        return load_workbook(io.BytesIO(report_excel.build_weekly_xlsx(st, report)))

    def test_ba_trang_va_bieu_do(self):
        wb = self._wb("1. Tổng quan tuần\nBạn ngồi khá tốt.")
        self.assertEqual(wb.sheetnames, ["Theo ngày", "Lỗi tư thế", "Báo cáo"])
        ws = wb["Theo ngày"]
        self.assertEqual(ws["A4"].value, "Ngày")
        self.assertEqual([ws.cell(row=5, column=c).value for c in range(2, 7)], ["Thứ Hai", 50, 10, 60, 75])
        self.assertEqual(ws["C12"].value, "=SUM(C5:C11)")              # dòng cả tuần dùng công thức
        self.assertEqual(len(ws._charts), 2, "cột chồng + đường điểm, hai biểu đồ riêng")
        self.assertEqual(wb["Lỗi tư thế"]["A5"].value, "Gù lưng")
        self.assertEqual(wb["Lỗi tư thế"]["B5"].value, 4)
        self.assertEqual(len(wb["Lỗi tư thế"]._charts), 1)
        self.assertEqual(wb["Báo cáo"]["A4"].value, "1. Tổng quan tuần")

    def test_tuan_trong_van_xuat_duoc(self):
        key = learning.week_key()
        wb = load_workbook(io.BytesIO(report_excel.build_weekly_xlsx(learning.week_stats("rong", key))))
        self.assertEqual(wb["Theo ngày"]["E5"].value, 0)
        self.assertIn("chưa bị nhắc", wb["Lỗi tư thế"]["A5"].value)
        self.assertNotIn("Báo cáo", wb.sheetnames)        # chưa viết báo cáo chữ → không có trang trống


class TestAPIBieuDoVaExcel(_TempDB):
    def setUp(self):
        super().setUp()
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        import api_common
        app = FastAPI()
        app.include_router(api_common.create_common_router(lambda r: {}, lambda r, a, d: None,
                                                           user_of=lambda r: "may-test"))
        self.c = TestClient(app)

    def test_stats_tuan_hien_tai(self):
        _seed("may-test", learning.week_key())
        d = self.c.get("/api/reports/weekly/stats").json()
        self.assertTrue(d["success"])
        self.assertEqual(len(d["stats"]["posture"]["daily"]), 7)
        self.assertEqual(d["stats"]["posture"]["present_minutes"], 90)
        self.assertEqual(d["error_names"]["HUNCHED_BACK"], "gù lưng")          # tên lỗi cho biểu đồ phân tích
        self.assertEqual(self.c.get("/api/reports/weekly/stats?week=abc").status_code, 400)
        self.assertTrue(self.c.get("/api/reports/weekly/stats?week=last").json()["success"])

    def test_tai_file_excel(self):
        key = learning.week_key()
        _seed("may-test", key)
        with mock.patch("groq_chatbot.observer_chat", return_value="1. Tổng quan tuần\n" + "Ổn định. " * 20):
            self.c.post("/api/reports/weekly/generate", json={"week": "current"})
        r = self.c.get("/api/reports/weekly/export?week=current")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["content-type"], XLSX)
        self.assertIn(f'filename="bao-cao-tu-the-{key}.xlsx"', r.headers["content-disposition"])
        wb = load_workbook(io.BytesIO(r.content))
        self.assertEqual(wb["Theo ngày"]["F5"].value, 75)
        self.assertEqual(wb["Báo cáo"]["A4"].value, "1. Tổng quan tuần")
        self.assertEqual(self.c.get("/api/reports/weekly/export?week=2026-13").status_code, 400)


class TestDashboard(unittest.TestCase):
    def test_the_bao_cao_co_bieu_do_va_nut_excel(self):
        from dashboard_html import DASHBOARD_HTML as h
        for needle in ('id="wr-c1"', 'id="wr-c2"', 'id="wr-xlsx"', "/api/reports/weekly/export",
                       "/api/reports/weekly/stats", 'id="wr-tbl"', "Ngồi đúng", "Ngồi sai", "_wrChart('current')",
                       'id="wr-c3"', "function _wrDrawErrors(", "Chưa bị nhắc lần nào"):
            self.assertIn(needle, h)
        # tuần trống: vẫn vẽ biểu đồ (trục 0) + ghi chú, không ẩn khung biểu đồ
        self.assertNotIn("f.hidden = empty", h)
        self.assertTrue(re.search(r'<svg id="wr-c1"[^>]*role="img"', h))


if __name__ == "__main__":
    unittest.main()
