"""
Hai chế độ (1 = phần cứng, 2 = phần mềm), phiên học, nhắc nghỉ khi hết giờ, ghi cảnh báo sai.
Chạy OFFLINE: SQLite tạm, không camera, không MQTT, không Groq.
"""

import io
import os
import re
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("DEVICE_TOKEN", "token-test-123")
os.environ.setdefault("POSTURE_DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

import cloud_server as cs  # noqa: E402
import hardware_mode as hm  # noqa: E402
import report_excel  # noqa: E402
import sessions  # noqa: E402
import test_tutor_observer as _tto  # noqa: E402

from dashboard_html import DASHBOARD_HTML as HTML  # noqa: E402

_TempDB = _tto._TempDB
H = {"X-Device-Token": "token-test-123", "X-Device-Id": "mode-test"}


class TestHardwareMonitor(unittest.TestCase):
    def feed(self, m, start, secs, status="CUI_GAP", score=30):
        return [(t, e) for t in range(start, start + secs) if (e := m.update(status, score, float(t)))]

    def test_moc_5_15_30_giay(self):
        m = hm.HardwareMonitor({})
        ev = self.feed(m, 0, 61)
        self.assertEqual([t for t, _ in ev], [15, 45])
        self.assertEqual(ev[0][1]["kind"], "warning")
        m = hm.HardwareMonitor({})
        for t, stage in ((0, "ok"), (4, "ok"), (5, "attention"), (14, "attention"), (15, "alert")):
            m.update("CUI_GAP", 30, float(t))
            self.assertEqual(m.snapshot(float(t))["stage"], stage, t)

    def test_ngoi_dung_lai_ve_0_va_dong_vien(self):
        m = hm.HardwareMonitor({})
        self.feed(m, 0, 16)
        ev = self.feed(m, 16, 6, "CHUAN", 100)
        self.assertEqual([e["kind"] for _, e in ev], ["encourage"])
        self.assertEqual(m.snapshot(21.0)["bad_hold_sec"], 0)
        self.assertEqual(self.feed(m, 22, 10), [], "đợt sai mới phải đủ 15 giây")

    def test_mat_tin_hieu_hoac_khong_nguoi_thi_dem_lai(self):
        m = hm.HardwareMonitor({})
        m.update("CUI_GAP", 30, 0.0)
        self.assertIsNone(m.update("CUI_GAP", 30, 40.0), "40 giây không có tin → không tính là ngồi sai liên tục")
        m = hm.HardwareMonitor({})
        self.feed(m, 0, 14)
        m.update("KHONG_NGUOI", 0, 14.0)
        self.assertEqual(self.feed(m, 15, 10), [])


class TestPhienHoc(_TempDB):
    def test_ket_qua_dung_4_chi_so(self):
        t = sessions.SessionTracker(45, now=0.0)
        for s in range(0, 2701):
            bad = 600 <= s < 1025
            t.add(float(s), True, 40 if bad else 90, bad, 605 <= s < 1025, ["cúi đầu"] if bad else [])
        for ts in (615, 645, 675):
            t.alert(ts, "Cúi đầu")
        r = t.summary(2700.0)
        self.assertEqual((r["elapsed_sec"], r["alerts"], r["top_error"], r["attention_sec"]),
                         (2700, 3, "Cúi đầu", 420))                  # 45 phút · 3 lần · Cúi đầu · 7 phút
        self.assertEqual(len(r["timeline"]), 46)

    def test_vang_mat_khong_tinh(self):
        t = sessions.SessionTracker(5, now=0.0)
        for s in range(60):
            t.add(float(s), False, 0, False, False)
        r = t.summary(60.0)
        self.assertEqual((r["present_sec"], r["avg_score"], r["top_error"]), (0, None, None))

    def test_luu_va_so_sanh(self):
        base = {"started": 1, "elapsed_sec": 600, "present_sec": 600}
        self.assertIsNone(sessions.save("u", {**base, "elapsed_sec": 10, "attention_sec": 0}), "bấm nhầm → bỏ")
        sessions.save("u", {**base, "attention_sec": 300})
        sessions.save("u", {**base, "attention_sec": 60})
        a, b = sessions.recent("u")
        self.assertEqual(sessions.compare(a, b), {"trend": "better", "now_pct": 10, "prev_pct": 50})
        self.assertEqual(sessions.compare(b, a)["trend"], "worse")
        self.assertIsNone(sessions.compare(a, None))
        self.assertEqual(sessions.recent("nguoi-khac"), [])

    def test_ghi_canh_bao_sai(self):
        self.assertTrue(sessions.add_false_report("u", "wrong", " Cúi   đầu ", 100))
        self.assertFalse(sessions.add_false_report("u", "la", "x"))
        self.assertFalse(sessions.add_false_report("u", "wrong", "   "))
        r = sessions.false_reports("u")
        self.assertEqual([(x["kind_name"], x["text"], x["ts"]) for x in r], [("Nhận diện sai", "Cúi đầu", 100.0)])


class TestNhacNghi(unittest.TestCase):
    def test_con_ngoi_thi_nhac_moi_phut_toi_da_5(self):
        b = sessions.BreakCheck(0.0)
        out = [(s, r) for s in range(1, 400) if (r := b.tick(float(s), float(s), float(s)))]
        self.assertEqual(out[:6], [(1, "remind"), (61, "remind"), (121, "remind"), (181, "remind"),
                                   (241, "remind"), (301, "stop")])

    def test_da_dung_day_thi_thoi(self):
        b = sessions.BreakCheck(100.0)
        out = [r for s in range(101, 115) if (r := b.tick(float(s), 99.0, float(s)))]
        self.assertEqual(out[0], "gone")
        self.assertNotIn("remind", out)

    def test_khong_co_so_lieu(self):
        b = sessions.BreakCheck(100.0)
        self.assertIsNone(b.tick(110.0, 0.0, 0.0))
        self.assertEqual(b.tick(126.0, 0.0, 0.0), "unknown")


class TestHaiCheDoTrenServer(_TempDB):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(cs, "DEVICE_TOKEN", "token-test-123")
        p.start()
        self.addCleanup(p.stop)
        with cs.lock:
            cs.devices.pop("mode-test", None)
        cs._fails_ip.clear()
        cs._fails_dev.clear()
        self.c = TestClient(cs.app)
        self.c.post("/api/login", json={"machine": "mode-test", "pin": "2468", "create": True})
        self.dev = cs.devices["mode-test"]

    def mode(self, m):
        return self.c.post("/api/mode", json={"mode": m})

    def sensor(self, status="CUI_GAP", score=30):
        return self.c.post("/api/sensor", headers=H, json={"status": status, "score": score, "distance_cm": 8,
                                                           "ir_left": 0, "ir_right": 0}).json()

    def stats(self):
        return self.c.get("/api/stats").json()

    def sensor_at(self, secs, **kw):
        base = time.time()
        for s in range(secs + 1):
            with mock.patch.object(cs.time, "time", lambda s=s: base + s):
                self.sensor(**kw)

    def test_moi_vao_chua_chon_che_do(self):
        self.assertIsNone(self.stats()["system_mode"])
        self.assertEqual(self.mode("la").status_code, 400)

    def test_che_do_1_tach_roi_camera(self):
        self.mode("hardware")
        self.assertEqual(self.sensor()["mode"], "auto", "ESP32 tự canh")
        self.sensor_at(20)
        s = self.stats()
        self.assertFalse(s["camera_active"], "cảm biến báo sai bao lâu cũng KHÔNG mở camera")
        self.assertEqual((s["system_mode"], s["manual_mode"], s["alert"]["code"]), ("hardware", False, "CUI_GAP"))
        self.assertEqual(s["hardware"]["alerts"], 1)

    def test_che_do_2_esp32_im_lang(self):
        self.mode("software")
        self.assertEqual(self.sensor()["mode"], "manual")
        self.sensor_at(20)
        s = self.stats()
        self.assertIsNone(s["alert"], "chế độ 2: cảm biến không nhắc, camera lo")
        self.assertTrue(s["manual_mode"])

    def test_chuyen_sang_che_do_1_thi_tat_camera(self):
        self.mode("software")
        self.c.post("/api/camera/on")
        self.assertTrue(self.stats()["camera_active"])
        self.mode("hardware")
        self.assertFalse(self.stats()["camera_active"])

    def test_bat_camera_tu_sang_che_do_2(self):
        self.mode("hardware")
        self.c.post("/api/camera/on")
        self.assertEqual(self.stats()["system_mode"], "software")

    def test_het_gio_con_ngoi_thi_nhac_nghi(self):
        self.mode("hardware")
        self.c.post("/api/timer/start", json={"hours": 0, "minutes": 1})
        self.assertTrue(self.stats()["session"]["active"])
        self.sensor("CHUAN", 100)
        self.dev.session.started -= 60
        cs._timer_expired(self.dev)
        self.sensor("CHUAN", 100)                         # vẫn còn người
        cs._break_tick(self.dev)
        s = self.stats()
        self.assertIn("nghỉ giải lao", s["alert"]["text"])
        self.assertEqual(s["alert"]["kind"], "timer_alert")
        self.assertEqual(s["break_check"], {"reminders": 1})
        d = self.c.get("/api/sessions").json()
        self.assertEqual(len(d["sessions"]), 1)
        self.assertGreaterEqual(d["sessions"][0]["elapsed_sec"], 60)
        self.assertEqual(s["session"], {"active": False, "last_id": d["sessions"][0]["id"]})

    def test_het_gio_da_dung_day_thi_khong_nhac(self):
        self.mode("hardware")
        cs._timer_expired(self.dev)
        now = time.time()
        self.sensor("KHONG_NGUOI", 0)
        self.dev.observed_at = now + 9
        cs._break_tick(self.dev, now + 9)
        self.assertIsNone(self.stats()["break_check"])
        self.assertNotIn("giải lao", self.stats()["alert"]["text"])

    def test_bam_dung_cung_ra_ket_qua(self):
        self.mode("hardware")
        self.c.post("/api/timer/start", json={"hours": 0, "minutes": 45})
        self.dev.session.started -= 120
        self.c.post("/api/timer/stop")
        self.assertEqual(len(self.c.get("/api/sessions").json()["sessions"]), 1)
        self.assertIsNone(self.stats()["break_check"], "tự bấm dừng thì không nhắc nghỉ")

    def test_api_ghi_canh_bao_sai_va_ra_excel(self):
        self.assertTrue(self.c.post("/api/false-report", json={"kind": "unfair", "text": "Đang với lấy sách"}).json()["success"])
        self.assertFalse(self.c.post("/api/false-report", json={"kind": "x", "text": "a"}).json()["success"])
        wb = load_workbook(io.BytesIO(self.c.get("/api/reports/weekly/export").content))
        cells = [c.value for row in wb["Cảnh báo sai"].iter_rows() for c in row]
        self.assertIn("Đang với lấy sách", cells)


class TestExcelBieuDo(_TempDB):
    def test_bieu_do_khong_de_chu_va_khong_bi_cat(self):
        day = [{"day": f"2026-12-0{7 + i}" if i < 3 else f"2026-12-1{i - 3}", "minutes": m, "bad_minutes": 1 if m else 0,
                "avg_score": 80 if m else None} for i, m in enumerate((0, 0, 25, 4, 45, 0, 0))]
        st = {"week": "2026-W50", "label": "x", "posture": {"present_minutes": 74, "avg_score": 80, "bad_minutes": 3,
              "alerts": 3, "daily": day, "error_counts": {"HUNCHED_BACK": 2, "HEAD_TILT": 1}}}
        ss = [{"started": 1e9, "elapsed_sec": 2700, "attention_sec": 420, "alerts": 3, "top_error": "Cúi đầu", "avg_score": 82}]
        raw = report_excel.build_weekly_xlsx(st, "", ss, [{"ts": 1e9, "kind_name": "Nhận diện sai", "text": "=1+1"}])
        wb = load_workbook(io.BytesIO(raw))
        self.assertEqual(wb.sheetnames, ["Theo ngày", "Lỗi tư thế", "Phiên học", "Cảnh báo sai"])
        n = 0
        for ws in wb:
            self.assertIsNone(ws.freeze_panes, "dòng đóng băng làm biểu đồ bị cắt khi cuộn")
            for ch in ws._charts:
                n += 1
                self.assertFalse(ch.title.overlay, ws.title)                 # tiêu đề không đè lên cột
                if ch.legend is not None:
                    self.assertFalse(ch.legend.overlay, ws.title)
                for s in ch.series:
                    self.assertIsNotNone(s.dLbls or ch.dLbls, "đồ thị phải hiện chỉ số")
        self.assertEqual(n, 6)
        cell = [c for row in wb["Cảnh báo sai"].iter_rows() for c in row if c.value and "1+1" in str(c.value)][0]
        self.assertNotEqual(cell.data_type, "f", "chữ người dùng gõ không được thành công thức")


class TestGiaoDien(unittest.TestCase):
    def test_hai_che_do(self):
        for needle in ('id="modeBar"', 'id="modeBtnHw"', 'id="modeBtnSw"', 'id="modeAsk"', "/static/js/pgmode.js",
                       "pgOnStats(d)", "Chế độ 1 · Phần cứng", "Chế độ 2 · Phần mềm", 'id="hwView"'):
            self.assertIn(needle, HTML)
        self.assertNotIn("modeSwitcher", HTML)

    def test_da_bo_phan_gia_su_va_tuan(self):
        for gone in ("GIA SƯ", "lp-grade", "wr-week", "Viết báo cáo tuần", "Môn ưu tiên", "Tuần này chưa có dữ liệu"):
            self.assertNotIn(gone, HTML)
        self.assertIn('id="wr-xlsx"', HTML)

    def test_chu_hien_thi_la_esp32(self):
        shown = re.sub(r"<script.*?</script>|<style.*?</style>", "", HTML, flags=re.S)
        shown = re.sub(r"resetArduino", "", shown)
        self.assertNotIn("arduino", shown.lower())

    def test_phien_hoc_nam_o_tab_hen_gio(self):
        i, j = HTML.index('id="pane-timer"'), HTML.index('id="pane-settings"')
        for needle in ('id="ss-time"', 'id="ss-alerts"', 'id="ss-top"', 'id="ss-att"', 'id="ss-png"', 'id="fr-alerts"',
                       'id="timer-state"'):
            self.assertTrue(i < HTML.index(needle) < j, needle)
        self.assertIn("a.speech||", HTML)              # câu hết giờ / nhắc nghỉ do server quyết định

    def test_moi_id_trong_pgmode_deu_co_tren_trang(self):
        with open(os.path.join(ROOT, "static", "js", "pgmode.js"), encoding="utf-8") as f:
            js = f.read()
        for i in set(re.findall(r"(?:\$|sv)\('([\w-]+)'", js)):
            self.assertIn(f'id="{i}"', HTML, i)


if __name__ == "__main__":
    unittest.main()
