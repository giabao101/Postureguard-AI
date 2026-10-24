"""
api_common.py — Endpoint dùng chung cho app_hybrid.py (local) và cloud_server.py (Render)
═══════════════════════════════════════════════════════════════════════════
Gồm: chat AI, giọng nói (Whisper, lệnh, hội thoại rảnh tay), feedback, báo cáo sức khỏe,
wearable, và SSE đẩy trạng thái realtime cho dashboard.

Module này KHÔNG import cv2/ultralytics/torch/pyserial → chạy được trên Render.
Mọi lệnh gọi Groq (chậm, chặn) đều chạy qua asyncio.to_thread để không treo event loop.
"""

import asyncio
import json
import threading
import time
from typing import Callable

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

import posture_memory
import voice_command
import wake_engine
from groq_chatbot import get_chat_response, reset_history, transcribe_audio

# ── Wearable (smartwatch đẩy dữ liệu) ────────────────────────────────────────
_wearable_lock = threading.Lock()
_wearable = {"heart_rate": None, "calories": None, "spo2": None, "last_update": 0.0}


def update_wearable_snapshot(d: dict):
    with _wearable_lock:
        for k in ("heart_rate", "calories", "spo2"):
            if d.get(k) is not None:
                _wearable[k] = d[k]
        _wearable["last_update"] = time.time()


def get_wearable_snapshot() -> dict:
    with _wearable_lock:
        if not _wearable["last_update"] or time.time() - _wearable["last_update"] > 300:
            return {}  # cũ hơn 5 phút → coi như không có
        return {k: _wearable[k] for k in ("heart_rate", "calories", "spo2") if _wearable[k] is not None}


def audio_ext(content_type: str) -> str:
    ct = (content_type or "").lower()
    if "mp4" in ct or "m4a" in ct or "aac" in ct:
        return "mp4"
    if "wav" in ct:
        return "wav"
    if "ogg" in ct:
        return "ogg"
    return "webm"


