from functools import wraps
import json

from django.core.cache import cache
from django.db import OperationalError, transaction
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from . import assistant, driver_checkins, input_journal, services, speech, trial
from .models import InputJournalEntry


def api_view(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        try:
            if request.user.is_authenticated or trial.attach(request):
                response = view(request, *args, **kwargs)
            else:
                expired = bool(request.session.get(trial.ROLE_SESSION))
                message = "This demo expired. Choose a role to try again." if expired else "Sign in to continue."
                response = JsonResponse({"ok": False, "error": message}, status=401)
        except services.DomainError as exc:
            response = JsonResponse({"ok": False, "error": str(exc)}, status=exc.status)
        except speech.SpeechError as exc:
            response = JsonResponse({"ok": False, "error": exc.public_message, "fallback": "typed"}, status=503)
        except OperationalError as exc:
            if "locked" not in str(exc).lower():
                raise
            response = JsonResponse({"ok": False, "error": "Another update is being saved. Review and retry."}, status=409)
        if hasattr(request, "public_trial") and isinstance(response, JsonResponse):
            result = json.loads(response.content)
            result["trial"] = trial.payload(request.public_trial, request.public_trial_role)
            response.content = json.dumps(result, ensure_ascii=False)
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
    if hasattr(request, "public_trial"):
        current["speech"]["text"] = "rules"
    return JsonResponse(current)


@require_GET
@api_view
def activity_view(request):
    return JsonResponse(input_journal.page(
        request.user, request.GET.get("event_id"), request.GET.get("before"), request.GET.get("source"),
    ))


def requested_language(value):
    value = services.clean_text(value or "auto", limit=12, required=True).lower()
    if value in {"hi-en", "hinglish"}:
        return "hi-en"
    locales = {"auto": "auto", "en": "en-IN", "hi": "hi-IN", "bn": "bn-IN"}
    base = value.split("-", 1)[0]
    if base not in locales:
        raise services.DomainError("Choose automatic detection, English, Hindi or Bengali.")
    return locales[base]


def _readback(request, result, entry, message, language, *, slot="reply"):
    message = message.strip()[:1000]
    if not message:
        return
    result["readback"] = {"text": message, "language": language}
    if hasattr(request, "public_trial") and entry is not None:
        result["readback"]["token"] = trial.readback_token(request, entry, message, language, slot)


def _input_details(user, event_id, task_id, language, mode, data):
    member = services.access(user, event_id)
    conversation = assistant.conversation_settings(data, member)
    mode = mode or input_journal.Mode.OPERATIONS
    if mode not in input_journal.Mode.values:
        raise services.DomainError("Choose operations or insights.")
    checkin = None
    checkin_id = data.get("checkin_id")
    if checkin_id not in (None, ""):
        checkin = driver_checkins.worker_item(member, checkin_id)
    if conversation is not None or checkin is not None:
        mode = input_journal.Mode.OPERATIONS
    if mode == input_journal.Mode.INSIGHTS:
        from .insights import INSIGHTS_ROLES

        if member.role not in INSIGHTS_ROLES:
            raise services.DomainError("Insights are unavailable for this role.", 403)
    task = checkin.task if checkin else None
    if task_id not in (None, ""):
        if member.role == services.Role.CLIENT:
            raise services.DomainError("Use your approved milestone view.", 403)
        task_id = services.integer(task_id, "task", 1, 2**31 - 1)
        if checkin and task_id != checkin.task_id:
            raise services.DomainError("Use the transport task for this driver check-in.", 403)
        task = services.task_lookup(member, task_id)
    return member, task, requested_language(language), mode, conversation, checkin


def _record_exchange(user, entry, kind, capture, answer, status, task_id):
    with transaction.atomic():
        services.log_exchange(user, entry.event_id, kind, capture, answer, task_id)
        input_journal.finish(entry, status, answer, english=capture["english"], task_id=task_id)


def _submit_input(request, entry, text, requested, detected_language, conversation, checkin):
    user = request.user
    local_only = hasattr(request, "public_trial")
    reply_language = speech.reply_language(requested, text, detected_language)
    if entry.mode == input_journal.Mode.INSIGHTS:
        from . import insights

        result = (insights.answer_insights(user, entry.event_id, text, local_only=True)
                  if local_only else insights.answer_insights(user, entry.event_id, text))
        if "next_check_in" in result["insight"]:
            result["answer"] = speech.check_in_reply(result["insight"]["next_check_in"], reply_language)
        input_journal.finish(entry, input_journal.Status.ANSWERED, result["answer"])
        reply = {"ok": True, "transcript": text, "intent": "ask", "language": reply_language, **result}
        message = result["answer"]
    else:
        current = services.snapshot(user, entry.event_id)
        context = {
            "role": current["role"], "selected_task_id": entry.task_id, "tasks": current["tasks"],
            "members": current["members"], "assets": current["assets"], "language": reply_language,
        }
        if entry.source == input_journal.Source.VOICE:
            context["input_language"] = detected_language
        reply = None
        if checkin is not None or (current["role"] == services.Role.CLIENT and driver_checkins.is_client_request(text)):
            reply = _prepare_checkin(user, entry, current, context, text, detected_language, checkin)
        elif conversation is not None:
            reply = assistant.answer(user, current, text, reply_language, conversation, local_only=local_only)
            if reply is not None:
                task_id = reply.pop("_task_id", entry.task_id)
                capture = {"source": entry.source, "transcript": text, "english": "", "language": detected_language}
                _record_exchange(user, entry, "ask", capture, reply["answer"], input_journal.Status.ANSWERED, task_id)
                reply.update(ok=True, transcript=text, intent="ask", language=reply_language)
        if reply is None:
            reply = _interpret_result(user, text, current, context, entry, detected_language, local_only=local_only)
            if conversation is not None:
                reply["assistant"] = {"topic": conversation or None}
        message = reply.get("answer") or reply.get("clarification") or _draft_readback(reply)

    reply["input_language"] = detected_language
    _readback(request, reply, entry, message, reply_language)
    return reply


def _prepare_checkin(user, entry, current, context, text, detected_language, checkin):
    language = context["language"]
    capture = {"source": entry.source, "transcript": text, "english": "", "language": detected_language}
    response = {"ok": True, "transcript": text, "language": language, "assistant": {"topic": "driver_checkin"}}
    member = services.access(user, entry.event_id)
    data = {"event_id": entry.event_id, "_reply_language": language}
    if checkin is None:
        task = driver_checkins.request_target(member)
        if driver_checkins.pending_for(member, task):
            client_data = {**current, "driver_checkins": driver_checkins.visible(member)}
            pending = driver_checkins.client_answer(client_data, "Driver check-in status", language)
            message = pending["answer"]
            _record_exchange(user, entry, "ask", capture, message, input_journal.Status.ANSWERED, None)
            return {**response, "intent": "ask", **pending}
        action = driver_checkins.REQUEST
        data["_driver_task_id"] = task.pk
    else:
        task = checkin.task
        eta = driver_checkins.extract_worker_eta(text, context, task, entry.event_time)
        if not eta:
            message = {
                "en-IN": "What arrival time should I share? You can say 18:10 or 6:10 PM.",
                "hi-IN": "पहुँचने का कौन-सा समय साझा करूँ? 18:10 या शाम 6:10 कह सकते हैं।",
                "hi-en": "कौन-सा arrival time शेयर करूँ? 18:10 या शाम 6:10 कह सकते हैं।",
                "bn-IN": "পৌঁছানোর কোন সময় জানাব? 18:10 বা সন্ধ্যা 6:10 বলতে পারেন।",
            }[language]
            _record_exchange(user, entry, "clarify", capture, message, input_journal.Status.CLARIFICATION, task.pk)
            return {**response, "intent": "clarify", "clarification": message}
        action = driver_checkins.REPLY
        data.update(task_id=task.pk, checkin_id=checkin.pk, eta=eta)

    with transaction.atomic():
        proposal = services.propose(user, action, data, capture, expected_revision=current.get("revision"))
        input_journal.finish(entry, input_journal.Status.DRAFT, "Awaiting confirmation.",
                             proposal_id=proposal["proposal_id"], task_id=task.pk)
    proposal["proposal"]["intent"] = action
    return {**response, **proposal, "intent": action}


def _draft_readback(reply):
    proposal = reply.get("proposal", {})
    if proposal.get("intent") == driver_checkins.REQUEST:
        return "Review this before sending the driver an in-app request for an arrival estimate."
    if proposal.get("intent") == driver_checkins.REPLY:
        return f"Review {proposal['eta']} IST before sharing the estimate with the requesting client."
    if "eta" == proposal.get("intent") and proposal.get("eta"):
        eta = proposal["eta"]
        if reply["language"] in {"hi-IN", "hi-en"}:
            return f"मैंने पहुँचने का अनुमान {eta} बजे सुना। समय देख लीजिए, फिर अपडेट सेव करें।"
        if reply["language"] == "bn-IN":
            return f"আমি আনুমানিক সময় {eta} শুনেছি। সময়টা দেখে আপডেট সেভ করুন।"
        return f"I heard {eta} IST for the estimate. Check the draft before saving."
    return "Your draft is ready. Check the details before saving."


def _interpret_result(user, text, current, context, entry, detected_language, *, local_only=False):
    parsed = speech.interpret(text, context, local_only=True) if local_only else speech.interpret(text, context)
    intent = parsed.get("intent")
    event_id = current["event"]["id"]
    english = parsed.get("english", "")
    capture = {"source": entry.source, "transcript": text, "english": english,
               "language": detected_language or context["language"]}
    other = {"transcript": text, "intent": intent, "english": english, "language": context["language"]}

    def record_exchange(kind, answer, status, *, task_id=entry.task_id):
        _record_exchange(user, entry, kind, capture, answer, status, task_id)

    if intent == "clarify":
        clarification = parsed.get("clarification") or "Please say that again."
        record_exchange("clarify", clarification, input_journal.Status.CLARIFICATION)
        return {"ok": True, **other, "clarification": clarification}
    if intent == "ask":
        question = parsed.get("question") or parsed.get("english") or text
        task_id = speech.arrival_task(text, current["tasks"])
        if task_id is not None:
            task = next(task for task in current["tasks"] if task["id"] == task_id)
            answer = speech.arrival_reply(task, context["language"], services.remaining_minutes(current, task))
        else:
            answer = services.answer(user, question, event_id)
        record_exchange("ask", answer, input_journal.Status.ANSWERED, task_id=task_id or entry.task_id)
        return {"ok": True, **other, "question": question, "answer": answer}
    if intent == "what_if":
        preview = services.perform_action(user, {"action": "preview", "event_id": event_id,
                                                 "task_id": parsed.get("task_id"),
                                                 "duration": parsed.get("duration_minutes")})
        data = preview["preview"]
        text_result = (f"The live forecast is {data['live'] or 'unknown'}. This preview estimates "
                       f"{data['forecast'] or 'an unknown time'}. The plan is unchanged.")
        record_exchange("preview", text_result, input_journal.Status.ANSWERED, task_id=parsed["task_id"])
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
    data["_reply_language"] = context["language"]
    if intent == "complete" and parsed.get("question"):
        data["_next_task_language"] = context["language"]
    if intent == "progress" and not data["note"]:
        data["note"] = text[:240]
    if intent == "help" and data["task_id"] is None:
        data["task_id"] = context["selected_task_id"]
        if data["task_id"] is None:
            clarification = "Choose the task you need help with."
            input_journal.finish(entry, input_journal.Status.CLARIFICATION, clarification, english=english)
            return {"ok": True, **other, "clarification": clarification}
    if intent == "asset_return":
        data["asset_id"] = parsed.get("asset_id")
    with transaction.atomic():
        result = services.propose(user, action, data, capture, expected_revision=current.get("revision"))
        proposal_task_id = result["proposal"].get("task_id") if action in services.TASK_ACTIONS else None
        input_journal.finish(entry, input_journal.Status.DRAFT, "Awaiting confirmation.",
                             proposal_id=result["proposal_id"], task_id=proposal_task_id or entry.task_id, english=english)
    result["proposal"].update(intent=intent, english=english, status=None)
    return {**result, **other}


@require_POST
@api_view
def propose_view(request):
    received_at = timezone.now()
    data = json_payload(request)
    text = services.clean_text(data.get("text", ""), limit=600, required=True)
    member, task, language, mode, conversation, checkin = _input_details(
        request.user, data.get("event_id"), data.get("task_id"), data.get("language"), data.get("mode"), data,
    )
    public_trial = hasattr(request, "public_trial")
    trial.spend_turn(request)
    detected_language = speech.input_language(text)
    entry = input_journal.start(member, task, input_journal.Source.TYPED, mode, received_at,
                                transcript=data["text"], language=detected_language)
    with input_journal.record_failures(entry):
        if not public_trial and (mode == input_journal.Mode.INSIGHTS or speech.provider_status()["text"] != "rules"):
            voice_quota(request.user)
        return JsonResponse(_submit_input(request, entry, text, language, detected_language, conversation, checkin))


@require_POST
@api_view
def voice_view(request):
    received_at = timezone.now()
    data = request.POST
    member, task, language, mode, conversation, checkin = _input_details(
        request.user, data.get("event_id"), data.get("task_id"), data.get("language"), data.get("mode"), data,
    )
    recording = request.FILES.get("audio")
    if not recording or recording.size == 0:
        raise services.DomainError("Record a short clip to continue.")
    if recording.size > 6 * 1024 * 1024:
        raise services.DomainError("Keep the recording under 20 seconds.", 413)
    public_trial = hasattr(request, "public_trial")
    trial.spend_turn(request)
    entry = input_journal.start(member, task, input_journal.Source.VOICE, mode, received_at)
    with input_journal.record_failures(entry):
        if not public_trial:
            voice_quota(request.user)
        recognized = speech.transcribe(recording.read(), recording.content_type or "")
        raw = recognized["transcript"]
        detected_language = speech.input_language(raw, recognized.get("lang"))
        input_journal.finish(entry, input_journal.Status.RECEIVED, transcript=raw,
                             language=detected_language)
        transcript = services.clean_text(raw, limit=600, required=True)
        return JsonResponse(_submit_input(request, entry, transcript, language, detected_language, conversation, checkin))


@require_POST
@api_view
def speak_view(request):
    data = json_payload(request)
    if hasattr(request, "public_trial"):
        token = data.get("token")
        if not isinstance(token, str) or not token or len(token) > 6000:
            raise services.DomainError("Choose a generated demo reply to play it.", 403)
        text, language = trial.claim_readback(request, token)
    else:
        services.access(request.user, data.get("event_id"))
        text = services.clean_text(data.get("text", ""), limit=1000, required=True)
        language = speech.reply_language(requested_language(data.get("language")), text, speech.input_language(text))
        voice_quota(request.user)
    audio, content_type = speech.synthesize(speech.localize(text, language), language)
    return HttpResponse(audio, content_type=content_type)


@require_POST
@api_view
def confirm_view(request):
    data = json_payload(request)
    result = services.confirm(request.user, data)
    entry = InputJournalEntry.objects.filter(proposal_id=int(data["proposal_id"]), actor=request.user).first()
    if entry is not None:
        reply_language = result.get("language") or speech.reply_language("auto", entry.transcript, entry.language)
        result["language"] = reply_language
        _readback(request, result, entry, result.get("answer") or result["message"], reply_language, slot="confirmation")
    return JsonResponse(result)


@require_POST
@api_view
def action_view(request):
    return JsonResponse(services.perform_action(request.user, json_payload(request)))
