"""
camera_fsm.py — State machine điều khiển camera & cảnh báo
═══════════════════════════════════════════════════════════════════════════
Thay cho các cờ rời rạc cũ (camera_forced_by_arduino, timer_check_active,
good_posture_count, alert_sent_for_current_bad, bad_posture_start_time...).

Trạng thái (camera BẬT ở mọi trạng thái trừ IDLE):
  IDLE             camera tắt, Arduino giám sát
  ARDUINO_TRIGGER  cảm biến báo sai ≥ 3s → đang mở camera
  AI_CONFIRM       AI đang xác nhận: sai đủ `required_duration` → ALERT;
                   tốt đủ `good_posture_duration` → IDLE (báo động giả của cảm biến)
  ALERT            phát cảnh báo (tức thời) → COOLDOWN
  COOLDOWN         đã nhắc, chờ người dùng sửa; MỖI ĐỢT SAI CHỈ NHẮC MỘT LẦN
  GOOD_CONFIRM     người dùng đã sửa, cần tốt liên tục `good_posture_duration`
                   → IDLE (tự tắt cam) hoặc về AI_CONFIRM (chế độ thủ công / cam bật tay)
  TIMER_CHECK      hết giờ làm việc → bật cam vài giây xem còn người không

Luồng chính: IDLE → ARDUINO_TRIGGER → AI_CONFIRM → ALERT → COOLDOWN → GOOD_CONFIRM → IDLE

Quy tắc an toàn luồng:
  • Mọi thay đổi trạng thái đi qua DUY NHẤT `_go()`, có log lý do.
  • Các hàm on_*() giữ lock rất ngắn và chỉ TRẢ VỀ danh sách Action; bên gọi thực thi
    Action (mở cam, phát giọng nói, ghi SQLite...) SAU KHI đã nhả lock.

Cảnh báo theo điểm (posture_messages.WarningTracker) — KHÔNG phải trạng thái mới:
  on_frame(..., score=, metrics=) còn trả thêm Action("warning") khi điểm < 80 giữ 3 giây (một lần
  mỗi đợt) và Action("encourage") khi đã ngồi tốt lại 3 giây. Action("alert") cũ mang theo câu
  có hướng trái/phải (message); nếu đợt đó đã được "warning" nhắc rồi thì alert có quiet=True
  (bên gọi chỉ ghi nhận, không bíp / đọc lần nữa) → mỗi đợt sai chỉ nhắc MỘT lần.
  Khi có score, "tốt" để TỰ TẮT camera (AI_CONFIRM / GOOD_CONFIRM → IDLE) còn đòi điểm làm mượt
  ≥ ngưỡng cảnh báo — trạng thái và luật nhắc cũ giữ nguyên; bên gọi không truyền score → y như cũ.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from enum import Enum

from posture_messages import WarningTracker, build_message


class State(str, Enum):
    IDLE = "IDLE"
    ARDUINO_TRIGGER = "ARDUINO_TRIGGER"
    AI_CONFIRM = "AI_CONFIRM"
    ALERT = "ALERT"
    COOLDOWN = "COOLDOWN"
    GOOD_CONFIRM = "GOOD_CONFIRM"
    TIMER_CHECK = "TIMER_CHECK"


@dataclass
class Action:
    kind: str                      # camera_on | camera_off | alert | timer_alert | warning | encourage
    alerts: list = field(default_factory=list)
    reason: str = ""
    message: dict | None = None    # {"code", "text", "speech"} — câu đọc cho người dùng
    quiet: bool = False            # True: đợt này đã nhắc rồi → không bíp / đọc lại


DEFAULTS = {
    "required_duration": 15.0,     # sai liên tục bao lâu thì nhắc (trên 15 s mới cảnh báo)
    "cooldown_sec": 10.0,          # khoảng cách tối thiểu giữa hai lần nhắc
    "good_posture_duration": 3.0,  # tốt liên tục bao lâu thì coi là đã sửa
    "arduino_trigger_sec": 3.0,    # cảm biến báo sai bao lâu thì bật cam
    "sensor_bad_score": 50.0,      # điểm cảm biến dưới mức này là sai
    "timer_check_sec": 3.0,        # thời gian quan sát khi hết giờ
    "camera_retry_sec": 10.0,      # mở cam lỗi thì chờ bao lâu mới thử lại
}


class CameraFSM:
    def __init__(self, settings: dict | None = None, log=print, clock=time.time):
        self.settings = settings if settings is not None else {}
        self._log = log
        self._clock = clock
        self._lock = threading.RLock()
        self.state = State.IDLE
        self.manual = False
        self.state_since = clock()
        self.last_transition = "Khởi động"
        self.last_alert_time = float("-inf")   # chưa nhắc lần nào → không bị cooldown chặn
        self._sensor_bad_since = None
        self._bad_since = None
        self._good_since = None
        self._retry_after = 0.0
        self._timer_return = State.IDLE
        self.history: list[tuple] = []   # (thời điểm, từ, đến, lý do) — tối đa 50 mục
        self.warnings = WarningTracker(self.settings, clock=clock)
        self._camera_on_at = None
        self._mild_at = float("-inf")     # lần cuối điểm còn dưới ngưỡng cảnh báo (lỗi nhẹ)

    # ── tiện ích ──────────────────────────────────────────────────────────────
    def _cfg(self, key):
        v = self.settings.get(key)
        return float(DEFAULTS[key] if v is None else v)

    @property
    def camera_active(self) -> bool:
        return self.state != State.IDLE

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "state": self.state.value,
                "since": round(self._clock() - self.state_since, 1),
                "reason": self.last_transition,
                "manual": self.manual,
                "camera_active": self.camera_active,
            }

    # ── HÀM CHUYỂN TRẠNG THÁI DUY NHẤT ────────────────────────────────────────
    def _go(self, new: State, reason: str, now: float, actions: list):
        old = self.state
        if new == old:
            return
        self.state = new
        self.state_since = now
        self.last_transition = reason
        self.history.append((now, old.value, new.value, reason))
        del self.history[:-50]
        self._log(f"[FSM] {old.value} → {new.value}: {reason}")

        if old == State.IDLE and new != State.IDLE:
            self._camera_on_at = now
            actions.append(Action("camera_on", reason=reason))
        elif new == State.IDLE and old != State.IDLE:
            ev = self.warnings.finish(now)         # tắt cam vì đã ngồi tốt → câu động viên còn nợ
            if ev:
                actions.append(Action("encourage", reason=ev["text"], message=ev))
            self._camera_on_at = None
            actions.append(Action("camera_off", reason=reason))

        if new in (State.AI_CONFIRM, State.IDLE, State.GOOD_CONFIRM):
            self._bad_since = None
            self._good_since = None
        if new == State.IDLE:
            self._sensor_bad_since = None

    # ── sự kiện từ cảm biến Arduino ───────────────────────────────────────────
    def on_sensor(self, score: float, now: float | None = None) -> list:
        now = self._clock() if now is None else now
        actions: list = []
        with self._lock:
            if self.manual:
                self._sensor_bad_since = None
                return actions
            if score < self._cfg("sensor_bad_score"):
                if self._sensor_bad_since is None:
                    self._sensor_bad_since = now
                held = now - self._sensor_bad_since
                if (self.state == State.IDLE and held >= self._cfg("arduino_trigger_sec")
                        and now >= self._retry_after):
                    self._go(State.ARDUINO_TRIGGER,
                             f"Cảm biến báo sai tư thế {held:.1f}s (điểm {score:.0f})", now, actions)
            else:
                self._sensor_bad_since = None
        return actions

    # ── sự kiện từ camera ─────────────────────────────────────────────────────
    def on_camera_failed(self, now: float | None = None) -> list:
        now = self._clock() if now is None else now
        actions: list = []
        with self._lock:
            self._retry_after = now + self._cfg("camera_retry_sec")
            self._go(State.IDLE, "Không mở được camera", now, actions)
        return actions

    def on_frame(self, is_bad: bool, person: bool, alerts=None, reason: str = "",
                 now: float | None = None, score=None, metrics: dict | None = None) -> list:
        """
        Gọi sau mỗi khung đã phân tích. is_bad là kết quả AI đã qua hysteresis.
        score / metrics (tuỳ chọn): bật cảnh báo theo điểm + câu có hướng trái/phải.
        """
        now = self._clock() if now is None else now
        actions: list = []
        with self._lock:
            st = self.state
            if st == State.IDLE:
                return actions

            if st == State.TIMER_CHECK:
                if now - self.state_since < self._cfg("timer_check_sec"):
                    return actions
                if person:
                    actions.append(Action("timer_alert", reason="Hết giờ làm việc nhưng vẫn còn người"))
                    self._go(State.AI_CONFIRM, "Hết giờ, vẫn còn người ngồi → tiếp tục giám sát", now, actions)
                elif self._timer_return != State.IDLE:
                    self._go(State.AI_CONFIRM, "Hết giờ, không thấy người (cam đang bật tay → giữ nguyên)", now, actions)
                else:
                    self._go(State.IDLE, "Hết giờ, không còn người → tắt camera", now, actions)
                return actions

            if score is not None:                  # cảnh báo theo điểm — chạy TRƯỚC chuyển trạng thái
                ev = self.warnings.update(
                    score, metrics, alerts, person=person, manual=self.manual, now=now,
                    camera_age=None if self._camera_on_at is None else now - self._camera_on_at)
                if ev:
                    actions.append(Action(ev["kind"], alerts=ev["alerts"], reason=ev["text"], message=ev))

            if st == State.ARDUINO_TRIGGER:
                self._go(State.AI_CONFIRM, "Camera đã sẵn sàng, AI bắt đầu xác nhận", now, actions)
                st = self.state

            good_need = self._cfg("good_posture_duration")
            # Điểm (làm mượt) còn dưới ngưỡng cảnh báo → chưa coi là "đã tốt" để TỰ TẮT camera, nếu
            # không thì cam tắt sau 3 s với lỗi nhẹ (55–80) trước khi kịp nhắc. Không có score → như cũ.
            mild = score is not None and not is_bad and self.warnings.is_low
            if mild:
                self._mild_at = now

            if st == State.AI_CONFIRM:
                if is_bad:
                    self._good_since = None
                    if self._bad_since is None:
                        self._bad_since = now
                    held = now - self._bad_since
                    if (held >= self._cfg("required_duration")
                            and now - self.last_alert_time >= self._cfg("cooldown_sec")):
                        self.last_alert_time = now
                        self._go(State.ALERT, f"AI xác nhận sai tư thế {held:.1f}s: {reason}", now, actions)
                        msg = build_message(metrics, alerts, score)
                        quiet = self.warnings.episode_warned      # đợt này "warning" đã nhắc rồi
                        if not quiet and score is not None:       # bên gọi kiểu cũ (không score) giữ nguyên
                            self.warnings.mark_warned(msg, now)
                        actions.append(Action("alert", alerts=list(alerts or []), reason=reason,
                                              message=msg, quiet=quiet))
                        self._go(State.COOLDOWN, "Đã nhắc, chờ người dùng chỉnh lại", now, actions)
                else:
                    self._bad_since = None
                    if self._good_since is None or mild:
                        self._good_since = now
                    if not self.manual and now - self._good_since >= good_need:
                        self._go(State.IDLE, f"AI xác nhận tư thế tốt {good_need:.0f}s → tắt camera", now, actions)

            elif st == State.COOLDOWN:
                if not is_bad:
                    self._go(State.GOOD_CONFIRM, "Người dùng đã chỉnh tư thế", now, actions)

            elif st == State.GOOD_CONFIRM:
                if is_bad:
                    self._go(State.AI_CONFIRM, "Lại sai tư thế trước khi ổn định", now, actions)
                    self._bad_since = now
                elif not mild and now - max(self.state_since, self._mild_at) >= good_need:
                    if self.manual:
                        self._go(State.AI_CONFIRM, "Tư thế tốt ổn định, tiếp tục giám sát (thủ công)", now, actions)
                    else:
                        self._go(State.IDLE, f"Tư thế tốt ổn định {good_need:.0f}s → tắt camera", now, actions)
        return actions

    # ── sự kiện từ người dùng / hẹn giờ ───────────────────────────────────────
    def set_manual(self, on: bool, now: float | None = None) -> list:
        now = self._clock() if now is None else now
        with self._lock:
            if self.manual != bool(on):
                self.manual = bool(on)
                self._log(f"[FSM] Chế độ: {'THỦ CÔNG' if self.manual else 'TỰ ĐỘNG'}")
            self._sensor_bad_since = None
        return []

    def camera_on_request(self, now: float | None = None) -> list:
        """Bật cam bằng tay — như bản cũ: tự chuyển sang chế độ thủ công."""
        now = self._clock() if now is None else now
        actions: list = []
        with self._lock:
            self.manual = True
            if self.state == State.IDLE:
                self._go(State.AI_CONFIRM, "Người dùng bật camera", now, actions)
        return actions

    def camera_off_request(self, now: float | None = None) -> list:
        now = self._clock() if now is None else now
        actions: list = []
        with self._lock:
            self._go(State.IDLE, "Người dùng tắt camera", now, actions)
        return actions

    def on_timer_expired(self, now: float | None = None) -> list:
        now = self._clock() if now is None else now
        actions: list = []
        with self._lock:
            self._timer_return = State.AI_CONFIRM if (self.manual and self.camera_active) else State.IDLE
            # ép đi qua TIMER_CHECK kể cả khi cam đang bật
            if self.state != State.TIMER_CHECK:
                self._go(State.TIMER_CHECK, "Hết giờ làm việc → kiểm tra còn người không", now, actions)
        return actions
