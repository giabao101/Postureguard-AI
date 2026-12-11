"""
api_common.py — Endpoint dùng chung cho app_hybrid.py (local) và cloud_server.py (Render)
═══════════════════════════════════════════════════════════════════════════
Gồm: chat AI, giọng nói (Whisper, lệnh, hội thoại rảnh tay), feedback, báo cáo sức khỏe,
wearable, và SSE đẩy trạng thái realtime cho dashboard.

Module này KHÔNG import cv2/ultralytics/torch/pyserial → chạy được trên Render.
Mọi lệnh gọi Groq (chậm, chặn) đều chạy qua asyncio.to_thread để không treo event loop.

Nhiều máy (cloud): mỗi request thuộc về một "máy" (user_of(request) → mã máy). Lịch sử chat,
bộ nhớ tư thế, dữ liệu wearable đều tách riêng theo máy.
"""

import asyncio
import json
import re
import threading
import time
from typing import Callable

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

import learning
import posture_memory
import sessions
import voice_command
import wake_engine
import deeptutor_client
from groq_chatbot import assistant_provider, get_chat_response, reset_history, transcribe_audio

# ── Wearable (smartwatch đẩy dữ liệu), tách theo máy ─────────────────────────
_wearable_lock = threading.Lock()
_wearables: dict[str, dict] = {}


def update_wearable_snapshot(d: dict, user: str = "default"):
    with _wearable_lock:
        w = _wearables.setdefault(user, {"heart_rate": None, "calories": None, "spo2": None, "last_update": 0.0})
        for k in ("heart_rate", "calories", "spo2"):
            if d.get(k) is not None:
                w[k] = d[k]
        w["last_update"] = time.time()


def get_wearable_snapshot(user: str = "default") -> dict:
    with _wearable_lock:
        w = _wearables.get(user)
        if not w or time.time() - w["last_update"] > 300:
            return {}  # cũ hơn 5 phút → coi như không có
        return {k: w[k] for k in ("heart_rate", "calories", "spo2") if w[k] is not None}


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


def _in_conversation(*flags) -> bool:
    """X-Conversation: 1 (mới) hoặc X-Followup: 1 (cũ) → đang trong phiên hội thoại."""
    return any(_truthy(f) for f in flags if f is not None)


def _resolve_week(week) -> str | None:
    """"current" | "last" | "2026-W48" → mã tuần ISO; sai định dạng → None."""
    cur = learning.week_key()
    week = str(week or "current")
    if week == "current":
        return cur
    if week == "last":
        return learning.previous_week(cur)
    return week if re.fullmatch(r"\d{4}-W\d{2}", week) else None


