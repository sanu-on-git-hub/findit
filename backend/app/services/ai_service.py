import json
import httpx

from app.core.config import settings
from app.schemas.transit import (
    AssistantExplainRequest,
    AssistantExplainResponse,
    BusLegOut,
    JourneyOptionOut,
    WalkLegOut,
)


def _mode_word(operator_code: str, language: str) -> str:
    op = operator_code.upper()
    if op == "METRO":
        return {"hi": "मेट्रो", "mr": "मेट्रो"}.get(language, "metro")
    if op == "MONO":
        return {"hi": "मोनोरेल", "mr": "मोनोरेल"}.get(language, "monorail")
    if op == "IR":
        return {"hi": "एक्सप्रेस ट्रेन", "mr": "एक्सप्रेस ट्रेन"}.get(language, "express train")
    if op in {"MSRTC", "STATE BUS"}:
        return {"hi": "एक्सप्रेस बस", "mr": "एक्सप्रेस बस"}.get(language, "express bus")
    if op in {"WR", "CR", "HR", "TH", "RAIL"}:
        return {"hi": "लोकल ट्रेन", "mr": "लोकल ट्रेन"}.get(language, "train")
    return {"hi": "बस", "mr": "बस"}.get(language, "bus")


class AiAssistantService:
    """Generates plain-language boarding & alighting guidance grounded strictly on verified journeys."""

    async def explain_journey(self, request: AssistantExplainRequest) -> AssistantExplainResponse:
        steps = self._build_deterministic_steps(request.journey_option, request.language)
        fallback_summary = self._build_deterministic_summary(request.journey_option, request.language)

        if settings.llm_api_key and settings.llm_provider == "gemini":
            llm_text = await self._call_gemini_grounded(request, steps)
            if llm_text:
                return AssistantExplainResponse(
                    summary=llm_text,
                    steps=steps,
                    grounded_on_tracking_source=request.journey_option.tracking_summary,
                    provider=f"gemini:{settings.llm_model}",
                )

        return AssistantExplainResponse(
            summary=fallback_summary,
            steps=steps,
            grounded_on_tracking_source=request.journey_option.tracking_summary,
            provider="deterministic-grounded",
        )

    @staticmethod
    def _build_deterministic_steps(option: JourneyOptionOut, language: str) -> list[str]:
        steps: list[str] = []
        for leg in option.legs:
            if isinstance(leg, WalkLegOut):
                if language == "hi":
                    steps.append(
                        f"{leg.from_name} से {leg.to_name} तक लगभग {leg.distance_m} मीटर ({leg.duration_min} मिनट) पैदल चलें।"
                    )
                elif language == "mr":
                    steps.append(
                        f"{leg.from_name} पासून {leg.to_name} पर्यंत सुमारे {leg.distance_m} मीटर ({leg.duration_min} मिनिटे) चालत जा."
                    )
                else:
                    steps.append(
                        f"Walk {leg.distance_m} m ({leg.duration_min} min) from {leg.from_name} to {leg.to_name}."
                    )
            elif isinstance(leg, BusLegOut):
                tag = "Live GPS" if leg.tracking_source == "live_gps" else "Scheduled"
                if language == "hi":
                    steps.append(
                        f"{leg.board_stop.name} से {leg.operator_code} बस {leg.route_number} ({leg.headsign}) पकड़ें — {leg.eta_minutes} मिनट में आएगी [{tag}]।"
                    )
                    steps.append(
                        f"{leg.stops_count} स्टॉप (~{leg.ride_duration_min} मिनट) के बाद {leg.alight_stop.name} पर उतरें।"
                    )
                elif language == "mr":
                    steps.append(
                        f"{leg.board_stop.name} येथून {leg.operator_code} बस {leg.route_number} ({leg.headsign}) पकडा — {leg.eta_minutes} मिनिटांत येईल [{tag}]."
                    )
                    steps.append(
                        f"{leg.stops_count} थांब्यांनंतर (~{leg.ride_duration_min} मिनिटे) {leg.alight_stop.name} येथे उतरा."
                    )
                else:
                    steps.append(
                        f"At {leg.board_stop.name}, catch {leg.operator_code} {leg.route_number} ({leg.headsign}) arriving in {leg.eta_minutes} min [{tag}]."
                    )
                    steps.append(
                        f"Ride {leg.stops_count} stops (~{leg.ride_duration_min} min) and get off at {leg.alight_stop.name}."
                    )
        return steps

    @staticmethod
    def _build_deterministic_summary(option: JourneyOptionOut, language: str) -> str:
        bus_legs = [leg for leg in option.legs if isinstance(leg, BusLegOut)]
        if not bus_legs:
            return f"Walk to your destination ({option.total_duration_min} min)."

        first = bus_legs[0]
        source_note = (
            "live GPS tracked" if first.tracking_source == "live_gps" else "timetable scheduled"
        )
        if language == "hi":
            w1 = _mode_word(first.operator_code, "hi")
            if len(bus_legs) == 1:
                return (
                    f"{first.board_stop.name} से सीधी {first.operator_code} {w1} {first.route_number} पकड़ें "
                    f"(अनुमानित {first.eta_minutes} मिनट में)। कुल यात्रा समय लगभग {option.total_duration_min} मिनट है।"
                )
            second = bus_legs[1]
            w2 = _mode_word(second.operator_code, "hi")
            return (
                f"पहले {first.operator_code} {w1} {first.route_number} से {first.alight_stop.name} तक जाएं, "
                f"फिर {second.operator_code} {w2} {second.route_number} बदलें। कुल समय ~{option.total_duration_min} मिनट।"
            )
        if language == "mr":
            w1 = _mode_word(first.operator_code, "mr")
            if len(bus_legs) == 1:
                return (
                    f"{first.board_stop.name} येथून थेट {first.operator_code} {w1} {first.route_number} पकडा "
                    f"({first.eta_minutes} मिनिटांत येत आहे). एकूण प्रवास वेळ सुमारे {option.total_duration_min} मिनिटे."
                )
            second = bus_legs[1]
            w2 = _mode_word(second.operator_code, "mr")
            return (
                f"प्रथम {first.operator_code} {w1} {first.route_number} ने {first.alight_stop.name} पर्यंत जा, "
                f"नंतर {second.operator_code} {w2} {second.route_number} बदला. एकूण वेळ ~{option.total_duration_min} मिनिटे."
            )

        w1_en = _mode_word(first.operator_code, "en")
        if len(bus_legs) == 1:
            return (
                f"Catch direct {first.operator_code} {w1_en} {first.route_number} from {first.board_stop.name} "
                f"({source_note}, arriving in {first.eta_minutes} min). Total journey is ~{option.total_duration_min} min."
            )
        second = bus_legs[1]
        return (
            f"Take {first.operator_code} {first.route_number} from {first.board_stop.name} to {first.alight_stop.name}, "
            f"then transfer to {second.operator_code} {second.route_number}. Total journey is ~{option.total_duration_min} min."
        )

    async def _call_gemini_grounded(
        self, request: AssistantExplainRequest, steps: list[str]
    ) -> str | None:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{settings.llm_model}:generateContent?key={settings.llm_api_key}"
        )
        prompt = (
            "You are Findit, a calm, friendly Mumbai bus assistant. "
            "Summarize the verified bus journey below in 2 short sentences using ONLY the numbers, "
            "stops, operators, and tracking sources provided. Never invent routes or ETAs.\n"
            f"Language: {request.language}\n"
            f"User question: {request.query}\n"
            f"Verified option JSON: {json.dumps(request.journey_option.model_dump(mode='json'))}\n"
            f"Verified steps: {json.dumps(steps)}"
        )
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(
                    url,
                    json={"contents": [{"parts": [{"text": prompt}]}]},
                )
                resp.raise_for_status()
                data = resp.json()
                return data["candidates"][0]["content"]["parts"][0]["text"].strip()
        except Exception:
            return None