def _truthy(v) -> bool:
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def create_common_router(get_context: Callable[[], dict],
                         apply_action: Callable[[str, dict], None]) -> APIRouter:
    """
    get_context()          → dict ngữ cảnh tư thế hiện tại cho prompt AI.
    apply_action(a, data)  → thực thi lệnh hệ thống từ giọng nói (bật cam, hẹn giờ...).
    """
    router = APIRouter()

    def _apply(res: dict):
        action = res.get("action")
        if action and action not in ("greeting", "chat_reply", "question", "chit_chat", "wake_only", "none"):
            try:
                apply_action(action, res.get("action_data") or {})
            except Exception as e:
                print(f"[Voice] ⚠️ Không thực thi được lệnh '{action}': {e}")

    @router.post("/api/chat")
    async def chat_endpoint(req: Request):
        """Tin nhắn (+ tuỳ chọn 1 ảnh data URL) → Groq; trả về bản hiển thị + bản đọc."""
        try:
            data = await req.json()
        except Exception:
            return {"success": False, "error": "Payload không hợp lệ"}
        user_msg = (data.get("message") or "").strip()
        session_id = (data.get("session_id") or "default").strip()
        image = data.get("image") or None
        if not user_msg and not image:
            return {"success": False, "error": "Tin nhắn trống"}
        read_math = _truthy(data.get("read_math", False))
        reply, speech = await asyncio.to_thread(
            get_chat_response, user_msg, get_context(),
            session_id=session_id, image_data_url=image,
            memory_context=posture_memory.get_sessions_for_prompt(5),
            wearable=get_wearable_snapshot(), read_math=read_math)
        return {"success": True, "reply": reply, "reply_speech": speech}

    @router.post("/api/chat/reset")
    async def chat_reset_endpoint(req: Request):
        try:
            data = await req.json()
        except Exception:
            data = {}
        reset_history((data.get("session_id") or "default").strip())
        return {"success": True}

    @router.post("/api/transcribe")
    async def transcribe_endpoint(req: Request):
        """Audio blob ghi âm → văn bản (Groq Whisper)."""
        audio = await req.body()
        if not audio:
            return {"success": False, "error": "Dữ liệu âm thanh trống"}
        ext = audio_ext(req.headers.get("content-type"))
        text = await asyncio.to_thread(transcribe_audio, audio, f"audio.{ext}")
        return {"success": bool(text), "text": text}

    @router.post("/api/voice/command")
    async def voice_command_endpoint(req: Request):
        """Tương thích bản cũ: audio → Whisper → lệnh hệ thống hoặc trả lời AI."""
        audio = await req.body()
        if not audio:
            return {"success": False, "error": "Không có dữ liệu âm thanh"}
        ext = audio_ext(req.headers.get("content-type"))
        try:
            res = await asyncio.to_thread(
                voice_command.process_voice_command, audio, get_context(),
                "voice-handsfree", f"voice_command.{ext}")
        except Exception as e:
            print(f"[VoiceCommand] ❌ {e}")
            return {"success": False, "error": "Không xử lý được lệnh giọng nói"}
        _apply(res)
        return res

    @router.post("/api/voice/turn")
    async def voice_turn_endpoint(req: Request):
        """
        Một lượt hội thoại rảnh tay kiểu Siri.
        Header: X-Followup: 1 (đang trong cửa sổ hỏi tiếp → không cần wake word),
                X-Session-Id, X-Read-Math: 1, X-Client-Timing: ms VAD phía client.
        """
        audio = await req.body()
        if not audio:
            return {"success": False, "error": "Không có dữ liệu âm thanh"}
        ext = audio_ext(req.headers.get("content-type"))
        res = await asyncio.to_thread(
            wake_engine.process_turn, audio, f"turn.{ext}", get_context(),
            session_id=(req.headers.get("x-session-id") or "voice-turn")[:64],
            followup=_truthy(req.headers.get("x-followup", "0")),
            read_math=_truthy(req.headers.get("x-read-math", "0")),
            client_vad_ms=req.headers.get("x-client-timing"))
        _apply(res)
        return res

    @router.post("/api/feedback")
    async def feedback_endpoint(req: Request):
        try:
            data = await req.json()
        except Exception:
            data = {}
        return {"success": posture_memory.set_feedback(bool(data.get("useful")))}

    @router.get("/api/health/report")
    async def health_report_endpoint():
        wk = posture_memory.get_weekly_stats(days=7)
        if not wk.get("total_logs"):
            return {"success": False, "error": "Chưa đủ dữ liệu 7 ngày", "stats": wk, "report": ""}
        from groq_chatbot import generate_health_report
        report = await asyncio.to_thread(generate_health_report, wk)
        return {"success": True, "stats": wk, "report": report}

    @router.post("/api/wearable")
    async def wearable_push(req: Request):
        try:
            data = await req.json()
        except Exception:
            return {"success": False, "error": "Payload không hợp lệ"}
        update_wearable_snapshot(data)
        return {"success": True, "wearable": get_wearable_snapshot()}

    @router.get("/api/wearable")
    async def wearable_get():
        return {"wearable": get_wearable_snapshot()}

    return router


# ── SSE: đẩy trạng thái thay vì để trình duyệt poll 10 lần/giây ───────────────
async def _sse_stream(request: Request, get_snapshot: Callable[[], dict],
                      interval: float = 0.25, heartbeat: float = 15.0):
    last = None
    last_sent = time.monotonic()
    yield "retry: 2000\n\n"
    while True:
        if await request.is_disconnected():
            break
        try:
            payload = json.dumps(get_snapshot(), ensure_ascii=False, separators=(",", ":"), default=str)
        except Exception as e:
            print(f"[SSE] ⚠️ {e}")
            payload = last
        now = time.monotonic()
        if payload is not None and payload != last:
            last = payload
            last_sent = now
            yield f"data: {payload}\n\n"
        elif now - last_sent > heartbeat:
            last_sent = now
            yield ": ping\n\n"
        await asyncio.sleep(interval)


def sse_response(request: Request, get_snapshot: Callable[[], dict]) -> StreamingResponse:
    """Tối đa 4 bản tin/giây, chỉ gửi khi dữ liệu đổi; ping 15s giữ kết nối qua proxy."""
    return StreamingResponse(
        _sse_stream(request, get_snapshot),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )
