"""
posture_messages.py — Câu cảnh báo tư thế + bộ theo dõi "điểm thấp liên tục" (thuần Python)
═══════════════════════════════════════════════════════════════════════════
Dùng chung cho PC Mini (edge_client / app_hybrid, điểm từ YOLO) và Render (browser_engine, điểm từ
MediaPipe) → cùng ngưỡng, cùng câu. Không import cv2/torch/numpy → chạy được ở mọi nơi.

build_message(metrics, alerts, score) → {"code", "text", "speech"}
  Quy ước dấu (giống posture_algorithms): *_signed_deg DƯƠNG = lệch sang TRÁI người dùng,
  ÂM = sang PHẢI. Nhiều lỗi → đọc lỗi CHÍNH + 1 lỗi phụ. Mỗi câu ≤ 18 từ.

WarningTracker.update(score, ...) → sự kiện hoặc None
  • Điểm làm mượt (trung bình trượt 1 giây) < ngưỡng (mặc định 80) HOẶC có lỗi tư thế chính (không
    tính lỗi tay) trong ≥ 60% mẫu của cửa sổ, giữ liên tục ≥ 3 giây
    → "warning" MỘT lần cho cả đợt; vẫn sai sau 30 giây → nhắc lại (repeat=True).
  • Sau ít nhất một cảnh báo, điểm ≥ ngưỡng liên tục ≥ 3 giây → "encourage" MỘT lần, kết thúc đợt.
  • Thời gian giữ tính từ mẫu THÔ đầu tiên của chuỗi điểm thấp (bộ lọc chỉ để xác nhận) → không
    bị trễ vì làm mượt; điểm dao động 78–82 làm trung bình quanh 80 nên chuỗi luôn bị cắt ngắn.
  • Không cảnh báo khi: không có người, 3 giây đầu sau khi người xuất hiện (hiệu chuẩn),
    camera vừa bật < 2 giây, chế độ thủ công (trừ khi alert_in_manual = 1). Hai mốc khởi động chỉ
    chặn việc PHÁT — thời gian giữ vẫn được tính, nên ngồi sai ngay từ đầu thì nhắc ở giây thứ 3.
"""

from __future__ import annotations

import random
import time
from collections import deque

try:                                    # ngưỡng mặc định đọc từ config / .env (không hardcode rải rác)
    from config import Config as _Cfg
except Exception:                       # pragma: no cover — chạy độc lập
    _Cfg = None


def _cfg(name: str, default: float) -> float:
    try:
        return float(getattr(_Cfg, name, default))
    except (TypeError, ValueError):
        return float(default)


# Khoá trong settings (đọc/ghi qua /api/settings như các ngưỡng khác)
WARNING_DEFAULTS = {
    "alert_score_threshold": _cfg("ALERT_SCORE_THRESHOLD", 80.0),      # điểm dưới mức này là "chưa tốt"
    # Thời gian duy trì tư thế sai liên tục: < attention_sec → tiếp tục theo dõi;
    # attention_sec … alert_hold_sec → "cần chú ý" (chỉ hiển thị, không đọc/bíp); > alert_hold_sec → cảnh báo
    "attention_sec": _cfg("ATTENTION_SEC", 5.0),
    "alert_hold_sec": _cfg("ALERT_HOLD_SEC", 15.0),                    # giữ bao lâu thì nhắc
    "good_confirm_sec": _cfg("GOOD_CONFIRM_SEC", 3.0),                 # tốt bao lâu thì động viên
    "alert_repeat_cooldown_sec": _cfg("ALERT_REPEAT_COOLDOWN_SEC", 30.0),  # vẫn sai → nhắc lại sau
    "alert_in_manual": _cfg("ALERT_IN_MANUAL", 1.0),                   # 1 = nhắc cả khi thủ công (mặc định)
    "alert_on_error": _cfg("ALERT_ON_ERROR", 1.0),                     # 1 = có lỗi tư thế chính giữ 3 s cũng nhắc
}
# Lỗi nhẹ, hay gặp khi gõ phím / chống tay → chỉ trừ điểm, KHÔNG tự kích hoạt cảnh báo giọng nói
MINOR_ALERTS = frozenset({"ARM_OVEREXTEND", "ARM_OVERBENT"})
ERROR_SHARE = 0.5             # ≥ 50% mẫu trong cửa sổ làm mượt có lỗi chính → coi là đang ngồi sai
TYPE_CHANGE_GAP_SEC = 4.0     # đổi kiểu sai (vd nghiêng phải → nghiêng trái) → nhắc câu mới, cách câu trước ≥ 4 s
SMOOTH_SEC = 1.0              # cửa sổ trung bình trượt của điểm
CALIBRATION_SEC = 3.0         # bỏ qua 3 giây đầu sau khi người xuất hiện (hiệu chuẩn)
CAMERA_WARMUP_SEC = 2.0       # bỏ qua 2 giây đầu sau khi bật camera
ABSENT_RESET_SEC = 1.0        # vắng người lâu hơn → lần quay lại tính hiệu chuẩn lại từ đầu

