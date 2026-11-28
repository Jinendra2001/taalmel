from functools import wraps
import json

from django.core.cache import cache
from django.db import OperationalError
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_POST

from . import services, speech


def api_view(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"ok": False, "error": "Sign in to continue."}, status=401,
                                headers={"Cache-Control": "no-store"})
        try:
            response = view(request, *args, **kwargs)
        except services.DomainError as exc:
            response = JsonResponse({"ok": False, "error": str(exc)}, status=exc.status)
        except speech.SpeechError as exc:
            response = JsonResponse({"ok": False, "error": exc.public_message, "fallback": "typed"}, status=503)
        except OperationalError as exc:
            if "locked" not in str(exc).lower():
                raise
            response = JsonResponse({"ok": False, "error": "Another update is being saved. Review and retry."}, status=409)
        response["Cache-Control"] = "no-store"
        return response

    return wrapped


def json_payload(request):
    if len(request.body) > 12000:
        raise services.DomainError("This request is too large.", 413)
    try:
        data = json.loads(request.body)
    except (ValueError, UnicodeError):
        raise services.DomainError("Expected a JSON object.") from None
    if not isinstance(data, dict):
        raise services.DomainError("Expected a JSON object.")
    return data


def voice_quota(actor):
    key = f"taalmel:voice:{actor.pk}"
    cache.add(key, 0, timeout=60)
    try:
        count = cache.incr(key)
    except ValueError:
        cache.add(key, 1, timeout=60)
        return
    if count > 15:
        raise services.DomainError("Give the voice service a moment, or use the form.", 429)


@require_GET
@api_view
def snapshot_view(request):
    current = services.snapshot(request.user, request.GET.get("event_id"))
    current["speech"] = speech.provider_status()
    return JsonResponse(current)


def requested_language(value):
    value = services.clean_text(value or "en-IN", limit=12, required=True).lower().split("-")[0]
    locales = {"en": "en-IN", "hi": "hi-IN", "bn": "bn-IN"}
    if value not in locales:
        raise services.DomainError("Choose English, Hindi or Bengali.")
    return locales[value]


def _speech_context(user, event_id, task_id, language):
    current = services.snapshot(user, event_id)
    if task_id not in (None, ""):
        task_id = services.integer(task_id, "task", 1, 2**31 - 1)
        if not any(task["id"] == task_id for task in current["tasks"]):
            raise services.DomainError("This task is unavailable for your account.", 403)
    else:
        task_id = None
    return current, {
        "role": current["role"], "selected_task_id": task_id, "tasks": current["tasks"],
        "members": current["members"], "assets": current["assets"],
        "language": requested_language(language),
    }


def _interpret_result(user, text, current, context, *, source="typed", detected_language=None):
    parsed = speech.interpret(text, context)
    intent = parsed.get("intent")
    event_id = current["event"]["id"]
    english = parsed.get("english", "")
    capture = {"source": source, "transcript": text, "english": english,
               "language": detected_language or context["language"]}
    other = {"transcript": text, "intent": intent, "english": english, "language": context["language"]}

    def record_exchange(kind, answer):
        services.log_exchange(user, event_id, kind, capture, answer, context["selected_task_id"])

    if intent == "clarify":
        clarification = parsed.get("clarification") or "Please say that again."
        record_exchange("clarify", clarification)
        return {"ok": True, **other, "clarification": clarification}
    if intent == "ask":
        question = parsed.get("question") or parsed.get("english") or text
        answer = services.answer(user, question, event_id)
        record_exchange("ask", answer)
        return {"ok": True, **other, "question": question, "answer": answer}
    if intent == "what_if":
        preview = services.perform_action(user, {"action": "preview", "event_id": event_id,
                                                 "task_id": parsed.get("task_id"),
                                                 "duration": parsed.get("duration_minutes")})
        data = preview["preview"]
        text_result = (f"The live forecast is {data['live'] or 'unknown'}. This preview estimates "
                       f"{data['forecast'] or 'an unknown time'}. The plan is unchanged.")
        record_exchange("preview", text_result)
        return {**preview, **other, "answer": text_result}
    actions = {"ack": "ack", "start": "start", "complete": "done", "eta": "update", "block": "block",
               "clear_block": "clear_block", "progress": "update", "assign": "assign", "help": "block",
               "client_request": "request", "asset_return": "asset_return"}
    action = actions.get(intent)
    if action is None:
        raise services.DomainError("Try a supported task, status question or client request.")
    data = {"event_id": event_id, "task_id": parsed.get("task_id"), "eta": parsed.get("eta") or "",
            "note": parsed.get("note") or "", "assignee": parsed.get("assignee") or ""}
    if intent in {"progress", "eta"} and parsed.get("progress") is not None:
        data["progress"] = parsed["progress"]
    if intent == "complete" and parsed.get("question"):
        data["_next_task_language"] = context["language"]
    if intent == "progress" and not data["note"]:
        data["note"] = text[:240]
    if intent == "help" and data["task_id"] is None:
        data["task_id"] = context["selected_task_id"]
        if data["task_id"] is None:
            return {"ok": True, **other, "clarification": "Choose the task you need help with."}
    if intent == "asset_return":
        data["asset_id"] = parsed.get("asset_id")
    result = services.propose(user, action, data, capture, expected_revision=current.get("revision"))
    result["proposal"].update(intent=intent, english=english, status=None)
    return {**result, **other}


@require_POST
@api_view
def propose_view(request):
    data = json_payload(request)
    text = services.clean_text(data.get("text", ""), limit=600, required=True)
    current, context = _speech_context(request.user, data.get("event_id"), data.get("task_id"), data.get("language"))
    if speech.provider_status()["text"] != "rules":
        voice_quota(request.user)
    return JsonResponse(_interpret_result(request.user, text, current, context,
                                          detected_language=speech.text_language(text)))


@require_POST
@api_view
def voice_view(request):
    current, context = _speech_context(request.user, request.POST.get("event_id"), request.POST.get("task_id"),
                                       request.POST.get("language"))
    recording = request.FILES.get("audio")
    if not recording or recording.size == 0:
        raise services.DomainError("Record a short clip to continue.")
    if recording.size > 6 * 1024 * 1024:
        raise services.DomainError("Keep the recording under 20 seconds.", 413)
    if current["role"] == services.Role.CLIENT and request.POST.get("task_id"):
        raise services.DomainError("Use your approved milestone view.", 403)
    voice_quota(request.user)
    recognized = speech.transcribe(recording.read(), recording.content_type or "")
    input_language = recognized.get("lang")
    context["input_language"] = input_language
    transcript = services.clean_text(recognized["transcript"], limit=600, required=True)
    return JsonResponse(_interpret_result(request.user, transcript, current, context,
                                          source="voice", detected_language=input_language))


@require_POST
@api_view
def speak_view(request):
    data = json_payload(request)
    services.access(request.user, data.get("event_id"))
    text = services.clean_text(data.get("text", ""), limit=600, required=True)
    language = requested_language(data.get("language"))
    voice_quota(request.user)
    audio, content_type = speech.synthesize(speech.localize(text, language), language)
    return HttpResponse(audio, content_type=content_type)


@require_POST
@api_view
def confirm_view(request):
    return JsonResponse(services.confirm(request.user, json_payload(request)))


@require_POST
@api_view
def action_view(request):
    return JsonResponse(services.perform_action(request.user, json_payload(request)))
