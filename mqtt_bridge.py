"""
mqtt_bridge.py — Nhận dữ liệu ESP32 qua MQTT (thay cho / song song với POST /api/sensor)
═══════════════════════════════════════════════════════════════════════════
Render không mở được cổng MQTT, nên ESP32 và server cùng nối tới một BROKER MQTT miễn phí
(vd HiveMQ Cloud Serverless — không cần thẻ, TLS cổng 8883). Server chỉ kết nối RA ngoài.

CHỦ ĐỀ (prefix mặc định "postureguard", <id> = mã máy, vd pg-demo-s5suc):
  ESP32  → <prefix>/<id>/sensor   JSON giống hệt thân POST /api/sensor, thêm "token" (= DEVICE_TOKEN)
                                  {"token","status","score","distance_cm","ir_left","ir_right","buzzer"}
  server → <prefix>/<id>/mode     "auto" | "manual"   (retain — ESP32 nối lại là biết ngay chế độ)
  server → <prefix>/<id>/cmd      {"buzz":true,"reset":true}  (không retain, chỉ gửi khi có lệnh)
  ESP32  → <prefix>/<id>/online   "1" khi nối, "0" qua Last Will khi mất điện/mất mạng (retain)

Không đặt MQTT_HOST → không làm gì (ESP32 vẫn dùng được HTTP như cũ).
Không log nội dung token; payload sai/thiếu token bị bỏ qua.
"""

import hmac
import json
import os
import re
import ssl
import time

PREFIX_DEFAULT = "postureguard"
MAX_PAYLOAD = 1024
SENSOR_KEYS = ("status", "score", "distance_cm", "ir_left", "ir_right", "buzzer")


def config_from_env(env=None) -> dict:
    env = os.environ if env is None else env
    return {
        "host": env.get("MQTT_HOST", "").strip(),
        "port": int(env.get("MQTT_PORT", "8883") or 8883),
        "user": env.get("MQTT_USER", "").strip(),
        "password": env.get("MQTT_PASS", "").strip(),
        "tls": env.get("MQTT_TLS", "1").strip() not in ("0", "false", "no"),
        "prefix": (env.get("MQTT_TOPIC_PREFIX", PREFIX_DEFAULT).strip().strip("/") or PREFIX_DEFAULT),
    }


class SensorRouter:
    """
    Phần logic thuần (không cần mạng → test offline được):
    nhận (topic, payload) → kiểm tra token → gọi handler(device_id, data) → trả các tin cần gửi lại.
    handler trả {"mode": "auto"|"manual", "buzz": bool, "reset": bool} — giống phản hồi /api/sensor.
    """

    def __init__(self, token: str, handler, prefix: str = PREFIX_DEFAULT, log=print):
        self.token = token or ""
        self.handler = handler
        self.prefix = prefix
        self.log = log
        self._last_mode: dict[str, str] = {}
        self._re = re.compile(rf"^{re.escape(prefix)}/([^/]+)/sensor$")

    @property
    def subscribe_topic(self) -> str:
        return f"{self.prefix}/+/sensor"

    def forget(self):
        """Mất kết nối broker → lần sau gửi lại chế độ (retain có thể đã bị xoá)."""
        self._last_mode.clear()

    def route(self, topic: str, payload: bytes) -> list[tuple[str, str, bool]]:
        m = self._re.match(topic or "")
        if not m or not payload or len(payload) > MAX_PAYLOAD:
            return []
        try:
            data = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            self.log(f"[MQTT] ⚠️ Bỏ qua tin không phải JSON trên {topic}")
            return []
        if not isinstance(data, dict):
            return []
        got = str(data.pop("token", ""))
        if not self.token or not hmac.compare_digest(got.encode(), self.token.encode()):
            self.log(f"[MQTT] ⛔ Sai DEVICE_TOKEN trên {topic}")
            return []
        sensor = {k: data[k] for k in SENSOR_KEYS if k in data}
        reply = self.handler(m.group(1), sensor) or {}
        did = m.group(1)
        out = []
        mode = "manual" if reply.get("mode") == "manual" else "auto"
        if self._last_mode.get(did) != mode:
            self._last_mode[did] = mode
            out.append((f"{self.prefix}/{did}/mode", mode, True))
        cmd = {k: True for k in ("buzz", "reset") if reply.get(k)}
        if cmd:
            out.append((f"{self.prefix}/{did}/cmd", json.dumps(cmd), False))
        return out


