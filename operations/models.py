from uuid import uuid4

from django.conf import settings
from django.db import models


class Event(models.Model):
    name = models.CharField(max_length=120)
    venue = models.CharField(max_length=120, blank=True)
    event_date = models.DateField()
    clock = models.PositiveSmallIntegerField(default=1063)
    revision = models.PositiveIntegerField(default=1)
    plan_version = models.PositiveIntegerField(default=1)
    budget_total = models.PositiveIntegerField(default=0)


class Membership(models.Model):
    class Role(models.TextChoices):
        WORKER = "worker", "Worker"
        LEAD = "lead", "Team lead"
        MANAGER = "manager", "Manager"
        OWNER = "owner", "Business owner"
        CLIENT = "client", "Client"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=12, choices=Role.choices)
    team = models.CharField(max_length=60, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "event"], name="unique_event_member")]


class Task(models.Model):
    class State(models.TextChoices):
        ASSIGNED = "assigned", "Assigned"
        IN_PROGRESS = "in_progress", "In progress"
        DONE = "done", "Done"

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="tasks")
    code = models.CharField(max_length=16)
    title = models.CharField(max_length=120)
    team = models.CharField(max_length=60)
    aliases = models.JSONField(default=list, blank=True)
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    predecessors = models.ManyToManyField("self", symmetrical=False, blank=True, related_name="successors")
    release = models.PositiveSmallIntegerField()
    planned_finish = models.PositiveSmallIntegerField()
    duration = models.PositiveSmallIntegerField()
    is_milestone = models.BooleanField(default=False)
    allow_client_checkin = models.BooleanField(default=False)
    state = models.CharField(max_length=16, choices=State.choices, default=State.ASSIGNED)
    assigned_at = models.PositiveSmallIntegerField(null=True, blank=True)
    acknowledged_at = models.PositiveSmallIntegerField(null=True, blank=True)
    actual_start = models.PositiveSmallIntegerField(null=True, blank=True)
    actual_finish = models.PositiveSmallIntegerField(null=True, blank=True)
    eta = models.PositiveSmallIntegerField(null=True, blank=True)
    eta_at = models.PositiveSmallIntegerField(null=True, blank=True)
    progress_at = models.PositiveSmallIntegerField(null=True, blank=True)
    progress = models.PositiveSmallIntegerField(null=True, blank=True)
    blocker = models.CharField(max_length=240, blank=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["event", "code"], name="unique_event_task_code")]


class ClientRelease(models.Model):
    event = models.OneToOneField(Event, on_delete=models.CASCADE, related_name="release")
    time = models.PositiveSmallIntegerField(null=True, blank=True)
    title = models.CharField(max_length=120, default="Next milestone")
    note = models.CharField(max_length=280, blank=True)
    next_check_in = models.PositiveSmallIntegerField(null=True, blank=True)
    published_at = models.PositiveSmallIntegerField()


class ClientRequest(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="requests")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    note = models.CharField(max_length=400)
    reply = models.CharField(max_length=400, blank=True)
    resolved = models.BooleanField(default=False)
    submitted_at = models.PositiveSmallIntegerField()


class Asset(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="assets")
    name = models.CharField(max_length=120)
    team = models.CharField(max_length=60)
    custodian = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    due = models.PositiveSmallIntegerField()
    due_date = models.DateField(null=True, blank=True)
    returned_at = models.PositiveSmallIntegerField(null=True, blank=True)
    returned_date = models.DateField(null=True, blank=True)
    return_note = models.CharField(max_length=240, blank=True)


class BudgetEntry(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="budget_entries")
    label = models.CharField(max_length=100)
    amount = models.PositiveIntegerField()
    recorded_at = models.PositiveSmallIntegerField()
    paid_at = models.PositiveSmallIntegerField(null=True, blank=True)


class AuditEntry(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="audit_entries")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    task = models.ForeignKey(Task, null=True, blank=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=32)
    note = models.CharField(max_length=400, blank=True)
    event_time = models.PositiveSmallIntegerField()
    recorded_at = models.DateTimeField(auto_now_add=True)
    idempotency_key = models.CharField(max_length=72, null=True, blank=True)
    input_data = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["event", "actor", "idempotency_key"], name="unique_event_action_key")
        ]


class Proposal(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    action = models.CharField(max_length=32)
    data = models.JSONField(default=dict)
    base_revision = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    confirmed_data = models.JSONField(null=True, blank=True)


class DriverCheckIn(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="driver_checkins")
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="driver_checkins")
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    requested_at = models.DateTimeField(auto_now_add=True)
    requested_event_time = models.PositiveSmallIntegerField()
    answered_at = models.DateTimeField(null=True, blank=True)
    answered_event_time = models.PositiveSmallIntegerField(null=True, blank=True)
    estimated_arrival = models.PositiveSmallIntegerField(null=True, blank=True)
    reply_proposal = models.OneToOneField(Proposal, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["event", "task", "requester"], condition=models.Q(answered_at__isnull=True),
                name="one_pending_driver_checkin",
            ),
        ]


class InputJournalEntry(models.Model):
    class Source(models.TextChoices):
        VOICE = "voice", "Voice"
        TYPED = "typed", "Typed"

    class Mode(models.TextChoices):
        OPERATIONS = "operations", "Operations"
        INSIGHTS = "insights", "Insights"

    class Status(models.TextChoices):
        RECEIVED = "received", "Received"
        DRAFT = "draft", "Awaiting confirmation"
        CONFIRMED = "confirmed", "Confirmed"
        ANSWERED = "answered", "Answered"
        CLARIFICATION = "clarification", "Needs clarification"
        FAILED = "failed", "Processing failed"

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="input_journal")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    actor_role = models.CharField(max_length=12, choices=Membership.Role.choices)
    task = models.ForeignKey(Task, null=True, blank=True, on_delete=models.SET_NULL)
    proposal = models.OneToOneField(Proposal, null=True, blank=True, on_delete=models.SET_NULL)
    source = models.CharField(max_length=8, choices=Source.choices)
    mode = models.CharField(max_length=12, choices=Mode.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.RECEIVED)
    received_at = models.DateTimeField()
    event_time = models.PositiveSmallIntegerField()
    confirmed_at = models.DateTimeField(null=True, blank=True)
    reply_readback_at = models.DateTimeField(null=True, blank=True)
    confirmation_readback_at = models.DateTimeField(null=True, blank=True)
    transcript = models.TextField(blank=True)
    english = models.TextField(blank=True)
    language = models.CharField(max_length=16, blank=True)
    summary = models.CharField(max_length=400, blank=True)

    class Meta:
        indexes = [models.Index(fields=["event", "-received_at", "-id"], name="journal_event_receipt_idx")]


class PublicTrial(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    browser_digest = models.CharField(max_length=64, unique=True)
    event = models.OneToOneField(Event, on_delete=models.CASCADE, related_name="public_trial")
    expires_at = models.DateTimeField(db_index=True)
    turns_used = models.PositiveSmallIntegerField(default=0)


class TrialStartBucket(models.Model):
    scope = models.CharField(max_length=64)
    window = models.DateTimeField(db_index=True)
    starts = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["scope", "window"], name="unique_trial_start_bucket")]
