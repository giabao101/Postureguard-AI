"""
Kiểm thử tiền / hậu xử lý YOLO-pose chạy trong trình duyệt (static/js/browsercam.js) bằng Node:
letterbox (và phép ngược), RGBA → NCHW, lọc tin cậy 0,5, NMS, chọn người có khung lớn nhất, đúng 17 điểm COCO.
Chạy offline; máy không có Node thì bỏ qua.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(ROOT, "static", "js", "browsercam.js")
MODEL = os.path.join(ROOT, "static", "models", "yolo26n-pose-320.onnx")

RUNNER = r"""
import fs from 'fs';
const src = fs.readFileSync(process.argv[2], 'utf8');
const m = await import('data:text/javascript;base64,' + Buffer.from(src).toString('base64'));
const N = 6, C = 56;

// Một ứng viên trong toạ độ ảnh 320×320 (đã letterbox): khung cx, cy, w, h; điểm khớp j ở (kx + j, ky + 2j)
function cand(cx, cy, w, h, conf, kx, ky) {
  const v = [cx, cy, w, h, conf];
  for (let j = 0; j < 17; j++) v.push(kx + j, ky + 2 * j, 0.5 + j / 100);
  return v;
}
const rows = [
  cand(160, 160, 100, 200, 0.90, 120, 90),   // A: người thật
  cand(163, 162, 104, 204, 0.80, 300, 300),  // A': trùng A (IoU cao), khung to hơn chút → phải bị NMS bỏ
  cand(40, 100, 40, 60, 0.95, 20, 80),       // B: người khác, tin cậy cao nhất nhưng khung nhỏ
  cand(160, 160, 320, 320, 0.30, 0, 0),      // dưới ngưỡng 0,5 dù khung to nhất → bỏ
  cand(250, 250, 30, 30, 0.49, 0, 0),        // dưới ngưỡng
  cand(10, 10, 5, 5, NaN, 0, 0),             // NaN → bỏ
];
const chw = new Float32Array(C * N), nhw = new Float32Array(N * C), e2e = new Float32Array(N * 57);
rows.forEach((r, i) => {
  r.forEach((x, c) => { chw[c * N + i] = x; nhw[i * C + c] = x; });
  const [cx, cy, w, h] = r;
  [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, r[4], 0, ...r.slice(5)].forEach((x, c) => { e2e[i * 57 + c] = x; });
});
const W = 1280, H = 720, lb = m.letterbox(W, H);
const kp = m.decodePose(chw, [1, C, N], lb, W, H);
const lbP = m.letterbox(480, 640);
// Một điểm khớp lọt ra ngoài khung → kẹp vào mép ảnh như ultralytics
const out1 = new Float32Array(C), one = cand(160, 160, 100, 200, 0.9, 300, 70);
one[5 + 3 * 16] = 330; one[5 + 3 * 16 + 1] = 330;
one.forEach((x, c) => { out1[c] = x; });
const rgba = new Uint8ClampedArray([255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255, 51, 102, 153, 255]);
console.log(JSON.stringify({
  lb, lbP, kp,
  kpT: m.decodePose(nhw, [1, N, C], lb, W, H),
  kpE2E: m.decodePose(e2e, [1, N, 57], lb, W, H),
  none: m.decodePose(chw.map((x, i) => (Math.floor(i / N) === 4 ? 0.2 : x)), [1, C, N], lb, W, H),
  badDims: m.decodePose(chw, [1, 7, 9], lb, W, H),
  clamp: m.decodePose(out1, [1, C, 1], m.letterbox(640, 480), 640, 480),
  tensor: Array.from(m.toTensorData(rgba, 2)),
}));
"""


@unittest.skipUnless(shutil.which("node"), "cần Node để chạy browsercam.js")
class TestYoloTrinhDuyet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as d:
            runner = os.path.join(d, "runner.mjs")
            with open(runner, "w", encoding="utf-8") as f:
                f.write(RUNNER)
            p = subprocess.run(["node", runner, JS], capture_output=True, text=True, encoding="utf-8", timeout=60)
        if p.returncode != 0:
            raise AssertionError(p.stderr)
        cls.r = json.loads(p.stdout.strip().splitlines()[-1])

    def test_letterbox_giong_ultralytics(self):
        lb = self.r["lb"]                       # 1280×720 → 320×180, đệm 70 px trên/dưới
        self.assertEqual((lb["r"], lb["nw"], lb["nh"], lb["left"], lb["top"]), (0.25, 320, 180, 0, 70))
        p = self.r["lbP"]                       # điện thoại dựng đứng 480×640 → 240×320, đệm 40 px hai bên
        self.assertEqual((p["r"], p["nw"], p["nh"], p["left"], p["top"]), (0.5, 240, 320, 40, 0))

    def test_nms_chon_nguoi_khung_lon_nhat(self):
        kp = self.r["kp"]
        # Điểm của A (kx = 120, ky = 90) đổi về ảnh gốc: x = (120 + j − 0) / 0,25; y = (90 + 2j − 70) / 0,25
        self.assertEqual(kp[0], [480.0, 80.0, 0.5])
        self.assertEqual(kp[16], [(120 + 16) * 4.0, (90 + 32 - 70) * 4.0, 0.66])

    def test_dung_17_diem_x_y_conf(self):
        for key in ("kp", "kpT", "kpE2E", "clamp"):
            kp = self.r[key]
            self.assertEqual(len(kp), 17, key)
            self.assertTrue(all(len(p) == 3 for p in kp), key)

    def test_ba_kieu_dau_ra_cho_cung_ket_qua(self):
        self.assertEqual(self.r["kpT"], self.r["kp"])
        self.assertEqual(self.r["kpE2E"], self.r["kp"])

    def test_khong_ai_dat_nguong_thi_null(self):
        self.assertIsNone(self.r["none"])
        self.assertIsNone(self.r["badDims"])

    def test_diem_ngoai_khung_bi_kep(self):
        self.assertEqual(self.r["clamp"][16][:2], [640.0, 480.0])

    def test_rgba_sang_nchw_chuan_hoa(self):
        t = self.r["tensor"]                    # 2×2: đỏ, lục, lam, (51, 102, 153)
        self.assertEqual(len(t), 12)
        want = [1, 0, 0, 0.2,      # kênh R
                0, 1, 0, 0.4,      # kênh G
                0, 0, 1, 0.6]      # kênh B
        for a, b in zip(t, want):
            self.assertAlmostEqual(a, b, places=6)


class TestKhongConMediaPipe(unittest.TestCase):
    def test_browsercam_khong_dung_mediapipe_va_giu_api(self):
        src = open(JS, encoding="utf-8").read()
        self.assertIsNone(re.search(r"mediapipe|landmarker|blaze|toCoco", src, re.I))
        for name in ("init", "onStats", "start: userStart", "stop: userStop", "claim", "get running()"):
            self.assertIn(name, src)
        self.assertIn("window.PGCam = api", src)
        self.assertIn("/api/browser/pose", src)
        self.assertIn("JSON.stringify({ kp, w, h })", src)

    def test_file_model_co_san(self):
        self.assertTrue(os.path.isfile(MODEL))
        self.assertGreater(os.path.getsize(MODEL), 5_000_000)
        self.assertIn(os.path.basename(MODEL), open(JS, encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main()
