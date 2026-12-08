"""An individually addressed arrival check-in using reviewed operational updates."""

import re

from django.utils import timezone

from . import services, speech
from .models import DriverCheckIn, Membership, Task


REQUEST = "request_driver_checkin"
REPLY = "reply_driver_checkin"
ACTIONS = {REQUEST, REPLY}
Role = Membership.Role
DRIVER = ("driver", "transport team", "ड्राइवर", "चालक", "গাড়ির চালক")
VEHICLE = (*DRIVER, "car", "vehicle", "गाड़ी", "गाडी", "gaadi", "gadi", "গাড়ি")
CONTACT = (
    "ask the driver", "ask our driver", "ask my driver", "ask the transport team", "ask driver",
    "check with the driver", "check with our driver", "check with driver", "check with the transport team",
    "contact the driver", "message the driver", "call the driver", "get an update from the driver",
    "ड्राइवर से पूछो", "ड्राइवर से पूछिए", "ड्राइवर से पूछ", "ड्राइवर से पूछ सकते", "ड्राइवर से बात करो",
    "ड्राइवर से पता करो",
    "driver se pucho", "driver se poochho", "driver se check karo", "driver se check kar", "ড্রাইভারকে জিজ্ঞেস করুন",
)
REQUEST_LEAD_INS = {
    "", "please", "could you", "can you", "would you", "will you", "can you please", "could you please",
    "would you please", "hey can you", "then can you", "yes please", "please could you", "please can you",
    "कृपया", "क्या आप", "क्या तुम", "आप", "प्लीज़", "please aap",
}
RELATIVE_ARRIVAL = re.compile(
    r"\bin\s+(?:(?:about|around|roughly)\s+)?(\d{1,3}|ten)\s+(?:minutes?|mins?)\b"
    r"|(?<!\w)(\d{1,3}|दस)\s*मिनट\s*में(?=\s|$|[।.,!?])",
    re.IGNORECASE,
)
CONFLICTING_OFFSET = re.compile(
    r"\d{1,3}(?:\s+(?:minutes?|mins?|मिनट))?\s*(?:or|to|या|से|[–-])\s*\d{1,3}\b",
    re.IGNORECASE,
)


def is_client_request(text):
    normal = speech._normalise(text)
    if speech._contains(normal, "don't", "do not", "never", "no need", "did you", "have you", "already asked",
                        "already checked", "मत", "नहीं", "nahi", "না"):
        return False
    if "“" in text or "”" in text or '"' in text:
        return False
    padded = f" {normal} "
    for expression in CONTACT:
        before, found, _ = padded.partition(f" {speech._normalise(expression)} ")
        if found and before.strip() in REQUEST_LEAD_INS:
            return True
    return False


def _task_for_event(event):
    eligible = Task.objects.filter(event=event, allow_client_checkin=True, assignee__isnull=False).exclude(state=Task.State.DONE)
    eligible = eligible.filter(assignee_id__in=Membership.objects.filter(
        event=event, role=Role.WORKER,
    ).values("user_id"))
    tasks = list(eligible.order_by("id")[:2])
    return tasks[0] if len(tasks) == 1 else None


def request_target(member):
    if member.role != Role.CLIENT:
        raise services.DomainError("Open the client view to request a driver check-in.", 403)
    task = _task_for_event(member.event)
    if task is None:
        raise services.DomainError("There is no assigned driver available for a check-in at this event.", 409)
    return task


def pending_for(member, task):
    return DriverCheckIn.objects.filter(
        event=member.event, task=task, requester=member.user, answered_at__isnull=True,
    ).first()


def worker_item(member, checkin_id):
    if member.role != Role.WORKER:
        raise services.DomainError("This driver check-in is unavailable to your role.", 403)
    number = services.integer(checkin_id, "driver check-in", 1, 2**63 - 1)
    row = DriverCheckIn.objects.filter(
        pk=number, event=member.event, task__event=member.event, task__allow_client_checkin=True,
        task__assignee=member.user, answered_at__isnull=True,
    ).exclude(task__state=Task.State.DONE).select_related("task").first()
    if row is None:
        raise services.DomainError("This driver check-in is unavailable or has already been answered.", 403)
    return row


def extract_worker_eta(text, context, task, received_event_time):
    eta, ambiguous = speech._clock(text)
    normal = speech._normalise(text)
    question = re.match(r"^(?:(?:so|then) )?(?:will|would|can|could|should) (?:i|we|you|he|she|they|the)\b", normal)
    if ambiguous or question or "?" in text or "？" in text or speech._contains(
        normal, "won't be there", "can't get there", "not arriving", "नहीं पहुँचूँगा", "नहीं पहुंचूंगा",
    ):
        return None
    tasks = Task.objects.filter(event_id=task.event_id).values("id", "title", "aliases")
    matches = speech._matches(normal, tasks, "id", speech._task_labels)
    if matches and matches != {task.pk}:
        return None
    intent = speech._intent(text, normal, context)
    if intent == "ask":
        return None
    offsets = set()
    for match in RELATIVE_ARRIVAL.finditer(text):
        token = next(group for group in match.groups() if group is not None).casefold()
        offsets.add(10 if token in {"ten", "दस"} else int(token))
    if offsets:
        if len(offsets) != 1 or CONFLICTING_OFFSET.search(text):
            return None
        if (intent != "eta" and not RELATIVE_ARRIVAL.fullmatch(text.strip(" .।"))
                and not speech._contains(normal, "be there", "get there", "will arrive", "ll arrive", "will reach",
                                         "should arrive", "reaching", "arriving", "पहुंच जाऊंगा", "पहुँच जाऊँगा",
                                         "पहुंचूँगा", "पहुँचूँगा", "पहुंचूंगा", "पहुँचूंगा",
                                         "पहुंचेंगे", "पहुँचेंगे", "आ जाऊँगा", "आ जाएगी")):
            return None
        converted = services.display_time(received_event_time + offsets.pop())
        return converted if not eta or eta == converted else None
    if not eta:
        return None
    time_only = re.fullmatch(r"(?:(?:around|at|about)\s+)?\d{1,2}[:.]\d{2}(?:\s*[ap][.]?m[.]?)?[.]?",
                             text.strip(), re.IGNORECASE)
    if intent == "eta" or time_only or (intent == "clarify" and speech._contains(normal, "be there", "get there")):
        return eta
    return None