def create_common_router(get_context: Callable[[Request], dict],
                         apply_action: Callable[[Request, str, dict], None],
                         user_of: Callable[[Request], str] = lambda req: "default",
                         dependencies=None) -> APIRouter:
    """
    get_context(req)            → dict ngữ cảnh tư thế hiện tại cho prompt AI.
    apply_action(req, a, data)  → thực thi lệnh hệ thống từ giọng nói (bật cam, hẹn giờ...).
    user_of(req)                → mã máy của request (tách lịch sử/bộ nhớ theo máy).
    dependencies                → ví dụ [Depends(yêu_cầu_đăng_nhập)] cho bản cloud.
    """
    router = APIRouter(dependencies=dependencies or [])

    def _apply(req: Request, res: dict):
        action = res.get("action")
        if action and action not in ("greeting", "chat_reply", "question", "chit_chat", "wake_only", "none",
                                     "stop_speaking", "end_conversation"):   # trình duyệt tự xử lý
            try:
                apply_action(req, action, res.get("action_data") or {})
            except Exception as e:
                print(f"[Voice] ⚠️ Không thực thi được lệnh '{action}': {e}")

    def _sid(req: Request, raw: str) -> str:
        return f"{user_of(req)}:{(raw or 'default').strip()[:64]}"

    @router.get("/api/assistant")
    async def assistant_endpoint(check: int = 0):
        """Trợ lý đang dùng: {"provider": "deeptutor"|"groq", "web_url"}; ?check=1 thử kết nối DeepTutor."""
        out = {"success": True, "provider": assistant_provider(), "web_url": deeptutor_client.web_url(),
               "voice_provider": "deeptutor" if deeptutor_client.voice_enabled() else "groq"}
        if check:
            out["deeptutor"] = await asyncio.to_thread(deeptutor_client.status)
        return out

    @router.post("/api/chat")
    async def chat_endpoint(req: Request):
        """Tin nhắn (+ tuỳ chọn 1 ảnh data URL) → DeepTutor (nếu cấu hình) / Groq; trả về bản hiển thị + bản đọc."""
        try:
            data = await req.json()
        except Exception:
            return {"success": False, "error": "Payload không hợp lệ"}
        user_msg = (data.get("message") or "").strip()
        image = data.get("image") or None
        if not user_msg and not image:
            return {"success": False, "error": "Tin nhắn trống"}
        user = user_of(req)
        reply, speech = await asyncio.to_thread(
            get_chat_response, user_msg, get_context(req),
            session_id=_sid(req, data.get("session_id")), image_data_url=image,
            memory_context=posture_memory.get_sessions_for_prompt(5, user_id=user),
            wearable=get_wearable_snapshot(user), read_math=_truthy(data.get("read_math", False)),
            user_id=user, mode=str(data.get("mode") or "auto") if data.get("mode") in ("auto", "tutor", "chat") else "auto")
        from groq_chatbot import last_turn
        return {"success": True, "reply": reply, "reply_speech": speech,
                "turn": last_turn(_sid(req, data.get("session_id")))}

    @router.post("/api/chat/reset")
    async def chat_reset_endpoint(req: Request):
        try:
            data = await req.json()
        except Exception:
            data = {}
        reset_history(_sid(req, data.get("session_id")))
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
                voice_command.process_voice_command, audio, get_context(req),
                _sid(req, "voice-handsfree"), f"voice_command.{ext}")
        except Exception as e:
            print(f"[VoiceCommand] ❌ {e}")
            return {"success": False, "error": "Không xử lý được lệnh giọng nói"}
        _apply(req, res)
        return res

    @router.post("/api/voice/turn")
    async def voice_turn_endpoint(req: Request):
        """
        Một lượt hội thoại rảnh tay kiểu Siri, gửi bằng ÂM THANH (đường dự phòng / câu ngắn).
        Header: X-Conversation: 1 (đang trong phiên hội thoại → không cần wake word;
                X-Followup: 1 là tên cũ, vẫn nhận),
                X-Skip-Wake: 1 (trình duyệt đã nghe thấy wake word cục bộ → không đòi lại),
                X-Session-Id, X-Read-Math: 1, X-Client-Timing: ms VAD phía client.
        """
        audio = await req.body()
        if not audio:
            return {"success": False, "error": "Không có dữ liệu âm thanh"}
        ext = audio_ext(req.headers.get("content-type"))
        res = await asyncio.to_thread(
            wake_engine.process_turn, audio, f"turn.{ext}", get_context(req),
            session_id=_sid(req, req.headers.get("x-session-id") or "voice-turn"),
            followup=_in_conversation(req.headers.get("x-conversation"), req.headers.get("x-followup")),
            read_math=_truthy(req.headers.get("x-read-math", "0")),
            client_vad_ms=req.headers.get("x-client-timing"),
            require_wake=not _truthy(req.headers.get("x-skip-wake", "0")),
            memory_user=user_of(req))
        _apply(req, res)
        return res

    @router.post("/api/voice/ask")
    async def voice_ask_endpoint(req: Request):
        """
        Một lượt hội thoại bằng VĂN BẢN — trình duyệt đã tự nhận dạng giọng nói (SpeechRecognition)
        nên bỏ hẳn Whisper, nhanh hơn 0,5–1,5 giây. Trả về CÙNG cấu trúc với /api/voice/turn.
        JSON: {"text", "conversation" (hoặc "followup"), "session_id", "read_math",
               "skip_wake" (mặc định true), "language", "wait_ms"}.
        """
        try:
            data = await req.json()
        except Exception:
            return {"success": False, "error": "Payload không hợp lệ"}
        text = str(data.get("text") or "").strip()
        if not text:
            return {"success": False, "error": "Mình chưa nghe rõ, bạn nói lại giúp mình nhé."}
        res = await asyncio.to_thread(
            wake_engine.process_text_turn, text, get_context(req),
            session_id=_sid(req, data.get("session_id") or "voice-turn"),
            followup=_in_conversation(data.get("conversation"), data.get("followup")),
            read_math=_truthy(data.get("read_math", False)),
            memory_user=user_of(req),
            skip_wake=_truthy(data.get("skip_wake", True)),
            language=(str(data["language"]) if data.get("language") else None),
            client_wait_ms=data.get("wait_ms"))
        _apply(req, res)
        return res

    @router.post("/api/feedback")
    async def feedback_endpoint(req: Request):
        try:
            data = await req.json()
        except Exception:
            data = {}
        # 👍/👎 gắn với CHÍNH câu trả lời (gia sư / trò chuyện / báo cáo) — trước đây gắn vào lần nhắc tư thế
        # gần nhất nên không có lần nhắc nào là báo "Chưa có log".
        user, useful = user_of(req), bool(data.get("useful"))
        try:
            await asyncio.to_thread(learning.record_feedback, user, useful, str(data.get("kind") or "chat"),
                                    str(data.get("subject") or ""), str(data.get("topic") or ""))
        except Exception as e:
            print(f"[Feedback] ⚠️ Không lưu được đánh giá: {type(e).__name__}")
            return {"success": False, "error": "Không lưu được đánh giá, thử lại sau nhé."}
        return {"success": True}

    @router.get("/api/health/report")
    async def health_report_endpoint(req: Request):
        wk = posture_memory.get_weekly_stats(days=7, user_id=user_of(req))
        if not wk.get("total_logs"):
            return {"success": False, "error": "Chưa đủ dữ liệu 7 ngày", "stats": wk, "report": ""}
        from groq_chatbot import generate_health_report
        report = await asyncio.to_thread(generate_health_report, wk)
        return {"success": True, "stats": wk, "report": report}

    # ── Gia sư: hồ sơ người học + ôn tập trắc nghiệm ──────────────────────────
    @router.get("/api/learner")
    async def learner_get(req: Request):
        prof = await asyncio.to_thread(learning.get_profile, user_of(req))
        return {"success": True, "profile": prof, "grades": learning.GRADES}

    @router.post("/api/learner")
    async def learner_set(req: Request):
        try:
            data = await req.json()
        except Exception:
            return {"success": False, "error": "Payload không hợp lệ"}
        try:
            prof = await asyncio.to_thread(learning.set_profile, user_of(req), data.get("grade"),
                                           data.get("subjects"), data.get("goals"))
        except ValueError as e:
            return {"success": False, "error": str(e)}
        return {"success": True, "profile": prof}

    @router.post("/api/tutor/quiz")
    async def tutor_quiz(req: Request):
        """{"topic", "subject", "n"} → đề trắc nghiệm theo lớp của người học (có đáp án để chấm ngay)."""
        try:
            data = await req.json()
        except Exception:
            data = {}
        from groq_chatbot import generate_quiz
        quiz = await asyncio.to_thread(generate_quiz, str(data.get("topic") or ""), user_of(req),
                                       data.get("n") or 5, str(data.get("subject") or ""))
        if not quiz:
            return {"success": False, "error": "Chưa tạo được đề, bạn thử lại hoặc đổi chủ đề nhé."}
        return {"success": True, "quiz": quiz}

    @router.post("/api/tutor/quiz/result")
    async def tutor_quiz_result(req: Request):
        """{"subject", "topic", "results": [true/false…]} → ghi nhật ký học (dùng cho báo cáo tuần)."""
        try:
            data = await req.json()
        except Exception:
            return {"success": False, "error": "Payload không hợp lệ"}
        results = [bool(x) for x in (data.get("results") or [])][:20]
        user = user_of(req)
        for ok in results:
            await asyncio.to_thread(learning.record_event, user, data.get("subject"), data.get("topic"), "quiz", ok)
        return {"success": True, "correct": sum(results), "total": len(results)}

    # ── Quan sát viên: báo cáo tuần ──────────────────────────────────────────
    @router.get("/api/reports/weekly")
    async def weekly_reports(req: Request, limit: int = 8):
        """Danh sách báo cáo tuần; tuần trước chưa có mà có số liệu → quan sát viên tự viết."""
        user = user_of(req)
        try:
            await asyncio.to_thread(learning.ensure_last_week, user)
        except Exception as e:
            print(f"[Observer] ⚠️ Không tự viết được báo cáo tuần trước: {type(e).__name__}")
        reports = await asyncio.to_thread(learning.list_reports, user, max(1, min(30, limit)))
        cur = learning.week_key()
        return {"success": True, "reports": reports, "current_week": cur, "current_label": learning.week_label(cur),
                "storage": learning.storage.backend_name()}

    @router.post("/api/reports/weekly/generate")
    async def weekly_generate(req: Request):
        """{"week": "current" | "last" | "2026-W48"} → viết (lại) báo cáo tuần đó."""
        try:
            data = await req.json()
        except Exception:
            data = {}
        week = _resolve_week(data.get("week"))
        if not week:
            return {"success": False, "error": "Tuần không hợp lệ"}
        rep = await asyncio.to_thread(learning.generate_report, user_of(req), week)
        return {"success": True, "report": rep}

    # ── Phiên học (hẹn giờ) + nhật ký cảnh báo sai ───────────────────────────
    @router.get("/api/sessions")
    async def study_sessions(req: Request):
        user = user_of(req)

        def load():
            rows = sessions.recent(user, 8)
            return {"success": True, "sessions": rows, "false_reports": sessions.false_reports(user, 20),
                    "compare": sessions.compare(rows[0], rows[1] if len(rows) > 1 else None) if rows else None}
        return await asyncio.to_thread(load)

    @router.post("/api/false-report")
    async def false_report(req: Request):
        """{"kind": "wrong" | "unfair" | "other", "text", "ts"?} — hệ thống nhận diện sai / nhắc không hợp lý."""
        try:
            data = await req.json()
            ts = float(data["ts"]) if data.get("ts") else None
            ok = await asyncio.to_thread(sessions.add_false_report, user_of(req), str(data.get("kind")),
                                         data.get("text"), ts)
        except (ValueError, TypeError, AttributeError):
            ok = False
        if not ok:
            return JSONResponse({"success": False, "error": "Thiếu nội dung"}, status_code=400)
        return {"success": True}

    @router.get("/api/reports/weekly/stats")
    async def weekly_stats(req: Request, week: str = "current"):
        """Số liệu tuần tính trực tiếp (kể cả tuần đang diễn ra) — dữ liệu cho biểu đồ trên dashboard."""
        key = _resolve_week(week)
        if not key:
            return JSONResponse({"success": False, "error": "Tuần không hợp lệ"}, status_code=400)
        stats = await asyncio.to_thread(learning.week_stats, user_of(req), key)
        return {"success": True, "stats": stats, "error_names": posture_memory.VIETNAMESE_ERROR_NAMES}

    @router.get("/api/reports/weekly/export")
    async def weekly_export(req: Request, week: str = "current"):
        """Tải file Excel báo cáo tuần: bảng theo ngày + biểu đồ, lỗi tư thế, văn bản báo cáo (nếu đã viết)."""
        key = _resolve_week(week)
        if not key:
            return JSONResponse({"success": False, "error": "Tuần không hợp lệ"}, status_code=400)
        user = user_of(req)

        def build():
            import report_excel
            stats = learning.week_stats(user, key)
            rep = next((r["report"] for r in learning.list_reports(user, 30) if r["week"] == key), "")
            return report_excel.build_weekly_xlsx(stats, rep, sessions.recent(user, 10), sessions.false_reports(user))

        data = await asyncio.to_thread(build)
        import report_excel
        return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{report_excel.filename(key)}"',
                                 "Cache-Control": "no-store"})

    @router.post("/api/wearable")
    async def wearable_push(req: Request):
        try:
            data = await req.json()
        except Exception:
            return {"success": False, "error": "Payload không hợp lệ"}
        user = user_of(req)
        update_wearable_snapshot(data, user)
        return {"success": True, "wearable": get_wearable_snapshot(user)}

    @router.get("/api/wearable")
    async def wearable_get(req: Request):
        return {"wearable": get_wearable_snapshot(user_of(req))}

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