class MqttBridge:
    """Kết nối broker trong luồng nền của paho-mqtt; tự nối lại khi rớt mạng."""

    def __init__(self, cfg: dict, router: SensorRouter, log=print):
        self.cfg = cfg
        self.router = router
        self.log = log
        self.client = None
        self.connected = False
        self.last_message = 0.0

    def start(self) -> bool:
        if not self.cfg.get("host"):
            return False
        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            self.log("[MQTT] ⚠️ Chưa cài paho-mqtt — bỏ qua MQTT (pip install paho-mqtt)")
            return False
        cid = f"pg-server-{os.getpid()}-{int(time.time()) % 100000}"
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cid)
        if self.cfg.get("user"):
            c.username_pw_set(self.cfg["user"], self.cfg.get("password") or None)
        if self.cfg.get("tls"):
            c.tls_set(cert_reqs=ssl.CERT_REQUIRED)
        c.reconnect_delay_set(min_delay=1, max_delay=30)
        c.on_connect = self._on_connect
        c.on_disconnect = self._on_disconnect
        c.on_message = self._on_message
        self.client = c
        try:
            c.connect_async(self.cfg["host"], self.cfg["port"], keepalive=30)
            c.loop_start()
        except Exception as e:
            self.log(f"[MQTT] ⚠️ Không khởi động được: {e}")
            return False
        self.log(f"[MQTT] 🔌 Đang nối {self.cfg['host']}:{self.cfg['port']} (TLS {'bật' if self.cfg.get('tls') else 'tắt'})")
        return True

    def push_mode(self, device_id: str, mode: str):
        """Người dùng vừa đổi chế độ trên web → báo ESP32 ngay, không chờ tin cảm biến kế tiếp."""
        if self.client is None or not self.connected:
            return
        self.router._last_mode[device_id] = mode
        self.client.publish(f"{self.router.prefix}/{device_id}/mode", mode, qos=0, retain=True)

    def stop(self):
        if self.client is not None:
            try:
                self.client.loop_stop()
                self.client.disconnect()
            except Exception:
                pass

    # ── callback của paho (chạy trong luồng nền) ─────────────────────────────
    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if getattr(reason_code, "is_failure", False):
            self.log(f"[MQTT] ⛔ Broker từ chối: {reason_code} — kiểm tra MQTT_USER / MQTT_PASS")
            return
        self.connected = True
        self.router.forget()
        client.subscribe(self.router.subscribe_topic, qos=0)
        self.log(f"[MQTT] ✅ Đã nối, nghe {self.router.subscribe_topic}")

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        self.connected = False
        self.log(f"[MQTT] ⚠️ Mất kết nối ({reason_code}) — tự nối lại")

    def _on_message(self, client, userdata, msg):
        self.last_message = time.time()
        try:
            for topic, payload, retain in self.router.route(msg.topic, msg.payload):
                client.publish(topic, payload, qos=0, retain=retain)
        except Exception as e:
            self.log(f"[MQTT] ⚠️ Lỗi xử lý tin {msg.topic}: {e}")


def start_bridge(token: str, handler, log=print, env=None):
    """Gọi lúc server khởi động. Trả MqttBridge đang chạy, hoặc None khi không cấu hình MQTT."""
    cfg = config_from_env(env)
    if not cfg["host"]:
        return None
    bridge = MqttBridge(cfg, SensorRouter(token, handler, cfg["prefix"], log), log)
    return bridge if bridge.start() else None


__all__ = ["SensorRouter", "MqttBridge", "config_from_env", "start_bridge"]
