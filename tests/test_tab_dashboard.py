"""Thanh tab dashboard: Giám sát (camera + mô hình 3D cạnh nhau) · Báo cáo & đồ thị · Hẹn giờ · Cài đặt."""

import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dashboard_html import DASHBOARD_HTML as HTML  # noqa: E402

TABS = ("live", "report", "timer", "settings")


def _pane(name: str) -> str:
    start = HTML.index(f'<section class="tab-pane" id="pane-{name}"')
    return HTML[start:HTML.index("</section>", start)]


class TestThanhTab(unittest.TestCase):
    def test_bon_tab_aria(self):
        bar = HTML[HTML.index('<div class="tabbar" id="tabbar" role="tablist"'):]
        bar = bar[:bar.index("</div>")]
        self.assertEqual(re.findall(r'data-tab="(\w+)"', bar), list(TABS))
        for k in TABS:
            with self.subTest(tab=k):
                self.assertIn(f'aria-controls="pane-{k}"', bar)
                self.assertIn(f'role="tabpanel" aria-labelledby="tab-{k}"', HTML)
        self.assertEqual(bar.count('aria-selected="true"'), 1)

    def test_camera_va_3d_chung_mot_tab_canh_nhau(self):
        live = _pane("live")
        pair = live[live.index('class="g2 g2-eq live-pair"'):]
        self.assertLess(pair.index('id="vf"'), pair.index('id="th-w"'))     # camera trái, 3D phải
        self.assertIn('id="vf"', live)
        self.assertIn('id="th-w"', live)
        self.assertIn(".g2-eq.live-pair{grid-template-columns:1fr 1fr}", HTML)   # vẫn cạnh nhau ở 768–1024px

    def test_moi_the_dung_tab(self):
        self.assertIn('id="wr-c1"', _pane("report"))
        self.assertIn('id="wr-xlsx"', _pane("report"))
        self.assertIn('id="timer-display"', _pane("timer"))
        self.assertIn("saveSettings()", _pane("settings"))
        for i in ("srn", "hist", "m-hd", "sn-d", "st-fr"):
            with self.subTest(id=i):
                self.assertIn(f'id="{i}"', _pane("live"))

    def test_js_chuyen_tab(self):
        for needle in ("function pgTab(", "function initTabs(", "localStorage.setItem('pg_tab'", "'ArrowRight'",
                       "'ArrowLeft'", "history.replaceState", "hashchange", "p.hidden = !on"):
            with self.subTest(needle=needle):
                self.assertIn(needle, HTML)
        ask = HTML[HTML.index("function askWeeklyReport("):]
        self.assertIn("pgTab('report'", ask[:200])                        # chip "Báo cáo tuần" mở đúng tab

    def test_thanh_tab_dinh_va_kinh_mo(self):
        css = re.search(r"\.tabbar\{([^}]*)\}", HTML).group(1)
        for needle in ("position:sticky", "backdrop-filter", "border-radius"):
            self.assertIn(needle, css)
        self.assertIn(".tab-pane[hidden]{display:none}", HTML)


if __name__ == "__main__":
    unittest.main()
