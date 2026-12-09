"""Kiểm thử tĩnh giao diện dashboard: thanh điều hướng gọn (nút ⚙️ + menu), giữ nguyên các id mà
JS đang dùng, mô hình 3D hologram (API cũ, giới hạn hiệu năng, không còn "mắt phát sáng").
Chạy OFFLINE, không cần trình duyệt; phần kiểm tra cú pháp JS chỉ chạy khi có node."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dashboard_html import DASHBOARD_HTML as HTML  # noqa: E402

WAKE_JS = os.path.join(ROOT, "static", "js", "wake.js")

# Id mà JS của dashboard đang gọi — phải còn đúng MỘT phần tử mỗi id (wpill/wpt của trợ lý rảnh tay đã bỏ)
KEPT_IDS = ("mathpill", "mathpt", "voice-badge", "vbadge-t", "ard-reset", "clk",
            "cpill", "cpt", "spill", "spt", "apill", "apt", "mpill", "mpt", "devpill", "devpt")


def _css_rule(selector: str) -> str:
    m = re.search(r"(?m)^" + re.escape(selector) + r"\{([^}]*)\}", HTML)
    if not m:
        raise AssertionError(f"Không tìm thấy CSS {selector}")
    return m.group(1)


def _nav_html() -> str:
    return re.search(r"<nav>(.*?)</nav>", HTML, re.S).group(1)


def _init_three() -> str:
    start = HTML.index("function initThree(")
    return HTML[start:HTML.index("/* ── GIỌNG ĐỌC CẢNH BÁO TƯ THẾ", start)]


class TestNav(unittest.TestCase):
    def test_id_cu_van_con_dung_mot_lan(self):
        for i in KEPT_IDS:
            with self.subTest(id=i):
                self.assertEqual(len(re.findall(r'\bid="' + re.escape(i) + r'"', HTML)), 1)

    def test_moi_id_js_goi_deu_ton_tai(self):
        ids = set(re.findall(r'\bid="([^"]+)"', HTML))
        used = set(re.findall(r"getElementById\(\s*'([^']+)'\s*\)", HTML))
        used |= set(re.findall(r"(?:sv|setPill|setMet|_thCard)\(\s*'([^']+)'", HTML))
        self.assertEqual(sorted(used - ids - {"chat-typing-row"}), [])   # chat-typing-row tạo động

    def test_nut_cai_dat_co_aria(self):
        m = re.search(r"<button[^>]*id=\"navMenuBtn\"[^>]*>", HTML)
        self.assertIsNotNone(m)
        tag = m.group(0)
        for attr in ('aria-label="', 'aria-expanded="false"', 'aria-haspopup="true"', 'aria-controls="navMenu"'):
            self.assertIn(attr, tag)
        self.assertIn("⚙️", HTML[m.end():m.end() + 20])
        self.assertRegex(HTML, r'<div class="nav-menu" id="navMenu" hidden>')
        self.assertNotIn("nav-dot", HTML)                      # chấm trạng thái mic rảnh tay đã bỏ cùng trợ lý

    def test_thanh_chinh_toi_da_4_muc_va_dong_ho(self):
        nav = _nav_html()
        bar = nav[nav.index('id="navBar"'):nav.index('class="nav-more"')]
        self.assertEqual(re.findall(r'id="(cpill|spill|mpill|wpill|clk)"', bar),
                         ["cpill", "spill", "mpill", "clk"])
        menu = nav[nav.index('id="navMenu"'):]
        for i in ("apill", "mathpill", "voice-badge", "ard-reset", "devpill"):
            with self.subTest(id=i):
                self.assertIn(f'id="{i}"', menu)

    def test_nav_56px_khong_cuon_ngang(self):
        nav = _css_rule("nav")
        self.assertIn("height:56px", nav)
        self.assertIn("overflow:visible", nav)
        nav_r = _css_rule(".nav-r")
        self.assertNotIn("overflow-x", nav_r)
        self.assertNotIn("max-width", nav_r)
        self.assertNotRegex(HTML, r"\.nav-r\{[^}]*overflow-x")      # kể cả trong @media
        self.assertIn("min-height:44px", _css_rule(".nav-menu .pill,.nav-menu #voice-badge,.nav-menu #ard-reset"))

    def test_menu_dong_bang_esc_va_bam_ngoai(self):
        start = HTML.index("function initNavMenu(")
        fn = HTML[start:HTML.index("\n}\n", start)]
        for needle in ("'Escape'", "!menu.contains(e.target)", "aria-expanded", "ArrowDown",
                       "matchMedia('(max-width:768px)')", "'spill', 'mpill'"):
            with self.subTest(needle=needle):
                self.assertIn(needle, fn)
        self.assertNotIn("PGWake.init(", HTML)


class TestThree(unittest.TestCase):
    def test_giu_api_cu(self):
        for needle in ('id="th-w"', "window._setPostureMetrics", "window._set3D", "function _lazyInitThree",
                       "ResizeObserver", "document.hidden", "IntersectionObserver"):
            with self.subTest(needle=needle):
                self.assertIn(needle, HTML)

    def test_khong_con_mat_phat_sang(self):
        self.assertNotIn("eyeGeo", HTML)
        self.assertNotIn("eyeMat", HTML)

    def test_hologram_giai_phau(self):
        src = _init_three()
        for needle in ("ShaderMaterial", "AdditiveBlending", "pow(1.0-abs(dot(", "TubeGeometry",  # Fresnel, sườn
                       "LatheGeometry", "mirror.scale.y = -1", "uRefl", "th-lines"):
            with self.subTest(needle=needle):
                self.assertIn(needle, src)
        for card in ("co-hd", "co-nk", "co-sh", "co-tr", "co-hp", "co-el", "co-sc"):
            with self.subTest(card=card):
                self.assertIn(f'id="{card}"', HTML)

    def test_gioi_han_hieu_nang(self):
        src = _init_three()
        self.assertIn("mobile ? 60 : 120", src)                                  # hạt sáng
        self.assertIn("Math.min(window.devicePixelRatio || 1, mobile ? 1 : 1.5)", src)
        self.assertIn("prefers-reduced-motion", src)
        for banned in ("EffectComposer", "UnrealBloom", "TextureLoader", "GLTFLoader", ".glb", ".png"):
            with self.subTest(banned=banned):
                self.assertNotIn(banned, src)

    def test_webgl_loi_co_hinh_thay_the(self):
        self.assertIn("function _threeFallback(", HTML)
        self.assertIn("s.onerror = function(){ _threeFallback(", HTML)
        self.assertIn("webglcontextlost", _init_three())

    @unittest.skipUnless(shutil.which("node"), "Không có node")
    def test_js_hop_le(self):
        scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", HTML, re.S)
        self.assertTrue(scripts)
        for i, s in enumerate(scripts):
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
                f.write(s)
            try:
                r = subprocess.run(["node", "--check", f.name], capture_output=True, text=True, timeout=30)
                self.assertEqual(r.returncode, 0, r.stderr[:500])
            finally:
                os.unlink(f.name)


class TestWakeJsHooks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(WAKE_JS, encoding="utf-8") as f:
            cls.src = f.read()

    def test_trang_thai_moi(self):
        m = re.search(r"var STATE_TEXT = \{(.*?)\};", self.src, re.S)
        states = re.findall(r"^\s*(\w+):", m.group(1), re.M)
        for st in ("off", "starting", "listening", "wake", "recording", "thinking", "speaking",
                   "followup", "offline", "error"):
            with self.subTest(st=st):
                self.assertIn(st, states)

    def test_sua_nguyen_nhan_goc(self):
        for needle in ("navigator.userActivation", "hasBeenActive",     # chờ thao tác đầu tiên
                       "var running = !!(S.ctx && S.ctx.state === 'running')",   # tick không đứng im khi ctx treo
                       "ttsStartMs", "synthStuck",                       # watchdog TTS kẹt
                       "srCooldownMs: 1300",                             # 1,2–1,5 s sau TTS
                       "priority === 'alert'"):                          # hàng đợi giọng đọc dùng chung
            with self.subTest(needle=needle):
                self.assertIn(needle, self.src)

    def test_dashboard_khong_nap_wake_js(self):
        # Trò chuyện 1-1 bằng giọng nói đã bỏ khỏi dashboard; wake.js còn trong repo nhưng không được nạp
        self.assertNotIn("/static/js/wake.js", HTML)
        self.assertNotIn("pill: 'wpill', pillText: 'wpt'", HTML)


if __name__ == "__main__":
    unittest.main()
