"""
arduino_cloud.py — Cầu nối Arduino Cloud ↔ Render cho cảm biến ESP32
═══════════════════════════════════════════════════════════════════════════
ESP32 chạy thư viện ArduinoIoTCloud, gửi 5 biến lên một "Thing" trên Arduino Cloud (vừa gói Free:
tối đa 5 biến/Thing):
    score (int), distance_cm (float), posture_status (String), ir_flags (int: bit0 trái, bit1 phải)
    cloud_cmd (int, ĐỌC-GHI) — lệnh từ Render xuống ESP32

Render nhận dữ liệu theo HAI đường (dùng đường nào cũng được, hoặc cả hai):
  1. WEBHOOK (đẩy): Thing → Set webhook = https://<render>/api/arduino/webhook?token=<DEVICE_TOKEN>
     Arduino gửi JSON {event_id, webhook_id, device_id, thing_id, values:[{id,name,value,updated_at,...}]}
  2. POLL (kéo): có ARDUINO_CLIENT_ID/SECRET → Render tự đọc biến mỗi 2 giây qua REST API.

Lệnh Render → ESP32 (cần ARDUINO_CLIENT_ID/SECRET): ghi biến cloud_cmd
    giá_trị = (số_thứ_tự << 3) | cờ      cờ: bit0 = chế độ thủ công, bit1 = bíp, bit2 = reset
Số thứ tự tăng mỗi lần gửi → hai lệnh "bíp" liên tiếp vẫn là hai lần đổi giá trị.

API (đã đối chiếu thư viện chính thức arduino/iot-client):
    POST https://api2.arduino.cc/iot/v1/clients/token   (form: grant_type=client_credentials, client_id,
         client_secret, audience=https://api2.arduino.cc/iot) → access_token, sống 300 giây
    GET  https://api2.arduino.cc/iot/v2/things/{thing_id}/properties
    PUT  https://api2.arduino.cc/iot/v2/things/{thing_id}/properties/{property_id}/publish  {"value": ...}

Dùng urllib (thư viện chuẩn) → không thêm phụ thuộc cho Render.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://api2.arduino.cc/iot"
TOKEN_URL = "https://api2.arduino.cc/iot/v1/clients/token"

FLAG_MANUAL, FLAG_BUZZ, FLAG_RESET = 1, 2, 4
CMD_PROP = "cloud_cmd"


def parse_thing_map(raw: str) -> dict:
    """'thingid1:phong-khach,thingid2:phong-ngu' → {thingid1: 'phong-khach', ...}."""
    out = {}
    for item in (raw or "").split(","):
        if ":" in item:
            tid, did = item.split(":", 1)
            if tid.strip() and did.strip():
                out[tid.strip()] = did.strip()
    return out


def values_to_sensor(values: list) -> tuple[dict, dict]:
    """
    Danh sách biến của Arduino (webhook: name/value; REST: name/last_value) → (cảm_biến, {tên: property_id}).
    Thiếu biến nào thì giữ mặc định.
    """
    by_name, ids = {}, {}
    for v in values or []:
        name = str(v.get("name") or v.get("variable_name") or "").strip()
        if not name:
            continue
        by_name[name] = v["value"] if "value" in v else v.get("last_value")
        if v.get("id"):
            ids[name] = v["id"]
    sensor = {}
    if "score" in by_name and by_name["score"] is not None:
        sensor["score"] = int(float(by_name["score"]))
    if "distance_cm" in by_name and by_name["distance_cm"] is not None:
        sensor["distance_cm"] = float(by_name["distance_cm"])
    if by_name.get("posture_status"):
        sensor["status"] = str(by_name["posture_status"])[:32]
    if "ir_flags" in by_name and by_name["ir_flags"] is not None:
        flags = int(float(by_name["ir_flags"]))
        sensor["ir_left"], sensor["ir_right"] = flags & 1, (flags >> 1) & 1
    return sensor, ids


def encode_cmd(seq: int, manual: bool, buzz: bool, reset: bool) -> int:
    return (seq << 3) | (FLAG_MANUAL if manual else 0) | (FLAG_BUZZ if buzz else 0) | (FLAG_RESET if reset else 0)


class ArduinoAPI:
    """Gọi REST API Arduino Cloud với token tự làm mới (sống 300 giây)."""

    def __init__(self, client_id: str, client_secret: str, organization: str = "", timeout: float = 8.0):
        self.client_id = client_id
        self.client_secret = client_secret
        self.organization = organization
        self.timeout = timeout
        self._token = None
        self._token_exp = 0.0
        self._lock = threading.Lock()

    def _get_token(self) -> str:
        with self._lock:
            if self._token and time.time() < self._token_exp - 30:
                return self._token
            body = urllib.parse.urlencode({
                "grant_type": "client_credentials", "client_id": self.client_id,
                "client_secret": self.client_secret, "audience": API,
            }).encode()
            req = urllib.request.Request(TOKEN_URL, data=body, method="POST",
                                         headers={"Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read())
            self._token = data["access_token"]
            self._token_exp = time.time() + float(data.get("expires_in", 300))
            return self._token

    def _call(self, method: str, path: str, payload=None):
        headers = {"Authorization": f"Bearer {self._get_token()}", "Accept": "application/json"}
        if self.organization:
            headers["X-Organization"] = self.organization
        data = None
        if payload is not None:
            data = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{API}{path}", data=data, method=method, headers=headers)
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            raw = r.read()
            return json.loads(raw) if raw.strip() else None

    def list_properties(self, thing_id: str) -> list:
        return self._call("GET", f"/v2/things/{urllib.parse.quote(thing_id)}/properties") or []

    def publish(self, thing_id: str, property_id: str, value):
        self._call("PUT", f"/v2/things/{urllib.parse.quote(thing_id)}/properties/"
                          f"{urllib.parse.quote(property_id)}/publish", {"value": value})


class ArduinoBridge:
    """
    Giữ ánh xạ Thing ↔ máy, ghi nhận cảm biến từ webhook/poll và gửi lệnh cloud_cmd.
    on_sensor(device_id, sensor_dict) do cloud_server cung cấp.
    get_desired(device_id) → (manual: bool, buzz: bool, reset: bool) — buzz/reset được coi là đã giao
    sau khi publish thành công (cloud_server tự xoá cờ qua ack_sent).
    """

    def __init__(self, on_sensor, get_desired=None, ack_sent=None, env=os.environ):
        self.on_sensor = on_sensor
        self.get_desired = get_desired
        self.ack_sent = ack_sent
        self.thing_map = parse_thing_map(env.get("ARDUINO_THINGS", ""))
        cid, secret = env.get("ARDUINO_CLIENT_ID", "").strip(), env.get("ARDUINO_CLIENT_SECRET", "").strip()
        self.api = ArduinoAPI(cid, secret, env.get("ARDUINO_ORGANIZATION", "").strip()) if cid and secret else None
        self.prop_ids: dict[str, dict] = {}       # thing_id → {tên biến: property_id}
        self.last_update: dict[str, str] = {}     # thing_id → updated_at mới nhất (chống trùng)
        self.seen_events: list = []
        self.sent: dict[str, tuple] = {}          # thing_id → (manual, seq) đã gửi
        self.seq: dict[str, int] = {}
        self.last_error = ""
        self._lock = threading.Lock()

    # ── ánh xạ ──
    def device_for(self, thing_id: str) -> str:
        return self.thing_map.get(thing_id) or f"thing-{thing_id[:8]}"

    def things(self) -> list:
        return list(self.thing_map)

    # ── dữ liệu vào ──
    def handle_values(self, thing_id: str, values: list, event_id: str = "") -> str | None:
        """Xử lý danh sách biến từ webhook hoặc poll. Trả về device_id nếu có cập nhật mới."""
        if not thing_id:
            return None
        with self._lock:
            if event_id:
                if event_id in self.seen_events:          # Arduino đôi khi gửi trùng webhook
                    return None
                self.seen_events = (self.seen_events + [event_id])[-200:]
            sensor, ids = values_to_sensor(values)
            if ids:
                self.prop_ids.setdefault(thing_id, {}).update(ids)
            stamps = [str(v.get("updated_at") or v.get("value_updated_at") or "") for v in values or []]
            newest = max(stamps) if stamps else ""
            if newest and newest <= self.last_update.get(thing_id, ""):
                return None                               # không có gì mới
            if newest:
                self.last_update[thing_id] = newest
        if not sensor:
            return None
        did = self.device_for(thing_id)
        self.on_sensor(did, sensor)
        return did

    def poll_once(self):
        if not self.api:
            return
        for tid in self.things():
            try:
                self.handle_values(tid, self.api.list_properties(tid))
                self.last_error = ""
            except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
                self.last_error = f"poll {tid}: {e}"

    # ── lệnh ra ──
    def push_commands_once(self):
        if not (self.api and self.get_desired):
            return
        for tid in self.things():
            did = self.device_for(tid)
            manual, buzz, reset = self.get_desired(did)
            prev = self.sent.get(tid)
            if prev is not None and prev[0] == manual and not buzz and not reset:
                continue
            pid = self.prop_ids.get(tid, {}).get(CMD_PROP)
            try:
                if not pid:
                    _, ids = values_to_sensor(self.api.list_properties(tid))
                    self.prop_ids.setdefault(tid, {}).update(ids)
                    pid = ids.get(CMD_PROP)
                if not pid:
                    self.last_error = f"Thing {tid} chưa có biến {CMD_PROP}"
                    continue
                seq = self.seq.get(tid, int(time.time()) % 100000) + 1
                self.api.publish(tid, pid, encode_cmd(seq, manual, buzz, reset))
                self.seq[tid] = seq
                self.sent[tid] = (manual, seq)
                if self.ack_sent:
                    self.ack_sent(did, buzz, reset)
            except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
                self.last_error = f"publish {tid}: {e}"

    def run_forever(self, poll_every: float = 2.0, cmd_every: float = 1.0):
        if not self.api:
            print("[Arduino Cloud] ℹ️ Chưa có ARDUINO_CLIENT_ID/SECRET → chỉ nhận dữ liệu qua webhook, "
                  "không gửi lệnh bíp/chế độ xuống ESP32.")
            return
        print(f"[Arduino Cloud] ✅ Đã bật cầu nối cho {len(self.thing_map)} Thing")
        next_poll = 0.0
        while True:
            now = time.time()
            if now >= next_poll:
                self.poll_once()
                next_poll = now + poll_every
            self.push_commands_once()
            time.sleep(cmd_every)

    def status(self) -> dict:
        return {"enabled": bool(self.thing_map), "api": bool(self.api), "things": len(self.thing_map),
                "last_error": self.last_error}
