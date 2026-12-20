"""
posture_algorithms.py — Thuật toán phân tích tư thế THUẦN (chỉ dùng numpy)
═══════════════════════════════════════════════════════════════════════════
Tách riêng khỏi YOLO/cv2 để kiểm thử offline (không cần webcam, không cần exp.pt).

Keypoint COCO-17 (mảng shape (17, 3): x, y, độ tin cậy), toạ độ pixel, gốc trái-trên,
trục y hướng XUỐNG:
  0:mũi 1:mắt trái 2:mắt phải 3:tai trái 4:tai phải 5:vai trái 6:vai phải
  7:khuỷu trái 8:khuỷu phải 9:cổ tay trái 10:cổ tay phải 11:hông trái 12:hông phải
"Trái/phải" là trái/phải CỦA NGƯỜI DÙNG. Giả định khung hình KHÔNG lật gương
(đúng với cv2.VideoCapture); nếu lật gương thì dấu trái/phải đảo ngược.

QUY ƯỚC DẤU DUY NHẤT cho mọi *_signed_deg:
  DƯƠNG (+) = nghiêng / lệch sang TRÁI người dùng (phía trái thấp hơn, hoặc vai dồn về trái)
  ÂM   (−) = nghiêng / lệch sang PHẢI người dùng

CHUẨN HOÁ:
  • Đơn vị độ dài = bề rộng vai (shoulder_width), có chặn dưới theo chiều dài thân để
    không "phóng đại" khi người quay nghiêng → kết quả không phụ thuộc độ phân giải,
    khoảng cách tới camera hay tiêu cự.
  • Góc đo theo trục thân người (vai↔hông) và đường vai, không theo trục màn hình →
    tự bù khi camera bị nghiêng (camera roll). Riêng độ nghiêng thân và hông đo so với
    góc nghiêng camera đã hiệu chuẩn (mặc định 0°).
  • "Ngồi quá gần" = shoulder_width / frame_height so với baseline 3 giây đầu ngồi đúng.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

VIS = 0.35  # ngưỡng độ tin cậy để coi một khớp là "nhìn thấy"

NOSE, L_EYE, R_EYE, L_EAR, R_EAR = 0, 1, 2, 3, 4
L_SH, R_SH, L_EL, R_EL, L_WR, R_WR, L_HIP, R_HIP = 5, 6, 7, 8, 9, 10, 11, 12

# Tỉ lệ "đầu cao hơn đường vai" mặc định (khoảng cách tai→đường vai / bề rộng vai)
# khi chưa hiệu chuẩn. Người ngồi thẳng nhìn trực diện thường nằm trong 0,35–0,50.
DEFAULT_HEAD_RISE = 0.42

DEFAULT_THRESHOLDS = {
    "head_tilt":        10.0,   # độ — tai-tai so với đường vai (nghiêng nhẹ cũng tính là sai)
    "hunch_angle":      25.0,   # độ — đầu lệch NGANG khỏi trục thân (→ HEAD_TILT, không phải gù)
    "slouch_drop":      0.25,   # đầu thấp hơn baseline 25% → gù
    "lying_rise":       0.12,   # tai gần ngang vai (< 0,12 bề rộng vai) → gục bàn
    "shoulder_tilt":     8.0,   # độ — đường vai so với pháp tuyến trục thân
    "trunk_lean":       10.0,   # độ — trục thân so với góc camera hiệu chuẩn
    "hip_tilt":         10.0,   # độ — đường hông so với góc camera hiệu chuẩn
    "elbow_max":       145.0,   # độ — lớn hơn → duỗi tay quá xa
    "elbow_min":        60.0,   # độ — nhỏ hơn → gập tay quá mức
    "too_close_ratio":  0.70,   # shoulder_width/frame_height khi CHƯA hiệu chuẩn
    "too_close_factor": 1.30,   # gấp 1,3 lần baseline → quá gần (khi ĐÃ hiệu chuẩn, không thấp hơn too_close_ratio)
}

# ── BẢNG TRỌNG SỐ DUY NHẤT ───────────────────────────────────────────────────
# Mỗi lỗi chỉ trừ điểm MỘT lần:
#     penalty(lỗi) = W[lỗi] × min(1, 0,6 + 0,8 × vượt)
#     vượt        = (giá_trị − ngưỡng) / ngưỡng   (≥ 0; lỗi từ model class dùng 0)
#     score       = clamp(round(100 − Σ penalty), 0, 100)
# Vừa chạm ngưỡng trừ 60% trọng số; vượt ngưỡng 50% trở lên trừ đủ 100% trọng số.
SCORE_WEIGHTS = {
    "LYING_ON_DESK":  80,
    "HUNCHED_BACK":   50,
    "HEAD_TILT":      40,
    "TRUNK_LEAN":     40,
    "SHOULDER_TILT":  30,
    "TOO_CLOSE":      30,
    "HIP_TILT":       20,
    "ARM_OVEREXTEND": 15,
    "ARM_OVERBENT":   15,
}

# Hysteresis: vào trạng thái XẤU khi score < 80 (cùng ngưỡng cảnh báo giọng nói), chỉ thoát khi
# score > 85 — trước đây 55/70 nên điểm 60–79 vẫn hiện "tốt", khung xương không đỏ
ENTER_BAD_SCORE = 80
EXIT_BAD_SCORE = 85


# ═════════════════════════════════════════════════════════════════════════════
#  HÌNH HỌC CƠ BẢN
# ═════════════════════════════════════════════════════════════════════════════
def wrap_deg(a: float) -> float:
    """Đưa góc về khoảng (−180, 180]."""
    a = (a + 180.0) % 360.0 - 180.0
    return 180.0 if a == -180.0 else a


def fold_deg(a: float) -> float:
    """Gập góc của một ĐƯỜNG THẲNG (không có hướng) về [−90, 90]."""
    a = wrap_deg(a)
    if a > 90.0:
        return a - 180.0
    if a < -90.0:
        return a + 180.0
    return a


def line_angle_deg(left_pt, right_pt) -> float:
    """
    Góc có dấu của đoạn PHẢI→TRÁI so với phương ngang ảnh, đã gập về [−90, 90].
    Dương = điểm bên trái người dùng thấp hơn (nghiêng sang trái).
    """
    dx = float(left_pt[0] - right_pt[0])
    dy = float(left_pt[1] - right_pt[1])
    return fold_deg(math.degrees(math.atan2(dy, dx)))


def torso_angle_deg(shoulder_c, hip_c) -> float:
    """
    Góc có dấu của trục thân (hông→vai) so với phương thẳng đứng của ảnh.
    Dương = vai dồn sang trái người dùng (phía +x của ảnh).
    """
    dx = float(shoulder_c[0] - hip_c[0])
    up = float(hip_c[1] - shoulder_c[1])
    return math.degrees(math.atan2(dx, up))


def angle_at(a, b, c) -> float:
    """Góc tại đỉnh b của tam giác a-b-c (độ, 0–180)."""
    ba = np.asarray(a[:2], dtype=float) - np.asarray(b[:2], dtype=float)
    bc = np.asarray(c[:2], dtype=float) - np.asarray(b[:2], dtype=float)
    denom = float(np.linalg.norm(ba) * np.linalg.norm(bc)) + 1e-9
    cos_v = float(np.clip(np.dot(ba, bc) / denom, -1.0, 1.0))
    return math.degrees(math.acos(cos_v))


def _excess(value: float, threshold: float) -> float:
    if threshold <= 0:
        return 0.0
    return max(0.0, (value - threshold) / threshold)


def compute_score(severities: dict) -> int:
    """severities: {mã_lỗi: mức_vượt ≥ 0}. Mỗi lỗi trừ đúng một lần theo SCORE_WEIGHTS."""
    total = 0.0
    for code, excess in severities.items():
        w = SCORE_WEIGHTS.get(code, 20)
        total += w * min(1.0, 0.6 + 0.8 * max(0.0, float(excess)))
    return int(max(0, min(100, round(100 - total))))


# ═════════════════════════════════════════════════════════════════════════════
#  HIỆU CHUẨN (BASELINE)
# ═════════════════════════════════════════════════════════════════════════════
# Độ lệch "tự nhiên" học được lúc hiệu chuẩn (camera đặt lệch một bên, điện thoại cầm nghiêng, dáng
# quen của người dùng). Không trừ đi thì một phía chỉ cần nghiêng ít đã báo, phía kia phải nghiêng
# rất nhiều. Chặn trần để lỡ hiệu chuẩn lúc đang hơi nghiêng cũng không "tắt" hẳn một phía.
MAX_HEAD_OFFSET_DEG = 8.0
MAX_SHOULDER_OFFSET_DEG = 6.0
MAX_LATERAL_OFFSET = 0.25
MAX_SHOULDER_LINE_DEG = 10.0     # điện thoại cầm/dựng hơi nghiêng: học tối đa 10°

# Hông: camera điện thoại / laptop đặt trên bàn thường KHÔNG thấy hông nhưng MediaPipe vẫn đoán một vị
# trí sát mép dưới (độ tin cậy thấp). Trục thân tính từ hông đoán mò lệch mỗi bên một kiểu → nghiêng
# một phía nhạy, phía kia gần như không báo. Chỉ dùng hông khi chắc chắn và nằm hẳn trong khung.
HIP_VIS = 0.6
HIP_EDGE = 1.0
# Không có hông: chiều dài thân ước lượng ≈ 1,4 × bề rộng vai (đổi độ dịch ngang của vai ra góc nghiêng)
TORSO_PER_SHOULDER = 1.4
# Lỗi kiểu "nghiêng" được phép có mặt khi hiệu chuẩn (ngưỡng thấp → camera hơi nghiêng cũng chạm ngưỡng);
# độ lệch học được vẫn bị chặn trần nên không "tắt" hẳn một phía
CALIB_TOLERATED = frozenset({"HEAD_TILT", "SHOULDER_TILT", "TRUNK_LEAN", "HIP_TILT", "ARM_OVEREXTEND", "ARM_OVERBENT"})
CALIB_MAX_TILT_DEG = 15.0


def _clamp(v: float, lim: float) -> float:
    return max(-lim, min(lim, float(v)))


@dataclass
class Baseline:
    shoulder_ratio: float | None = None   # shoulder_width / frame_height khi ngồi đúng
    head_rise: float | None = None        # độ cao đầu trên đường vai / shoulder_width
    camera_roll_deg: float = 0.0          # góc nghiêng trục thân khi ngồi đúng (≈ camera roll)
    head_tilt_deg: float = 0.0            # góc đầu–vai có dấu khi ngồi đúng (trừ đi → hai phía nhạy như nhau)
    shoulder_tilt_deg: float = 0.0        # góc vai–thân có dấu khi ngồi đúng
    head_lateral: float = 0.0             # đầu lệch ngang khỏi trục thân khi ngồi đúng (/ bề rộng vai)
    shoulder_line_deg: float = 0.0        # góc đường vai so với phương ngang ẢNH khi ngồi đúng (không thấy hông)
    shoulder_cx: float | None = None      # tâm vai theo chiều ngang / bề rộng khung khi ngồi đúng

    @property
    def calibrated(self) -> bool:
        return self.shoulder_ratio is not None


class BaselineCalibrator:
    """
    Thu mẫu trong `duration` giây liên tục khi có người và KHÔNG có lỗi nào,
    rồi lấy trung vị làm baseline. Bị ngắt (mất người / có lỗi) → thu lại từ đầu.
    """

    def __init__(self, duration: float = 3.0):
        self.duration = float(duration)
        self.baseline = Baseline()
        self._samples: list[dict] = []
        self._start: float | None = None

    @property
    def done(self) -> bool:
        return self.baseline.calibrated

    def reset(self):
        self.baseline = Baseline()
        self._samples = []
        self._start = None

    def progress(self, now: float) -> float:
        if self.done:
            return 1.0
        if self._start is None:
            return 0.0
        return min(1.0, (now - self._start) / self.duration)

    def feed(self, result: "PostureResult", now: float) -> bool:
        """Trả về True đúng lần hiệu chuẩn vừa hoàn tất."""
        if self.done:
            return False
        raw = result.raw
        tilt_big = any(abs(raw.get(k) or 0.0) > CALIB_MAX_TILT_DEG
                       for k in ("head_tilt_raw", "shoulder_line_deg", "trunk_vs_roll_deg"))
        if (not result.person_detected or tilt_big
                or any(c not in CALIB_TOLERATED for c in result.alerts)
                or raw.get("shoulder_ratio") is None or raw.get("head_rise") is None):
            self._samples = []
            self._start = None
            return False
        if self._start is None:
            self._start = now
        self._samples.append(raw)
        if now - self._start < self.duration or len(self._samples) < 5:
            return False
        rolls = [s["torso_angle_deg"] for s in self._samples if s.get("torso_angle_deg") is not None]

        def offset(key, lim):
            vals = [s[key] for s in self._samples if s.get(key) is not None]
            return _clamp(np.median(vals), lim) if len(vals) * 2 >= len(self._samples) else 0.0

        self.baseline = Baseline(
            shoulder_ratio=float(np.median([s["shoulder_ratio"] for s in self._samples])),
            head_rise=float(np.median([s["head_rise"] for s in self._samples])),
            camera_roll_deg=float(np.median(rolls)) if len(rolls) * 2 >= len(self._samples) else 0.0,
            head_tilt_deg=offset("head_tilt_raw", MAX_HEAD_OFFSET_DEG),
            shoulder_tilt_deg=offset("shoulder_tilt_raw", MAX_SHOULDER_OFFSET_DEG),
            head_lateral=offset("head_lateral", MAX_LATERAL_OFFSET),
            shoulder_line_deg=offset("shoulder_line_deg", MAX_SHOULDER_LINE_DEG),
            shoulder_cx=float(np.median([s["shoulder_cx"] for s in self._samples]))
            if all(s.get("shoulder_cx") is not None for s in self._samples) else None,
        )
        self._samples = []
        return True


# ═════════════════════════════════════════════════════════════════════════════
#  LÀM MƯỢT KEYPOINT — One-Euro filter
# ═════════════════════════════════════════════════════════════════════════════
class OneEuroFilter:
    """
    One-Euro filter (Casiez 2012) chạy vector hoá cho cả mảng toạ độ.
    Toạ độ nên được chuẩn hoá (chia cho chiều cao khung) để tham số không phụ thuộc
    độ phân giải. Đứng yên → lọc mạnh (hết rung); di chuyển nhanh → lọc nhẹ (ít trễ).
    """

    def __init__(self, min_cutoff: float = 1.0, beta: float = 1.0, d_cutoff: float = 1.0):
        self.min_cutoff = float(min_cutoff)
        self.beta = float(beta)
        self.d_cutoff = float(d_cutoff)
        self.reset()

    def reset(self):
        self._x = None
        self._dx = None
        self._t = None

    @staticmethod
    def _alpha(dt, cutoff):
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, x: np.ndarray, t: float, mask: np.ndarray | None = None) -> np.ndarray:
        x = np.asarray(x, dtype=float)
        if self._x is None:
            self._x = x.copy()
            self._dx = np.zeros_like(x)
            self._t = t
            return x.copy()
        dt = max(1e-3, t - self._t)
        dx = (x - self._x) / dt
        a_d = self._alpha(dt, self.d_cutoff)
        dx_hat = a_d * dx + (1.0 - a_d) * self._dx
        cutoff = self.min_cutoff + self.beta * np.abs(dx_hat)
        a = self._alpha(dt, cutoff)
        x_hat = a * x + (1.0 - a) * self._x
        if mask is not None:
            # Khớp không nhìn thấy: giữ nguyên trạng thái lọc, trả về giá trị thô
            m = np.broadcast_to(mask.reshape(-1, *([1] * (x.ndim - 1))), x.shape)
            x_hat = np.where(m, x_hat, x)
            self._x = np.where(m, x_hat, self._x)
            self._dx = np.where(m, dx_hat, self._dx)
        else:
            self._x = x_hat
            self._dx = dx_hat
        self._t = t
        return x_hat.copy()


class KeypointSmoother:
    """Lọc từng khớp bằng One-Euro; tự reset khi mất người > `reset_after` giây."""

    def __init__(self, reset_after: float = 1.0, min_cutoff: float = 1.0, beta: float = 1.0):
        self.reset_after = float(reset_after)
        self._filter = OneEuroFilter(min_cutoff=min_cutoff, beta=beta)
        self._last_seen: float | None = None

    def reset(self):
        self._filter.reset()
        self._last_seen = None

    def smooth(self, kp: np.ndarray, t: float, frame_h: float) -> np.ndarray:
        kp = np.asarray(kp, dtype=float).copy()
        if self._last_seen is None or (t - self._last_seen) > self.reset_after:
            self._filter.reset()
        self._last_seen = t
        scale = max(1.0, float(frame_h))
        visible = kp[:, 2] > VIS
        kp[:, :2] = self._filter(kp[:, :2] / scale, t, mask=visible) * scale
        return kp


# ═════════════════════════════════════════════════════════════════════════════
#  CHỌN NGƯỜI CHÍNH (khi khung hình có nhiều người)
# ═════════════════════════════════════════════════════════════════════════════
def select_primary_person(people: list, frame_w: float, frame_h: float):
    """
    Chọn người ngồi trước máy: người có thân trên rõ (≥ 3 trong 5 khớp mũi/tai/vai,
    bắt buộc thấy cả 2 vai hoặc mũi + 1 vai) và tâm thân trên GẦN TÂM KHUNG HÌNH NHẤT.
    Hoà khoảng cách (chênh < 5% đường chéo) → ưu tiên người to hơn (vai rộng hơn = gần hơn).
    Trả về (index, keypoints) hoặc (None, None).
    """
    cx, cy = frame_w / 2.0, frame_h / 2.0
    diag = math.hypot(frame_w, frame_h) or 1.0
    best = None
    for idx, kp in enumerate(people):
        kp = np.asarray(kp, dtype=float)
        if kp.shape[0] < 13:
            continue
        vis = kp[:, 2] > VIS
        upper = [NOSE, L_EAR, R_EAR, L_SH, R_SH]
        if sum(bool(vis[i]) for i in upper) < 3:
            continue
        if not ((vis[L_SH] and vis[R_SH]) or (vis[NOSE] and (vis[L_SH] or vis[R_SH]))):
            continue
        pts = [kp[i, :2] for i in (NOSE, L_SH, R_SH, L_HIP, R_HIP) if vis[i]]
        center = np.mean(pts, axis=0)
        dist = math.hypot(center[0] - cx, center[1] - cy) / diag
        size = float(np.linalg.norm(kp[L_SH, :2] - kp[R_SH, :2])) if (vis[L_SH] and vis[R_SH]) else 0.0
        key = (dist, -size)
        if best is None or dist < best[0][0] - 0.05 or (abs(dist - best[0][0]) <= 0.05 and size > -best[0][1]):
            best = (key, idx, kp)
    if best is None:
        return None, None
    return best[1], best[2]


# ═════════════════════════════════════════════════════════════════════════════
#  PHÂN TÍCH MỘT TƯ THẾ
# ═════════════════════════════════════════════════════════════════════════════
@dataclass
class PostureResult:
    person_detected: bool
    alerts: list = field(default_factory=list)
    reasons: list = field(default_factory=list)
    severities: dict = field(default_factory=dict)
    metrics: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict)
    score: int = 100

    @property
    def summary(self) -> str:
        if not self.person_detected:
            return "Không phát hiện người"
        return "; ".join(self.reasons) if self.reasons else "Dáng ngồi chuẩn"


def _empty_metrics() -> dict:
    return {
        "head_tilt_deg": 0.0, "neck_angle_deg": 0.0, "shoulder_tilt_deg": 0.0,
        "trunk_lean_deg": 0.0, "hip_tilt_deg": 0.0,
        "elbow_angle_l_deg": 0.0, "elbow_angle_r_deg": 0.0,
        "posture_score": 100,
        "head_tilt_signed_deg": 0.0, "shoulder_tilt_signed_deg": 0.0,
        "trunk_lean_signed_deg": 0.0, "hip_tilt_signed_deg": 0.0,
        "head_rise_ratio": 0.0, "shoulder_ratio": 0.0,
    }


def analyze_keypoints(kp, frame_w: float, frame_h: float,
                      thresholds: dict | None = None,
                      baseline: Baseline | None = None,
                      extra_alerts: dict | None = None) -> PostureResult:
    """
    Phân tích một bộ keypoint (17×3) → PostureResult.
    extra_alerts: {mã_lỗi: lý_do} từ model phân lớp (exp.pt) — gộp vào, không trừ trùng.
    """
    thr = dict(DEFAULT_THRESHOLDS)
    if thresholds:
        for k, v in thresholds.items():
            if k in thr and v is not None:
                thr[k] = float(v)
    base = baseline or Baseline()
    metrics = _empty_metrics()

    if kp is None:
        metrics["person_detected"] = False
        return PostureResult(person_detected=False, metrics=metrics)

    kp = np.asarray(kp, dtype=float)
    vis = kp[:, 2] > VIS
    xy = kp[:, :2]
    if not vis.any():
        metrics["person_detected"] = False
        return PostureResult(person_detected=False, metrics=metrics)

    severities: dict = {}
    reasons: dict = {}

    def flag(code, excess, reason):
        # mỗi mã lỗi chỉ giữ lần nặng nhất
        if code not in severities or excess > severities[code]:
            severities[code] = excess
            reasons[code] = reason

    for code, reason in (extra_alerts or {}).items():
        flag(code, 0.0, reason)

    raw = {"shoulder_ratio": None, "head_rise": None, "torso_angle_deg": None,
           "head_tilt_raw": None, "shoulder_tilt_raw": None, "head_lateral": None,
           "shoulder_line_deg": None, "shoulder_cx": None, "trunk_vs_roll_deg": None}

    if not (vis[L_SH] and vis[R_SH]):
        # Không thấy rõ hai vai → không đủ cơ sở chấm hình học, chỉ giữ lỗi từ model
        metrics["person_detected"] = True
        score = compute_score(severities)
        metrics["posture_score"] = score
        res = PostureResult(True, list(severities), [reasons[c] for c in severities],
                            severities, metrics, raw, score)
        if not severities:
            res.reasons = ["Chưa thấy rõ hai vai"]
        return res

    sh_c = (xy[L_SH] + xy[R_SH]) / 2.0
    shoulder_w = float(np.linalg.norm(xy[L_SH] - xy[R_SH]))
    hips = bool(vis[L_HIP] and vis[R_HIP]
                and kp[L_HIP, 2] >= HIP_VIS and kp[R_HIP, 2] >= HIP_VIS
                and max(xy[L_HIP, 1], xy[R_HIP, 1]) < HIP_EDGE * max(frame_h, 1.0))
    hip_c = (xy[L_HIP] + xy[R_HIP]) / 2.0 if hips else None
    torso_len = float(np.linalg.norm(sh_c - hip_c)) if hips else 0.0

    # Đơn vị chuẩn hoá: bề rộng vai, chặn dưới 0,6×thân để không phóng đại khi quay nghiêng
    unit = max(shoulder_w, 0.6 * torso_len, 1e-3 * max(frame_h, 1.0))

    shoulder_line = line_angle_deg(xy[L_SH], xy[R_SH])
    raw["shoulder_line_deg"] = shoulder_line
    raw["shoulder_cx"] = float(sh_c[0]) / max(float(frame_w), 1.0)
    roll = float(base.camera_roll_deg)

    # ── D. Nghiêng thân ──────────────────────────────────────────────────────
    #   Thấy hông: trục hông→vai so với góc camera hiệu chuẩn.
    #   Không thấy hông: trung bình của (1) đường vai xoay bao nhiêu so với lúc hiệu chuẩn và
    #   (2) tâm vai dịch ngang bao nhiêu (đổi ra góc với thân dài 1,4 × vai). Cả hai đo y hệt nhau cho
    #   hai phía → nghiêng trái / phải nhạy như nhau. Dương = sang TRÁI người dùng.
    torso_raw = torso_angle_deg(sh_c, hip_c) if hips else None
    raw["torso_angle_deg"] = torso_raw
    if torso_raw is not None:
        trunk_signed = wrap_deg(torso_raw - roll)
        torso_ref = torso_raw
        sh_raw = fold_deg(shoulder_line - torso_ref)
        raw["shoulder_tilt_raw"] = sh_raw
        sh_signed = sh_raw - base.shoulder_tilt_deg
    else:
        line_dev = fold_deg(shoulder_line - base.shoulder_line_deg)
        # Chỉ dùng độ xoay đường vai: không đổi khi người ngồi dịch ngang trong khung. Trước đây cộng thêm
        # "tâm vai dịch ngang so với lúc hiệu chuẩn" → dịch ghế sang bên (ngồi vẫn thẳng) bị báo nghiêng người +
        # lệch vai ngược chiều + lệch đầu (edge.log 20/12: thân 17–19° phải, vai trái 13–22°, đầu 28–45°).
        # Không thấy hông thì không tách được nghiêng thân với lệch vai → gộp vào nghiêng người.
        trunk_signed, sh_signed = line_dev, 0.0
        if base.shoulder_cx is not None and base.shoulder_ratio:
            shift = (float(sh_c[0]) - base.shoulder_cx * frame_w) / (base.shoulder_ratio * frame_h)
            metrics["shoulder_shift_ratio"] = round(shift, 3)   # chỉ để xem, không tính lỗi
        torso_ref = roll + trunk_signed
    raw["trunk_vs_roll_deg"] = trunk_signed
    up = np.array([math.sin(math.radians(torso_ref)), -math.cos(math.radians(torso_ref))])

    metrics["trunk_lean_signed_deg"] = round(trunk_signed, 1)
    metrics["trunk_lean_deg"] = round(abs(trunk_signed), 1)
    if abs(trunk_signed) > thr["trunk_lean"]:
        side = "trái" if trunk_signed > 0 else "phải"
        flag("TRUNK_LEAN", _excess(abs(trunk_signed), thr["trunk_lean"]),
             f"Thân người nghiêng sang {side} {abs(trunk_signed):.0f}°")

    # ── C. Lệch vai (so với pháp tuyến trục thân) ────────────────────────────
    metrics["shoulder_tilt_signed_deg"] = round(sh_signed, 1)
    metrics["shoulder_tilt_deg"] = round(abs(sh_signed), 1)
    if abs(sh_signed) > thr["shoulder_tilt"]:
        side = "trái" if sh_signed > 0 else "phải"
        flag("SHOULDER_TILT", _excess(abs(sh_signed), thr["shoulder_tilt"]),
             f"Vai {side} thấp hơn {abs(sh_signed):.0f}°")

    # ── A. Nghiêng đầu (tai–tai so với đường vai; thiếu tai thì dùng mắt) ─────
    head_line = None
    if vis[L_EAR] and vis[R_EAR]:
        head_line = line_angle_deg(xy[L_EAR], xy[R_EAR])
    elif vis[L_EYE] and vis[R_EYE]:
        head_line = line_angle_deg(xy[L_EYE], xy[R_EYE])
    if head_line is not None:
        head_raw = fold_deg(head_line - shoulder_line)
        raw["head_tilt_raw"] = head_raw
        head_signed = head_raw - base.head_tilt_deg
        metrics["head_tilt_signed_deg"] = round(head_signed, 1)
        metrics["head_tilt_deg"] = round(abs(head_signed), 1)
        if abs(head_signed) > thr["head_tilt"]:
            side = "trái" if head_signed > 0 else "phải"
            flag("HEAD_TILT", _excess(abs(head_signed), thr["head_tilt"]),
                 f"Đầu nghiêng sang {side} {abs(head_signed):.0f}°")

    # ── B. Gù lưng / gục bàn (độ cao đầu so với vai + góc cổ theo trục thân) ──
    head_pt = None
    if vis[L_EAR] and vis[R_EAR]:
        head_pt = (xy[L_EAR] + xy[R_EAR]) / 2.0
    elif vis[L_EAR] or vis[R_EAR]:
        head_pt = xy[L_EAR] if vis[L_EAR] else xy[R_EAR]
    elif vis[L_EYE] and vis[R_EYE]:
        head_pt = (xy[L_EYE] + xy[R_EYE]) / 2.0
    elif vis[NOSE]:
        head_pt = xy[NOSE]
    if head_pt is not None:
        v = head_pt - sh_c
        rise = float(np.dot(v, up)) / unit                       # dọc theo trục thân
        lateral = float(v[0] * up[1] * -1 + v[1] * up[0]) / unit  # vuông góc trục thân
        raw["head_lateral"] = lateral
        lateral -= base.head_lateral                               # bỏ độ lệch tự nhiên khi hiệu chuẩn
        rise_ref = base.head_rise if base.head_rise else DEFAULT_HEAD_RISE
        # Camera nhìn trực diện: góc cổ = đầu lệch NGANG so với độ cao đầu lúc ngồi chuẩn. Chia cho độ cao
        # HIỆN TẠI thì cúi đầu (rise nhỏ) làm góc phình to giả → báo "gù" sai; cúi/gù đã đo bằng `drop`.
        neck = math.degrees(math.atan2(abs(lateral), max(rise_ref, 1e-6)))
        raw["head_rise"] = rise
        metrics["head_rise_ratio"] = round(rise, 3)
        metrics["neck_angle_deg"] = round(neck, 1)

        drop = 1.0 - rise / rise_ref if rise_ref > 0 else 0.0
        if rise < thr["lying_rise"]:
            flag("LYING_ON_DESK", _excess(thr["lying_rise"] * 2 - rise, thr["lying_rise"]),
                 "Đầu gần như ngang vai — đang gục xuống bàn")
        elif drop > thr["slouch_drop"]:
            flag("HUNCHED_BACK", _excess(drop, thr["slouch_drop"]),
                 f"Đầu thấp hơn mức ngồi chuẩn {drop * 100:.0f}% — đang gù lưng")
        if rise >= thr["lying_rise"] and neck > thr["hunch_angle"]:
            # Đầu dồn sang một bên = lệch đầu (không phải gù lưng). Hướng: DƯƠNG = trái người dùng.
            side = "trái" if lateral > 0 else "phải"
            if "HEAD_TILT" not in severities:           # câu nhắc lấy hướng theo độ lệch ngang
                metrics["head_dir_signed_deg"] = round(neck if lateral > 0 else -neck, 1)
            flag("HEAD_TILT", _excess(neck, thr["hunch_angle"]),
                 f"Đầu lệch sang {side} khỏi trục thân {neck:.0f}°")

    # ── E. Lệch hông (so với góc camera hiệu chuẩn — hông tựa ghế, không theo thân) ─
    if hips:
        hip_signed = fold_deg(line_angle_deg(xy[L_HIP], xy[R_HIP]) - roll)
        metrics["hip_tilt_signed_deg"] = round(hip_signed, 1)
        metrics["hip_tilt_deg"] = round(abs(hip_signed), 1)
        if abs(hip_signed) > thr["hip_tilt"]:
            side = "trái" if hip_signed > 0 else "phải"
            flag("HIP_TILT", _excess(abs(hip_signed), thr["hip_tilt"]),
                 f"Hông {side} thấp hơn {abs(hip_signed):.0f}°")

    # ── F. Khuỷu tay (cả hai tay dùng chung elbow_max / elbow_min) ────────────
    for name, (s, e, w), key in (("trái", (L_SH, L_EL, L_WR), "elbow_angle_l_deg"),
                                 ("phải", (R_SH, R_EL, R_WR), "elbow_angle_r_deg")):
        if vis[s] and vis[e] and vis[w]:
            ang = angle_at(xy[s], xy[e], xy[w])
            metrics[key] = round(ang, 1)
            if ang > thr["elbow_max"]:
                flag("ARM_OVEREXTEND", _excess(ang, thr["elbow_max"]),
                     f"Tay {name} duỗi quá xa ({ang:.0f}°)")
            elif ang < thr["elbow_min"]:
                flag("ARM_OVERBENT", _excess(thr["elbow_min"], max(ang, 1.0)) * 0.5,
                     f"Tay {name} gập quá mức ({ang:.0f}°)")

    # ── Ngồi quá gần (bề rộng vai / chiều cao khung, so với baseline) ─────────
    ratio = shoulder_w / max(float(frame_h), 1.0)
    raw["shoulder_ratio"] = ratio
    metrics["shoulder_ratio"] = round(ratio, 3)
    # Đã hiệu chuẩn: gấp too_close_factor lần lúc ngồi chuẩn, nhưng KHÔNG thấp hơn ngưỡng tuyệt đối — lỡ hiệu
    # chuẩn lúc ngồi xa (vai nhỏ) thì ngồi bình thường cũng bị báo "quá gần" suốt phiên.
    limit = (max(base.shoulder_ratio * thr["too_close_factor"], thr["too_close_ratio"])
             if base.shoulder_ratio else thr["too_close_ratio"])
    if ratio > limit:
        flag("TOO_CLOSE", _excess(ratio, limit), "Ngồi quá gần màn hình")

    score = compute_score(severities)
    metrics["posture_score"] = score
    metrics["person_detected"] = True
    metrics["calibrated"] = base.calibrated
    order = sorted(severities, key=lambda c: -SCORE_WEIGHTS.get(c, 20))
    return PostureResult(True, order, [reasons[c] for c in order], severities, metrics, raw, score)


# ═════════════════════════════════════════════════════════════════════════════
#  HYSTERESIS — chống nhấp nháy giữa "tốt" và "xấu"
# ═════════════════════════════════════════════════════════════════════════════
class PostureHysteresis:
    def __init__(self, enter_bad: int = ENTER_BAD_SCORE, exit_bad: int = EXIT_BAD_SCORE):
        self.enter_bad = enter_bad
        self.exit_bad = exit_bad
        self.is_bad = False

    def reset(self):
        self.is_bad = False

    def update(self, score: float) -> bool:
        if not self.is_bad and score < self.enter_bad:
            self.is_bad = True
        elif self.is_bad and score > self.exit_bad:
            self.is_bad = False
        return self.is_bad


def score_label(score: int, is_bad: bool) -> str:
    if is_bad:
        return "TƯ THẾ XẤU"
    if score >= 75:
        return "TỐT"
    return "CẦN ĐIỀU CHỈNH"
