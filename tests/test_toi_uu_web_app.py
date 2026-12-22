"""Tối ưu tốc độ: file tĩnh nhớ lâu theo mã nội dung, trang mở không chờ thư viện ngoài, khung 3D nhẹ, logo app bo tròn. OFFLINE."""

import os
import re
import struct
import sys
import tempfile
import unittest
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("DEVICE_TOKEN", "token-test-123")
os.environ.setdefault("POSTURE_DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))

from fastapi.testclient import TestClient  # noqa: E402

import cloud_server as cs  # noqa: E402
from dashboard_html import DASHBOARD_HTML as HTML  # noqa: E402

RES = os.path.join(ROOT, "android", "app", "src", "main", "res")


def corner_alpha(path):
    """Độ trong suốt của điểm ảnh góc trên trái (PNG RGBA 8 bit, dòng đầu)."""
    with open(path, "rb") as f:
        data = f.read()
    depth, color = data[24], data[25]
    pos, idat = 8, b""
    while pos < len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        if kind == b"IDAT":
            idat += data[pos + 8:pos + 8 + n]
        pos += 12 + n
    if (depth, color) != (8, 6):
        return 255                               # không có kênh trong suốt
    return zlib.decompress(idat)[1:5][3]         # bỏ byte kiểu lọc; điểm đầu tiên không phụ thuộc điểm khác


class TestFileTinh(unittest.TestCase):
    def setUp(self):
        self.c = TestClient(cs.app)

    def test_js_trong_trang_co_ma_noi_dung_va_nho_lau(self):
        srcs = re.findall(r'src="(/static/js/[^"]+)"', cs.DASHBOARD_PAGE)
        self.assertGreaterEqual(len(srcs), 2)
        for src in srcs:
            self.assertRegex(src, r"\.js\?v=[0-9a-f]{8}$")
            r = self.c.get(src)
            self.assertEqual(r.status_code, 200)
            self.assertIn("immutable", r.headers["cache-control"])

    def test_js_khong_co_ma_thi_luon_hoi_lai(self):
        self.assertEqual(self.c.get("/static/js/wake.js").headers["cache-control"], "no-cache")
        self.assertIn("max-age=86400", self.c.get("/static/icons/icon-192.png").headers["cache-control"])


class TestTrangNhe(unittest.TestCase):
    def test_mo_trang_khong_cho_thu_vien_ngoai(self):
        head = HTML[:HTML.index("</head>")]
        self.assertNotIn("katex.min", head)                                   # tải khi mở chat
        self.assertRegex(head, r'fonts\.googleapis[^>]*media="print"')          # phông chữ không chặn trang

    def test_3d_khong_dung_lai_shader_moi_khung_hinh(self):
        # three.js r134: transparent + DoubleSide → needsUpdate mỗi khung hình
        self.assertNotRegex(HTML, r"transparent:true[^}]*side:THREE\.DoubleSide")
        self.assertIn("transparent:side !== THREE.DoubleSide", HTML)
        self.assertIn("scene.autoUpdate = false", HTML)
        self.assertIn("now - last < FRAME_MS", HTML)

    def test_dien_thoai_bo_kinh_mo(self):
        self.assertIn("*{backdrop-filter:none!important;-webkit-backdrop-filter:none!important}", HTML)

    def test_may_chu_khoi_dong_lai_thi_tu_vao_lai(self):
        sw = TestClient(cs.app).get("/sw.js").text
        self.assertIn("r.status >= 502 && r.status <= 504", sw)
        self.assertIn("setInterval(function(){fetch('/api/health'", sw)


class TestAppAndroid(unittest.TestCase):
    def test_logo_bo_tron(self):
        files = [os.path.join(RES, "drawable-nodpi", "splash.png"), os.path.join(ROOT, "static", "icons", "icon-192.png"),
                 os.path.join(ROOT, "static", "icons", "icon-512.png")]
        files += [os.path.join(RES, f"mipmap-{d}", "ic_launcher.png") for d in ("mdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi")]
        for f in files:
            self.assertEqual(corner_alpha(f), 0, f)

    def test_icon_iphone_va_maskable_van_kin_goc(self):
        for n in ("apple-touch-icon.png", "icon-maskable-512.png"):           # iOS / Android tự bo, để trong suốt sẽ bị viền đen
            self.assertEqual(corner_alpha(os.path.join(ROOT, "static", "icons", n)), 255, n)

    def test_app_khong_vang_khi_thieu_ram(self):
        with open(os.path.join(ROOT, "android/app/src/main/java/com/postureguard/ai/MainActivity.java"), encoding="utf-8") as f:
            java = f.read()
        self.assertIn("onRenderProcessGone", java)
        self.assertIn("onReceivedHttpError", java)


if __name__ == "__main__":
    unittest.main()