def request_checkin(member, data):
    task = request_target(member)
    if task.pk != data.get("_driver_task_id"):
        raise services.DomainError("The driver assignment changed. Review a new check-in request.", 409)
    _, created = DriverCheckIn.objects.get_or_create(
        event=member.event, task=task, requester=member.user, answered_at__isnull=True,
        defaults={"requested_event_time": member.event.clock},
    )
    message = "Driver check-in requested" if created else "Driver check-in already pending"
    return None, message, message


def reply_to_checkin(member, data, proposal):
    row = worker_item(member, data.get("checkin_id"))
    if row.task_id != data.get("task_id"):
        raise services.DomainError("Choose the transport task for this check-in.", 403)
    eta = services.clean_text(data.get("eta"), required=True)
    task, _, _ = services._task_change(member, "update", {
        "task_id": row.task_id, "eta": eta, "version": data["version"],
    })
    row.estimated_arrival = task.eta
    row.answered_at = timezone.now()
    row.answered_event_time = member.event.clock
    row.reply_proposal = proposal
    row.save(update_fields=["estimated_arrival", "answered_at", "answered_event_time", "reply_proposal"])
    message = f"Arrival estimate {services.display_time(task.eta)} IST recorded and shared with the requesting client"
    return task, message, message


def visible(member):
    items = DriverCheckIn.objects.filter(event=member.event)
    if member.role == Role.CLIENT:
        items = items.filter(requester=member.user)
    elif member.role == Role.WORKER:
        items = items.filter(task__event=member.event, task__assignee=member.user, task__allow_client_checkin=True,
                             answered_at__isnull=True).exclude(task__state=Task.State.DONE)
    else:
        return []
    result = []
    for item in items.order_by("-id")[:20]:
        row = {
            "id": item.pk, "status": "answered" if item.answered_at else "pending",
            "estimated_arrival": services.display_time(item.estimated_arrival),
            "requested_at": item.requested_at.isoformat(),
            "answered_at": item.answered_at.isoformat() if item.answered_at else None,
            "answered_event_time": services.display_time(item.answered_event_time),
            "answer_source": "assigned_worker" if item.answered_at else None,
        }
        if member.role == Role.WORKER:
            row["task_id"] = item.task_id
        result.append(row)
    return result


def _is_status_question(text):
    normal = speech._normalise(text)
    return speech._contains(normal, *VEHICLE) and speech._contains(
        normal, "eta", "when", "where", "arrive", "arrives", "arrival", "how long", "check in", "replied",
        "responded", "update", "status", "heard back", "आने", "आएगी", "आयेगी", "कब", "कहाँ", "कितना",
        "जवाब", "अपडेट", "aayegi", "aane", "kab", "आ चुका", "আসবে", "জবাব",
    )


def client_answer(current, text, language):
    if current["role"] != Role.CLIENT or not _is_status_question(text) or is_client_request(text):
        return None
    checkins = current.get("driver_checkins", [])
    checkin = checkins[0] if checkins else None
    eta = checkin["estimated_arrival"] if checkin else None
    if eta:
        responses = {
            "en-IN": f"The driver reported an estimated arrival of {eta} IST.",
            "hi-IN": f"ड्राइवर ने पहुँचने का अनुमान {eta} बजे बताया है।",
            "hi-en": f"ड्राइवर के update के मुताबिक गाड़ी का estimated arrival time {eta} बजे है।",
            "bn-IN": f"ড্রাইভার আনুমানিক পৌঁছানোর সময় {eta} জানিয়েছেন।",
        }
    elif checkin:
        responses = {
            "en-IN": "The driver check-in is pending. I don't have a reply to share yet.",
            "hi-IN": "ड्राइवर से पूछा गया है। अभी उनका जवाब नहीं आया है।",
            "hi-en": "Driver check-in pending है। अभी कोई reply नहीं आया है।",
            "bn-IN": "ড্রাইভারকে জিজ্ঞেস করা হয়েছে। এখনও উত্তর আসেনি।",
        }
    else:
        responses = {
            "en-IN": "I don't have an arrival estimate from the driver. You can ask me to check with them.",
            "hi-IN": "ड्राइवर से पहुँचने का समय अभी नहीं मिला है। आप मुझसे उनसे पूछने के लिए कह सकते हैं।",
            "hi-en": "Driver से अभी arrival time नहीं मिला है। आप मुझसे check करने के लिए कह सकते हैं।",
            "bn-IN": "ড্রাইভারের কাছ থেকে পৌঁছানোর সময় এখনও পাওয়া যায়নি। চাইলে আমাকে জিজ্ঞেস করতে বলতে পারেন।",
        }
    result = {"answer": responses[language], "assistant": {"topic": "driver_checkin"}}
    if checkin:
        result["driver_checkin"] = checkin
    return result
