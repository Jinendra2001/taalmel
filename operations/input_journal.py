from contextlib import contextmanager
from datetime import timezone
import logging

from django.db import DatabaseError
from django.db.models import Q

from . import services, speech
from .models import InputJournalEntry


log = logging.getLogger(__name__)
PAGE_SIZE = 30
Mode = InputJournalEntry.Mode
Status = InputJournalEntry.Status
Source = InputJournalEntry.Source


def start(member, task, source, mode, received_at, *, transcript="", language=""):
    return InputJournalEntry.objects.create(
        event=member.event, actor=member.user, actor_role=member.role, task=task,
        source=source, mode=mode, received_at=received_at, event_time=member.event.clock,
        transcript=transcript, language=language,
    )


@contextmanager
def record_failures(entry):
    try:
        yield
    except Exception as exc:
        message = "Processing failed. Submit the input again."
        if isinstance(exc, services.DomainError):
            message = str(exc)
        elif isinstance(exc, speech.SpeechError):
            message = exc.public_message
        try:
            finish(entry, Status.FAILED, message)
        except DatabaseError:
            log.exception("Could not record failure for input %s", entry.pk)
        raise


def finish(entry, status, summary="", **fields):
    InputJournalEntry.objects.filter(pk=entry.pk).update(status=status, summary=summary[:400], **fields)


def _utc(value):
    return value.astimezone(timezone.utc).isoformat() if value is not None else None


def _serialize(row):
    return {
        "id": row.pk,
        "actor": row.actor.get_full_name() or row.actor.username,
        "username": row.actor.username,
        "role": row.actor_role,
        "source": row.source,
        "mode": row.mode,
        "status": row.status,
        "received_at": _utc(row.received_at),
        "event_time": services.display_time(row.event_time),
        "transcript": row.transcript,
        "english": row.english,
        "language": row.language,
        "task": row.task.title if row.task else None,
        "summary": row.summary,
        "confirmed_at": _utc(row.confirmed_at),
        "proposal_id": row.proposal_id,
    }


def page(user, event_id=None, before=None, source=None):
    member = services.access(user, event_id)
    if member.role not in {services.Role.OWNER, services.Role.MANAGER}:
        raise services.DomainError("The event input log requires owner or manager access.", 403)

    entries = InputJournalEntry.objects.filter(event=member.event)
    if source:
        if source not in Source.values:
            raise services.DomainError("Choose voice or typed inputs.")
        entries = entries.filter(source=source)
    if before is not None:
        cursor_id = services.integer(before, "input cursor", 1, 2**63 - 1)
        cursor = entries.filter(pk=cursor_id).values("received_at").first()
        if cursor is None:
            raise services.DomainError("This input cursor is unavailable.")
        cutoff = cursor["received_at"]
        entries = entries.filter(Q(received_at__lt=cutoff) | Q(received_at=cutoff, pk__lt=cursor_id))

    rows = list(entries.select_related("actor", "task").order_by("-received_at", "-id")[:PAGE_SIZE + 1])
    return {
        "entries": [_serialize(row) for row in rows[:PAGE_SIZE]],
        "next_before": rows[PAGE_SIZE - 1].pk if len(rows) > PAGE_SIZE else None,
    }