# ═════════════════════════════════════════════════════════════════════════════
#  CÂU NÓI
# ═════════════════════════════════════════════════════════════════════════════
# Thứ tự ưu tiên lỗi CHÍNH (giống trọng số trừ điểm của posture_algorithms.SCORE_WEIGHTS)
PRIORITY = ("LYING_ON_DESK", "HUNCHED_BACK", "TOO_CLOSE", "TRUNK_LEAN", "HEAD_TILT",
            "SHOULDER_TILT", "HIP_TILT", "ARM_OVEREXTEND", "ARM_OVERBENT")
# mã → (khoá góc có dấu | None, cụm "Bạn đang …", câu đầy đủ, lời khuyên)
_PHRASES = {
    "HEAD_TILT": ("head_tilt_signed_deg", "nghiêng đầu{dir}",
                  "Bạn đang nghiêng đầu{dir}, giữ đầu thẳng lại nhé.", "giữ đầu thẳng lại nhé"),
    "SHOULDER_TILT": ("shoulder_tilt_signed_deg", "lệch vai{dir}",
                      "Vai bạn đang lệch{dir}, cân lại hai vai nhé.", "cân lại hai vai nhé"),
    "TRUNK_LEAN": ("trunk_lean_signed_deg", "nghiêng người{dir}",
                   "Bạn đang nghiêng người{dir}, ngồi thẳng lưng nhé.", "ngồi thẳng lưng nhé"),
    "HIP_TILT": ("hip_tilt_signed_deg", "lệch hông{dir}",
                 "Hông bạn đang lệch{dir}, ngồi dồn đều hai bên nhé.", "ngồi dồn đều hai bên nhé"),
    "HUNCHED_BACK": (None, "gù lưng",
                     "Bạn đang gù lưng, ngồi thẳng lên và thả lỏng vai nhé.", "ngồi thẳng lên và thả lỏng vai nhé"),
    "TOO_CLOSE": (None, "ngồi quá gần màn hình",
                  "Bạn đang ngồi quá gần màn hình, lùi ra xa một chút nhé.", "lùi ra xa một chút nhé"),
    "LYING_ON_DESK": (None, "gục đầu trên bàn",
                      "Bạn đang gục đầu trên bàn, ngồi dậy vươn vai nhé.", "ngồi dậy vươn vai nhé"),
    "ARM_OVEREXTEND": (None, "duỗi tay quá xa",
                       "Tay bạn đang duỗi quá xa, điều chỉnh lại nhé.", "điều chỉnh lại tay nhé"),
    "ARM_OVERBENT": (None, "gập tay quá nhiều",
                     "Tay bạn đang gập quá nhiều, điều chỉnh lại nhé.", "điều chỉnh lại tay nhé"),
}
GENERIC_TEXT = "Tư thế của bạn chưa chuẩn, hãy ngồi thẳng lưng và thả lỏng vai nhé."
ENCOURAGE_TEXTS = (
    "Tư thế của bạn đang tốt, hãy duy trì như vậy nhé!",
    "Tuyệt lắm, bạn đã ngồi thẳng lại rồi, giữ vậy nhé!",
    "Ngồi đẹp rồi đấy, cứ duy trì tư thế này nhé!",
)
MIN_SIDE_DEG = 2.0            # góc nhỏ hơn → không nói trái/phải (tránh đoán sai hướng)


