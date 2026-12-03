import base64
import io
from typing import Literal
import wave

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response, StreamingResponse
import httpx

from app.api.deps import get_ai_service
from app.core.config import settings
from app.schemas.transit import AssistantExplainRequest, AssistantExplainResponse
from app.services.ai_service import AiAssistantService

router = APIRouter()

GEMINI_TTS_MODEL = "gemini-2.5-flash-preview-tts"


async def _synthesize_gemini_human_wav(text: str, language: str) -> bytes | None:
    if not settings.llm_api_key:
        return None

    lang_hint = {
        "en": "Indian English",
        "hi": "natural conversational Hindi",
        "mr": "natural conversational Marathi",
    }.get(language, "Indian English")
    voice_name = {"en": "Aoede", "hi": "Kore", "mr": "Aoede"}.get(language, "Kore")

    prompt = (
        f"Speak warmly, expressively, and naturally like a helpful real human in {lang_hint}, "
        f"with gentle conversational pacing (not robotic): {text}"
    )
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_TTS_MODEL}:generateContent?key={settings.llm_api_key}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": voice_name},
                }
            },
        },
    }
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
        parts = data["candidates"][0]["content"]["parts"]
        inline = next((p["inlineData"] for p in parts if "inlineData" in p), None)
        if not inline:
            return None
        raw_audio = base64.b64decode(inline["data"])
        mime = str(inline.get("mimeType", "")).lower()
        if "wav" in mime:
            return raw_audio

        # Wrap raw 24kHz 16-bit mono linear PCM into standard WAV container
        wav_buf = io.BytesIO()
        with wave.open(wav_buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(raw_audio)
        return wav_buf.getvalue()
    except Exception:
        return None


@router.post("/assistant/explain", response_model=AssistantExplainResponse)
async def explain_journey(
    payload: AssistantExplainRequest,
    service: AiAssistantService = Depends(get_ai_service),
) -> AssistantExplainResponse:
    """Explain a verified bus journey option in clear, everyday commuter language."""
    return await service.explain_journey(payload)


@router.get("/assistant/speak")
async def speak_text(
    text: str = Query(..., min_length=1, max_length=500),
    language: Literal["en", "hi", "mr"] = Query(default="en"),
    prefer_neural_only: bool = Query(default=False),
):
    """Synthesize expressive Indian-accent speech via Gemini Human TTS or gTTS fallback."""
    wav_bytes = await _synthesize_gemini_human_wav(text, language)
    if wav_bytes is not None:
        return Response(
            content=wav_bytes,
            media_type="audio/wav",
            headers={
                "X-Voice-Engine": "gemini-human",
                "Access-Control-Expose-Headers": "X-Voice-Engine",
            },
        )

    if prefer_neural_only:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Neural Gemini TTS not configured (set LLM_API_KEY).",
        )

    try:
        from gtts import gTTS
    except ImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="gTTS is not installed yet. Run: pip install gTTS",
        ) from exc

    tld = "co.in" if language == "en" else "com"
    buf = io.BytesIO()
    tts = gTTS(text=text, lang=language, tld=tld, slow=False)
    tts.write_to_fp(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="audio/mpeg",
        headers={
            "X-Voice-Engine": "gtts-fallback",
            "Access-Control-Expose-Headers": "X-Voice-Engine",
        },
    )