def side_of(signed_deg) -> str | None:
    """DƯƠNG = trái người dùng, ÂM = phải (quy ước posture_algorithms)."""
    try:
        v = float(signed_deg)
    except (TypeError, ValueError):
        return None
    if abs(v) < MIN_SIDE_DEG:
        return None
    return "trái" if v > 0 else "phải"


# Đầu lệch ngang (không nghiêng tai) → posture_algorithms ghi hướng vào head_dir_signed_deg
_DIR_OVERRIDE = {"HEAD_TILT": "head_dir_signed_deg"}


def _dir(code: str, metrics: dict) -> str:
    metrics = metrics or {}
    key = _DIR_OVERRIDE.get(code) if _DIR_OVERRIDE.get(code) in metrics else _PHRASES[code][0]
    side = side_of(metrics.get(key)) if key else None
    return f" sang {side}" if side else ""


def _speech(text: str) -> str:
    """Bản để đọc: bỏ ký tự đặc biệt, giữ dấu câu ngắt nghỉ."""
    return " ".join("".join(c for c in text if c.isalnum() or c.isspace() or c in ",.!?").split())


def _primary_codes(alerts) -> list[str]:
    known = [c for c in (alerts or []) if c in _PHRASES]
    return sorted(dict.fromkeys(known), key=PRIORITY.index)


def build_message(metrics: dict | None, alerts=None, score=None) -> dict:
    """
    Câu cảnh báo cho các mã lỗi hiện tại. code: mã lỗi chính, hoặc "GENERIC" khi điểm thấp mà
    không có mã cụ thể. Hai lỗi → "Bạn đang <lỗi chính> và <lỗi phụ>, <lời khuyên lỗi chính>."
    """
    metrics = metrics or {}
    codes = _primary_codes(alerts)
    if not codes:
        return {"code": "GENERIC", "text": GENERIC_TEXT, "speech": _speech(GENERIC_TEXT), "kind": "GENERIC"}
    main = codes[0]
    if len(codes) == 1:
        text = _PHRASES[main][2].format(dir=_dir(main, metrics))
    else:
        sub = codes[1]
        text = (f"Bạn đang {_PHRASES[main][1].format(dir=_dir(main, metrics))} và "
                f"{_PHRASES[sub][1].format(dir=_dir(sub, metrics))}, {_PHRASES[main][3]}.")
    # "kind" = kiểu sai (lỗi chính + hướng): đổi kiểu giữa đợt → nhắc câu mới
    return {"code": main, "text": text, "speech": _speech(text), "kind": main + _dir(main, metrics)}


def encourage_message(rng=random) -> dict:
    text = rng.choice(ENCOURAGE_TEXTS)
    return {"code": "GOOD", "text": text, "speech": _speech(text)}


# ═════════════════════════════════════════════════════════════════════════════
#  THEO DÕI ĐIỂM THẤP LIÊN TỤC
# ═════════════════════════════════════════════════════════════════════════════
class WarningTracker:
    """
    Không phải state machine thứ hai: chỉ đếm thời gian điểm thấp / tốt và chống lặp.
    CameraFSM gọi update() mỗi khung và biến sự kiện trả về thành Action("warning" | "encourage").
    """

    def __init__(self, settings: dict | None = None, clock=time.time, rng=random):
        self.settings = settings if settings is not None else {}
        self._clock = clock
        self._rng = rng
        self.reset()

    def _s(self, key: str) -> float:
        v = self.settings.get(key)
        try:
            return float(WARNING_DEFAULTS[key] if v is None else v)
        except (TypeError, ValueError):
            return float(WARNING_DEFAULTS[key])

    # ── trạng thái ────────────────────────────────────────────────────────────
    def reset(self):
        """Kết thúc phiên (tắt camera): quên mọi đợt sai, không còn nợ câu động viên."""
        self._samples: deque = deque()     # (t, điểm thô)
        self._low = False
        self._bad_since = None
        self._good_since = None
        self._person_since = None
        self._absent_since = None
        self._kind = None                  # kiểu sai đang thấy + từ lúc nào (phải giữ đủ 3 s)
        self._kind_since = None
        self.warned_kind = None            # kiểu sai của câu nhắc gần nhất
        self.episode_warned = False        # đợt sai hiện tại đã được nhắc
        self.pending_encourage = False     # đã nhắc ít nhất 1 lần, chờ người dùng ngồi tốt lại
        self.last_warning_at = float("-inf")
        self.last_message: dict | None = None
        self.warnings_sent = 0

    @property
    def warning_active(self) -> bool:
        return self.episode_warned

    @property
    def is_low(self) -> bool:
        """Điểm làm mượt đang dưới ngưỡng (CameraFSM chưa coi là "đã tốt" để tự tắt camera)."""
        return self._low

    def bad_held(self, now: float | None = None) -> float:
        """Số giây tư thế sai liên tục của đợt hiện tại (0 khi đang tốt). Về 0 ngay khi ngồi đúng lại."""
        if not self._low or self._bad_since is None:
            return 0.0
        now = self._clock() if now is None else now
        return max(0.0, now - self._bad_since)

    def stage(self, now: float | None = None) -> str:
        """
        "ok"        sai < attention_sec (hoặc đang tốt) → tiếp tục theo dõi
        "attention" attention_sec ≤ sai < alert_hold_sec → nhận diện trạng thái cần chú ý (không đọc / bíp)
        "alert"     sai ≥ alert_hold_sec → phát cảnh báo
        """
        held = self.bad_held(now)
        if held >= self._s("alert_hold_sec") or (self._low and self.episode_warned):
            return "alert"
        if held >= self._s("attention_sec"):
            return "attention"
        return "ok"

    def snapshot(self) -> dict:
        """Khoá MỚI cho /api/stats (không đổi khoá cũ)."""
        m = self.last_message or {}
        now = self._clock()
        return {"alert_text": m.get("text", "") if self.episode_warned else "",
                "alert_code": m.get("code", "") if self.episode_warned else "",
                "warning_active": self.episode_warned,
                "posture_stage": self.stage(now),
                "bad_hold_sec": round(self.bad_held(now), 1)}

    def _smoothed(self) -> float:
        return sum(s for _, s, _ in self._samples) / len(self._samples)

    def _error_share(self) -> float:
        return sum(1 for _, _, e in self._samples if e) / len(self._samples)

    def _run_start(self, now: float, want_low: bool, thr: float) -> float:
        """Thời điểm mẫu thô đầu tiên của chuỗi cùng phía (sai / tốt) đang kết thúc ở `now`."""
        start = now
        for t, s, e in reversed(self._samples):
            if (s < thr or e) != want_low:
                break
            start = t
        return start

    def mark_warned(self, message: dict, now: float | None = None):
        """FSM vừa nhắc bằng đường cũ (sai nặng) → coi như đợt này đã được nhắc."""
        now = self._clock() if now is None else now
        self.episode_warned = True
        self.pending_encourage = True
        self.last_warning_at = now
        self.last_message = message
        self.warned_kind = message.get("kind", message.get("code"))

    def finish(self, now: float | None = None) -> dict | None:
        """Camera sắp tắt vì người dùng đã ngồi tốt ổn định → câu động viên còn nợ (nếu có)."""
        now = self._clock() if now is None else now
        ev = None
        if self.pending_encourage and not self._low:
            ev = self._event("encourage", encourage_message(self._rng), None, [], now)
        self.reset()
        return ev

    def _event(self, kind: str, msg: dict, score, alerts, now: float, repeat: bool = False) -> dict:
        ev = {"kind": kind, "code": msg["code"], "text": msg["text"], "speech": msg["speech"],
              "score": None if score is None else int(round(score)), "alerts": list(alerts or []),
              "repeat": repeat, "ts": now}
        if kind == "warning":
            self.episode_warned = True
            self.pending_encourage = True
            self.last_warning_at = now
            self.last_message = msg
            self.warned_kind = msg.get("kind", msg["code"])
            self.warnings_sent += 1
        else:
            self.episode_warned = False
            self.pending_encourage = False
        return ev

    # ── mỗi khung ─────────────────────────────────────────────────────────────
    def update(self, score, metrics: dict | None = None, alerts=None, *, person: bool = True,
               manual: bool = False, camera_age: float | None = None, now: float | None = None) -> dict | None:
        now = self._clock() if now is None else now
        if score is None:
            return None
        if not person:
            # vắng người: không nhắc, không động viên; vắng lâu → lần quay lại phải hiệu chuẩn lại
            if self._absent_since is None:
                self._absent_since = now
            if now - self._absent_since >= ABSENT_RESET_SEC:
                self._person_since = None
            self._samples.clear()
            self._low = False
            self._bad_since = self._good_since = None
            return None
        self._absent_since = None
        if self._person_since is None:
            self._person_since = now
        if manual and self._s("alert_in_manual") < 0.5:
            self._samples.clear()
            self._low = False
            self._bad_since = self._good_since = None
            return None
        # 3 s hiệu chuẩn đầu / 2 s đầu sau khi bật cam: vẫn đếm thời gian giữ, chỉ KHÔNG phát
        warming = (now - self._person_since < CALIBRATION_SEC
                   or (camera_age is not None and camera_age < CAMERA_WARMUP_SEC))

        thr = self._s("alert_score_threshold")
        err = (self._s("alert_on_error") >= 0.5
               and any(c not in MINOR_ALERTS for c in (alerts or [])))
        self._samples.append((now, float(score), err))
        while self._samples and now - self._samples[0][0] > SMOOTH_SEC:
            self._samples.popleft()
        smooth = self._smoothed()

        bad_now = smooth < thr or self._error_share() >= ERROR_SHARE
        if bad_now:
            if not self._low:
                self._low = True
                self._bad_since = self._run_start(now, True, thr)
            self._good_since = None
        else:
            if self._low or self._good_since is None:
                self._good_since = self._run_start(now, False, thr)
            self._low = False
            self._bad_since = None
            self._kind = self._kind_since = None

        msg = None
        if self._low and bad_now:
            msg = build_message(metrics, alerts, score)
            if msg["kind"] != self._kind:
                self._kind, self._kind_since = msg["kind"], now

        if warming:
            return None
        if self._low:
            hold = self._s("alert_hold_sec")
            held = now - self._bad_since
            if held < hold or msg is None:
                return None
            if not self.episode_warned:
                return self._event("warning", msg, score, alerts, now)
            # Đổi kiểu sai giữa đợt đã cảnh báo (vd nghiêng phải → nghiêng trái), giữ kiểu mới đủ
            # attention_sec → nhắc câu mới (đợt đã quá ngưỡng cảnh báo, không bắt chờ lại từ đầu)
            if (self._kind != self.warned_kind and now - self._kind_since >= min(hold, self._s("attention_sec"))
                    and now - self.last_warning_at >= TYPE_CHANGE_GAP_SEC):
                return self._event("warning", msg, score, alerts, now)
            if now - self.last_warning_at >= self._s("alert_repeat_cooldown_sec"):
                return self._event("warning", msg, score, alerts, now, repeat=True)
            return None

        if now - self._good_since >= self._s("good_confirm_sec"):
            if self.pending_encourage:
                return self._event("encourage", encourage_message(self._rng), score, [], now)
            self.episode_warned = False          # tốt ổn định → đợt sai (nếu có) đã kết thúc
        return None
