from datetime import timedelta
import re
from statistics import median

from django.db import transaction
from django.utils import timezone

from .models import AuditEntry, BudgetEntry, ClientRelease, ClientRequest, Event, InputJournalEntry, Membership, Proposal, Task


class DomainError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


Role = Membership.Role
State = Task.State
TASK_ACTIONS = {"ack", "start", "done", "update", "block", "clear_block", "assign", "correct_eta"}
MANAGER_ACTIONS = TASK_ACTIONS | {
    "preview", "apply_preview", "publish", "request_resolve",
    "asset_return", "budget_add", "budget_pay", "advance_clock",
}
EDITABLE_PROPOSAL_FIELDS = {"eta", "status", "note", "assignee", "progress", "duration", "next_check_in"}


def display_time(value):
    if value is None or value >= 1440:
        return None
    return f"{value // 60:02}:{value % 60:02}"


def time_value(value, name="Time"):
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", str(value))
    if not match:
        raise DomainError(f"{name} must be in 24-hour HH:MM IST.")
    hour, minute = map(int, match.groups())
    if hour > 23 or minute > 59:
        raise DomainError(f"{name} must be in 24-hour HH:MM IST.")
    return hour * 60 + minute


def integer(value, name, minimum, maximum):
    text = str(value)
    if len(text) > len(str(maximum)) or not re.fullmatch(r"\d+", text):
        raise DomainError(f"Enter a valid {name}.")
    result = int(text)
    if not minimum <= result <= maximum:
        raise DomainError(f"Enter a {name} between {minimum} and {maximum}.")
    return result


def clean_text(value, *, limit=240, required=False):
    if not isinstance(value, str):
        raise DomainError("Enter a text note.")
    result = value.strip()
    if len(result) > limit or required and not result:
        raise DomainError(f"Enter a note of 1 to {limit} characters." if required else f"Use no more than {limit} characters.")
    return result


def access(actor, event_id=None):
    if not actor.is_authenticated:
        raise DomainError("Sign in to continue.", 401)
    memberships = Membership.objects.filter(user=actor).select_related("event").order_by("event_id")
    if event_id is not None:
        memberships = memberships.filter(event_id=integer(event_id, "event", 1, 2**31 - 1))
    result = memberships.first()
    if result is None:
        raise DomainError("This event is unavailable for your account.", 403)
    return result


def visible_tasks(member):
    tasks = Task.objects.filter(event=member.event)
    if member.role == Role.CLIENT:
        return tasks.none()
    if member.role == Role.WORKER:
        return tasks.filter(assignee=member.user)
    if member.role == Role.LEAD:
        return tasks.filter(team=member.team)
    return tasks


def task_lookup(member, task_id):
    tasks = visible_tasks(member).select_related("assignee")
    if isinstance(task_id, str) and re.fullmatch(r"[A-Z]+-\d+", task_id):
        task = tasks.filter(code=task_id).first()
    else:
        task = tasks.filter(pk=integer(task_id, "task", 1, 2**31 - 1)).first()
    if task is None:
        raise DomainError("This task is unavailable for your account.", 403)
    return task


def task_graph(event):
    return list(event.tasks.select_related("assignee").prefetch_related("predecessors").order_by("release", "id"))


def recent(event, timestamp):
    return timestamp is not None and 0 <= event.clock - timestamp <= 15


def projection(event, tasks=None, overrides=None):
    tasks = task_graph(event) if tasks is None else tasks
    task_by_id = {task.pk: task for task in tasks}
    edges = {task.pk: list(task.predecessors.all()) for task in tasks}
    overrides = overrides or {}
    results = {}
    visiting = set()

    def calculate(task):
        if task.pk in results:
            return results[task.pk]
        if task.pk in visiting:
            raise DomainError("This plan contains a dependency cycle.", 409)
        visiting.add(task.pk)
        parents = edges[task.pk]
        if any(parent.pk not in task_by_id for parent in parents):
            raise DomainError("This plan contains a cross-event dependency.", 409)
        parent_time = [(parent, calculate(task_by_id[parent.pk])) for parent in parents]
        missing = next(((parent, value) for parent, value in parent_time if value["finish"] is None), None)
        waiting = [parent.title for parent in parents if parent.state != State.DONE]
        duration = overrides.get(task.pk, task.duration)
        row = {"finish": None, "start": None, "reason": "", "chain": [task.title], "waiting_on": waiting}
        if task.state == State.DONE:
            row.update(finish=task.actual_finish, start=task.actual_start, reason="Confirmed finish", status="DONE")
        elif task.blocker:
            row.update(reason=task.blocker, status="BLOCKED")
        elif missing is not None:
            _, upstream = missing
            row.update(reason=upstream["reason"], chain=[*upstream["chain"], task.title], status="WAITING")
        elif task.state == State.IN_PROGRESS:
            if recent(event, task.eta_at) and task.eta is not None and task.eta >= event.clock:
                row.update(finish=task.eta, reason="Confirmed ETA")
            elif recent(event, task.progress_at) and task.actual_start is not None and task.actual_start + duration >= event.clock:
                row.update(finish=task.actual_start + duration, reason="Plan-based estimate")
            else:
                row["reason"] = f"{task.title} needs a fresh ETA"
            row.update(start=task.actual_start, status="IN_PROGRESS")
        else:
            start = max([event.clock, task.release, *[value["finish"] for _, value in parent_time]])
            binding = next((value for _, value in parent_time if value["finish"] == start), None)
            if binding:
                row["chain"] = [*binding["chain"], task.title]
            row.update(start=start, finish=start + duration, reason="Projected from plan")
            row["status"] = "WAITING" if waiting else "SCHEDULED" if task.release > event.clock else "READY"
        visiting.remove(task.pk)
        if row["finish"] is not None and row["finish"] >= 1440:
            row.update(finish=None, reason=f"{task.title} extends beyond this demo day")
        results[task.pk] = row
        return row

    for task in tasks:
        calculate(task)
    return results


def handoff_waits(event, task, forecast):
    parents = list(task.predecessors.all())
    if not parents:
        return 0, 0
    finished = [parent.actual_finish for parent in parents if parent.actual_finish is not None]
    has_open = any(parent.state != State.DONE or parent.actual_finish is None for parent in parents)
    latest_observed = max(finished, default=task.release)
    if has_open:
        latest_observed = max(latest_observed, event.clock)
    observed = max(0, latest_observed - task.release)
    if not has_open:
        return observed, observed
    ends = [forecast[parent.pk]["finish"] for parent in parents]
    projected = None if any(end is None for end in ends) else max(0, max(ends) - task.release)
    return observed, projected


def analytics_for(event, tasks):
    def summarize(rows):
        bucket = {
            "total": len(rows), "completed": 0, "waiting": 0, "blocked": 0,
            "in_progress": 0, "ready": 0, "scheduled": 0,
            "observed_wait_minutes": 0, "projected_wait_minutes": 0,
            "unknown_wait_count": 0, "unacknowledged": 0,
        }
        acknowledgements = []
        for row in rows:
            key = "completed" if row["status"] == "DONE" else row["status"].lower()
            bucket[key] += 1
            bucket["observed_wait_minutes"] += row["observed_wait_minutes"]
            if row["projected_wait_minutes"] is None:
                bucket["unknown_wait_count"] += 1
            else:
                bucket["projected_wait_minutes"] += row["projected_wait_minutes"]
            if row["ack_minutes"] is not None:
                acknowledgements.append(row["ack_minutes"])
            if row["ack_overdue"]:
                bucket["unacknowledged"] += 1
        bucket["percent_complete"] = round(bucket["completed"] * 100 / len(rows)) if rows else 0
        bucket["ack_sample_count"] = len(acknowledgements)
        bucket["ack_median_minutes"] = median(acknowledgements) if acknowledgements else None
        if bucket["unknown_wait_count"]:
            bucket["projected_wait_minutes"] = None
        return bucket

    teams = {}
    for row in tasks:
        teams.setdefault(row["team"], []).append(row)
    return {
        **summarize(tasks),
        "tracked_as_of": display_time(event.clock),
        "by_team": [{"team": team, **summarize(rows)} for team, rows in sorted(teams.items())],
    }


def primary_milestone(tasks):
    milestones = [task for task in tasks if task.is_milestone]
    return next((task for task in milestones if task.state != State.DONE), milestones[-1] if milestones else None)


def milestone_info(event, task, forecast):
    if task is None:
        return {"baseline": None, "forecast": None, "slip": None, "status": "UNKNOWN", "chain": []}
    finish = forecast[task.pk]["finish"]
    slip = finish - task.planned_finish if finish is not None else None
    if task.state == State.DONE:
        status = "DONE"
    elif event.clock > task.planned_finish:
        status = "OVERDUE"
    elif slip is None:
        status = "UNKNOWN"
    else:
        status = "AT_RISK" if slip > 0 else "ON_TRACK"
    return {
        "id": task.pk, "title": task.title, "baseline": display_time(task.planned_finish),
        "forecast": display_time(finish), "finish": display_time(finish), "slip": slip, "status": status,
        "chain": forecast[task.pk]["chain"], "reason": forecast[task.pk]["reason"],
    }


def release_info(event):
    release = ClientRelease.objects.filter(event=event).first()
    if release is None:
        return None
    return {
        "time": display_time(release.time), "title": release.title, "note": release.note,
        "next_check_in": display_time(release.next_check_in), "published_at": display_time(release.published_at),
    }


def snapshot(actor, event_id=None):
    from . import driver_checkins

    member = access(actor, event_id)
    event = member.event
    role = member.role
    result = {
        "role": role,
        "user": {"name": actor.get_full_name() or actor.username, "username": actor.username},
        "event": {"id": event.pk, "name": event.name, "venue": event.venue, "date": event.event_date.isoformat()},
        "tasks": [], "milestones": [], "audit": [], "requests": [], "assets": [], "events": [],
        "members": [], "client_release": None, "budget": None, "driver_checkins": driver_checkins.visible(member),
    }
    if role == Role.CLIENT:
        result["client_release"] = release_info(event)
        request_rows = event.requests.filter(author=actor)
    elif role == Role.MANAGER:
        request_rows = event.requests.all()
    else:
        request_rows = event.requests.none()
    result["requests"] = [
        {"id": row.pk, "note": row.note, "reply": row.reply, "status": "RESOLVED" if row.resolved else "OPEN",
         "submitted_at": display_time(row.submitted_at)}
        for row in request_rows.order_by("-id")[:20]
    ]
    if role == Role.CLIENT:
        return result

    tasks = task_graph(event)
    forecast = projection(event, tasks)
    allowed_ids = set(visible_tasks(member).values_list("id", flat=True))
    result["event"].update(clock=display_time(event.clock), revision=event.revision, plan_version=event.plan_version)
    result["revision"] = event.revision
    if role in {Role.MANAGER, Role.OWNER}:
        summary = milestone_info(event, primary_milestone(tasks), forecast)
        result["event"].update(baseline=summary["baseline"], forecast=summary["forecast"], slip=summary["slip"], status=summary["status"])
        result["milestones"] = [milestone_info(event, task, forecast) for task in tasks if task.is_milestone]
        result["forecast"] = summary
        result["client_release"] = release_info(event)
        for scope in Membership.objects.filter(user=actor, role=role).select_related("event").order_by("event_id"):
            portfolio_event = scope.event
            portfolio_tasks = tasks if portfolio_event.pk == event.pk else task_graph(portfolio_event)
            portfolio_forecast = forecast if portfolio_event.pk == event.pk else projection(portfolio_event, portfolio_tasks)
            portfolio_summary = milestone_info(portfolio_event, primary_milestone(portfolio_tasks), portfolio_forecast)
            supervisor = portfolio_event.memberships.filter(role=Role.MANAGER).select_related("user").first()
            result["events"].append({**portfolio_summary, "id": portfolio_event.pk,
                                     "name": portfolio_event.name, "venue": portfolio_event.venue,
                                     "manager": supervisor.user.get_full_name() if supervisor else ""})
    for task in tasks:
        if task.pk not in allowed_ids:
            continue
        row = forecast[task.pk]
        predecessors = list(task.predecessors.all())
        waiting_on = [
            parent.title if parent.pk in allowed_ids else f"{parent.team} handoff"
            for parent in predecessors if parent.state != State.DONE
        ]
        observed_wait, projected_wait = handoff_waits(event, task, forecast)
        ack_minutes = None
        if task.assigned_at is not None and task.acknowledged_at is not None:
            ack_minutes = max(0, task.acknowledged_at - task.assigned_at)
        result["tasks"].append({
            "id": task.pk, "code": task.code, "title": task.title, "team": task.team, "aliases": task.aliases,
            "assignee": task.assignee.username if task.assignee else None,
            "assignee_name": task.assignee.get_full_name() if task.assignee else None,
            "status": row["status"], "state": task.state, "version": task.version,
            "start": display_time(task.release), "actual_start": display_time(task.actual_start),
            "planned_finish": display_time(task.planned_finish), "forecast_finish": display_time(row["finish"]),
            "actual_finish": display_time(task.actual_finish), "eta": display_time(task.eta),
            "progress": task.progress, "assigned_at": display_time(task.assigned_at),
            "acknowledged_at": display_time(task.acknowledged_at), "ack_minutes": ack_minutes,
            "ack_overdue": task.assigned_at is not None and task.acknowledged_at is None
            and task.state == State.ASSIGNED and event.clock - task.assigned_at >= 5,
            "updated_at": display_time(task.progress_at), "duration": task.duration,
            "eta_updated_at": display_time(task.eta_at),
            "observed_wait_minutes": observed_wait, "projected_wait_minutes": projected_wait,
            "dependencies": [upstream.pk for upstream in predecessors if upstream.pk in allowed_ids],
            "waiting_on": list(dict.fromkeys(waiting_on)), "blocker": task.blocker,
            "reason": row["reason"] if role in {Role.MANAGER, Role.OWNER} or not row["waiting_on"] else "Waiting for a prerequisite",
            "is_milestone": task.is_milestone,
        })
    team_members = event.memberships.exclude(role__in=[Role.CLIENT, Role.OWNER]).select_related("user")
    if role == Role.LEAD:
        team_members = team_members.filter(team=member.team)
    elif role == Role.WORKER:
        team_members = team_members.filter(user=actor)
    result["members"] = [{"username": row.user.username, "name": row.user.get_full_name(), "team": row.team} for row in team_members]
    audit = event.audit_entries.select_related("actor", "task")
    if role in {Role.WORKER, Role.LEAD}:
        audit = audit.filter(task_id__in=allowed_ids)
    result["audit"] = [
        {"id": row.pk, "action": row.action, "actor": row.actor.get_full_name() or row.actor.username,
         "task": row.task.title if row.task else None, "time": display_time(row.event_time), "note": row.note,
         "recorded_at": row.recorded_at.isoformat(),
         **({"capture": row.input_data["_capture"]} if "_capture" in row.input_data else {})}
        for row in audit.order_by("-id")[:20]
    ]
    assets = event.assets.all()
    if role == Role.WORKER:
        assets = assets.filter(custodian=actor)
    elif role == Role.LEAD:
        assets = assets.filter(team=member.team)
    for row in assets.order_by("due_date", "due", "id"):
        due_date = row.due_date or event.event_date
        status = "CHECKED_OUT"
        if row.returned_at is not None:
            status = "RETURNED"
        elif (due_date, row.due) < (event.event_date, event.clock):
            status = "OVERDUE"
        result["assets"].append({
            "id": row.pk, "name": row.name, "team": row.team, "due": display_time(row.due),
            "due_date": due_date.isoformat(), "status": status, "returned_at": display_time(row.returned_at),
            "returned_date": row.returned_date.isoformat() if row.returned_date else None, "return_note": row.return_note,
        })
    if role in {Role.MANAGER, Role.OWNER}:
        result["analytics"] = analytics_for(event, result["tasks"])
        entries = [
            {"id": row.pk, "label": row.label, "amount": row.amount, "time": display_time(row.recorded_at),
             "paid_at": display_time(row.paid_at)}
            for row in event.budget_entries.order_by("id")
        ]
        committed = sum(entry["amount"] for entry in entries)
        paid = sum(entry["amount"] for entry in entries if entry["paid_at"] is not None)
        result["budget"] = {"approved_total": event.budget_total, "committed": committed, "paid": paid,
                            "remaining": event.budget_total - committed, "entries": entries}
    result["activity"] = result["audit"]
    result["rentals"] = result["assets"]
    return result


def action_permission(member, action, *, reviewing=False):
    if reviewing:
        from . import driver_checkins

        if (action == driver_checkins.REQUEST and member.role == Role.CLIENT
                or action == driver_checkins.REPLY and member.role == Role.WORKER):
            return
    if action == "request" and member.role == Role.CLIENT:
        return
    if member.role == Role.MANAGER and action in MANAGER_ACTIONS:
        return
    if member.role in {Role.WORKER, Role.LEAD} and action in TASK_ACTIONS - {"assign", "correct_eta"}:
        return
    if member.role == Role.LEAD and action in {"assign", "asset_return"}:
        return
    if member.role == Role.WORKER and action == "asset_return":
        return
    raise DomainError("This action is unavailable for your role.", 403)


def _task_change(member, action, data):
    task = task_lookup(member, data.get("task_id"))
    event = member.event
    note = clean_text(data.get("note", ""), limit=240)
    expected = data.get("version")
    if expected is not None and integer(expected, "task version", 1, 2**31 - 1) != task.version:
        raise DomainError("The task changed. Review the current status before confirming.", 409)
    if task.state == State.DONE:
        raise DomainError("This task already has a confirmed finish.", 409)

    if action == "assign":
        wanted = clean_text(data.get("assignee", ""), limit=150, required=True)
        target = event.memberships.filter(user__username=wanted, team=task.team).exclude(role__in=[Role.OWNER, Role.CLIENT]).first()
        if target is None:
            raise DomainError("Choose an authorised assignee from this team.", 403)
        task.assignee = target.user
        task.assigned_at = event.clock
        task.acknowledged_at = None
        detail = f"Assigned to {target.user.get_full_name() or target.user.username}"
    elif action == "ack":
        if task.assignee_id != member.user_id:
            raise DomainError("The assignee must acknowledge this task.", 403)
        if task.acknowledged_at is not None:
            raise DomainError("This assignment is already acknowledged.", 409)
        task.acknowledged_at = event.clock
        detail = "Assignment acknowledged"
    elif action in {"start", "done"}:
        if task.is_milestone and member.role != Role.MANAGER:
            raise DomainError("The manager confirms milestones.", 403)
        relayed = task.assignee_id != member.user_id
        if relayed and not note:
            raise DomainError("Add the reason for reporting on behalf of the assignee.")
        if task.acknowledged_at is None and not relayed and not task.is_milestone:
            raise DomainError("Acknowledge this assignment first.", 409)
        if task.release > event.clock or task.blocker or task.predecessors.exclude(state=State.DONE).exists():
            raise DomainError("The release time, blocker or prerequisite still holds this task.", 409)
        if action == "start":
            if task.state != State.ASSIGNED or task.is_milestone:
                raise DomainError("Only a ready task can be started.", 409)
            task.state = State.IN_PROGRESS
            task.actual_start = event.clock
            detail = "Work started"
        else:
            task.state = State.DONE
            task.actual_finish = event.clock
            task.progress = 100
            task.eta = None
            task.eta_at = None
            detail = "Completion confirmed"
        task.progress_at = event.clock
    elif action in {"update", "correct_eta"}:
        if task.state != State.IN_PROGRESS:
            raise DomainError("Start the task before reporting progress or an ETA.", 409)
        if action == "correct_eta" and not note:
            raise DomainError("Add a reason for the correction.")
        if action == "correct_eta" and not data.get("eta"):
            raise DomainError("Enter the corrected ETA.")
        if not data.get("eta") and data.get("progress") is None and not note:
            raise DomainError("Add an ETA, progress percentage or progress note.")
        previous = display_time(task.eta)
        if data.get("eta"):
            eta = time_value(data["eta"], "ETA")
            if eta < event.clock:
                raise DomainError("Enter an ETA at or after the current event time.")
            task.eta = eta
            task.eta_at = event.clock
        if data.get("progress") is not None:
            task.progress = integer(data["progress"], "progress", 0, 99)
        task.progress_at = event.clock
        detail = f"ETA corrected from {previous or 'unknown'} to {display_time(task.eta)}" if action == "correct_eta" else "Progress confirmed"
        if action == "update" and data.get("eta"):
            detail = f"ETA confirmed for {display_time(task.eta)} IST"
    elif action == "block":
        task.blocker = clean_text(note, required=True)
        detail = "Blocker reported"
    else:
        if not task.blocker:
            raise DomainError("There is no active blocker to clear.", 409)
        task.blocker = ""
        detail = "Blocker cleared"

    task.version += 1
    task.save()
    return task, detail, note


def _preview(member, data):
    event = member.event
    task = task_lookup(member, data.get("task_id"))
    duration = integer(data.get("duration", data.get("duration_minutes")), "duration in minutes", 1, 240)
    if task.state != State.ASSIGNED or task.is_milestone:
        raise DomainError("Only an unstarted task can be adjusted in a preview.", 409)
    tasks = task_graph(event)
    milestone = primary_milestone(tasks)
    live = milestone_info(event, milestone, projection(event, tasks))
    simulated = milestone_info(event, milestone, projection(event, tasks, {task.pk: duration}))
    return {
        "task_id": task.pk, "task": task.title, "duration": duration, "baseline": live["baseline"],
        "forecast": simulated["forecast"], "live": live["forecast"], "slip": simulated["slip"],
        "revision": event.revision, "plan_version": event.plan_version,
    }


def _release(member, data):
    event = member.event
    next_check_in = data.get("next_check_in")
    next_time = time_value(next_check_in, "Next check-in") if next_check_in else None
    if next_time is not None and next_time < event.clock:
        raise DomainError("Choose a next check-in at or after the event clock.")
    note = clean_text(data.get("note", ""), limit=280)
    tasks = task_graph(event)
    task = primary_milestone(tasks)
    if task is None:
        raise DomainError("Add a milestone before publishing.", 409)
    finish = projection(event, tasks)[task.pk]["finish"]
    ClientRelease.objects.update_or_create(event=event, defaults={
        "title": task.title, "time": finish, "note": note, "published_at": event.clock, "next_check_in": next_time,
    })
    published_time = display_time(finish)
    summary = f"{task.title} published for {published_time} IST." if published_time else "Milestone time published as unverified."
    return None, "Client update published", f"{summary} {note}".strip()[:400]


def _client_request(member, action, data):
    event = member.event
    note = clean_text(data.get("note", ""), limit=400, required=True)
    if action == "request":
        ClientRequest.objects.create(event=event, author=member.user, note=note, submitted_at=event.clock)
        return None, "Request sent to the manager", "Client request submitted"
    row = event.requests.filter(pk=integer(data.get("request_id"), "request", 1, 2**31 - 1)).first()
    if row is None:
        raise DomainError("This request is unavailable.", 403)
    if row.resolved:
        raise DomainError("This request already has a response.", 409)
    row.reply = note
    row.resolved = True
    row.save(update_fields=["reply", "resolved"])
    return None, "Reply shared with the client", "Client request resolved"


def _asset_return(member, data):
    assets = member.event.assets.all()
    if member.role == Role.LEAD:
        assets = assets.filter(team=member.team)
    elif member.role == Role.WORKER:
        assets = assets.filter(custodian=member.user)
    asset = assets.filter(pk=integer(data.get("asset_id"), "asset", 1, 2**31 - 1)).first()
    if asset is None:
        raise DomainError("This asset is unavailable.", 403)
    if asset.returned_at is not None:
        raise DomainError("This asset already has a recorded return.", 409)
    note = clean_text(data.get("note", ""))
    asset.returned_at = member.event.clock
    asset.returned_date = member.event.event_date
    asset.return_note = note
    asset.save(update_fields=["returned_at", "returned_date", "return_note"])
    return None, f"{asset.name} marked returned", note


def _budget_entry(member, data):
    event = member.event
    label = clean_text(data.get("label", data.get("note", "")), limit=100, required=True)
    amount = integer(data.get("amount"), "amount in rupees", 1, 10**8)
    existing = sum(event.budget_entries.values_list("amount", flat=True))
    if existing + amount > event.budget_total:
        raise DomainError("That commitment would exceed the approved budget.", 409)
    BudgetEntry.objects.create(event=event, label=label, amount=amount, recorded_at=event.clock)
    return None, "Budget commitment recorded", f"{label} · ₹{amount:,}"


def _budget_pay(member, data):
    entry_id = integer(data.get("entry_id"), "budget entry", 1, 2**31 - 1)
    entry = member.event.budget_entries.filter(pk=entry_id).first()
    if entry is None:
        raise DomainError("This budget entry is unavailable.", 403)
    if entry.paid_at is not None:
        raise DomainError("This budget entry is already marked paid.", 409)
    entry.paid_at = member.event.clock
    entry.save(update_fields=["paid_at"])
    return None, "Budget entry marked paid", f"{entry.label} · ₹{entry.amount:,}"


def _check_revision(event, value):
    if integer(value, "plan revision", 1, 2**31 - 1) != event.revision:
        raise DomainError("The plan changed. Open a new preview to continue.", 409)


def _mutate(member, action, data):
    event = member.event
    if action in TASK_ACTIONS:
        return _task_change(member, action, data)
    if action == "apply_preview":
        _check_revision(event, data.get("revision"))
        preview = _preview(member, data)
        task = task_lookup(member, preview["task_id"])
        task.duration = preview["duration"]
        task.version += 1
        task.save(update_fields=["duration", "version"])
        event.plan_version += 1
        note = clean_text(data.get("note", "")) or f"{task.title} changed to {task.duration} minutes"
        return task, "New plan applied", note
    if action == "publish":
        _check_revision(event, data.get("revision"))
        return _release(member, data)
    if action in {"request", "request_resolve"}:
        if action == "request" and member.role != Role.CLIENT:
            raise DomainError("Use the client account to send a request.", 403)
        return _client_request(member, action, data)
    if action == "asset_return":
        return _asset_return(member, data)
    if action == "budget_add":
        return _budget_entry(member, data)
    if action == "budget_pay":
        return _budget_pay(member, data)
    if action == "advance_clock":
        minutes = integer(data.get("minutes"), "minutes", 1, 120)
        if event.clock + minutes >= 1440:
            raise DomainError("The demo clock cannot advance to a new day.")
        event.clock += minutes
        return None, "Demo clock advanced", display_time(event.clock)
    raise DomainError("This action is unavailable.")


def _lock_event(member):
    member.event = Event.objects.select_for_update().get(pk=member.event_id)
    return member.event


def _write_action(member, action, data, *, proposal=None):
    event = member.event
    key = clean_text(data.get("idempotency_key", ""), limit=72) or None
    if key:
        prior = event.audit_entries.filter(actor=member.user, idempotency_key=key).first()
        if prior:
            if prior.input_data != data:
                raise DomainError("That confirmation key was already used for another update.", 409)
            return "Already saved"
    from . import driver_checkins

    if proposal is not None and action == driver_checkins.REQUEST:
        task, message, note = driver_checkins.request_checkin(member, data)
    elif proposal is not None and action == driver_checkins.REPLY:
        task, message, note = driver_checkins.reply_to_checkin(member, data, proposal)
    else:
        task, message, note = _mutate(member, action, data)
    audit_note = f"{message}. {note}" if action == "correct_eta" else note or message
    AuditEntry.objects.create(event=event, actor=member.user, action=action, task=task,
                              event_time=event.clock, note=audit_note, idempotency_key=key, input_data=data)
    event.revision += 1
    event.save(update_fields=["revision", "plan_version", "clock"])
    return message


def perform_action(actor, data):
    data = {key: value for key, value in data.items() if not key.startswith("_")}
    member = access(actor, data.get("event_id"))
    action = data.get("action")
    if not isinstance(action, str):
        raise DomainError("Choose an action.")
    action_permission(member, action)
    if action == "preview":
        return {"ok": True, "preview": _preview(member, data), "snapshot": snapshot(actor, member.event_id)}
    with transaction.atomic():
        _lock_event(member)
        message = _write_action(member, action, data)
    return {"ok": True, "message": message, "snapshot": snapshot(actor, member.event_id)}


def log_exchange(actor, event_id, kind, capture, response="", task_id=None):
    member = access(actor, event_id)
    task = task_lookup(member, task_id) if task_id is not None else None
    AuditEntry.objects.create(
        event=member.event, actor=actor, task=task, action=kind, event_time=member.event.clock,
        note=response[:400], input_data={"_capture": capture},
    )


def propose(actor, action, data, capture, expected_revision=None):
    from . import driver_checkins

    member = access(actor, data.get("event_id"))
    action_permission(member, action, reviewing=True)
    if expected_revision is not None and expected_revision != member.event.revision:
        raise DomainError("The plan changed while preparing this update. Review it and try again.", 409)
    if action in TASK_ACTIONS or action in {"apply_preview", driver_checkins.REPLY}:
        task = task_lookup(member, data.get("task_id"))
        data = {**data, "task_id": task.pk, "version": task.version}
    row = Proposal.objects.create(event=member.event, actor=actor, action=action,
                                  data={**data, "_capture": capture, "action": action}, base_revision=member.event.revision)
    public_data = {key: value for key, value in data.items() if not key.startswith("_")}
    return {"ok": True, "proposal_id": row.pk, "proposal": {**public_data, "action": action, "id": row.pk}}


def confirm(actor, data):
    from . import driver_checkins

    proposal_id = integer(data.get("proposal_id"), "proposal", 1, 2**31 - 1)
    pending = Proposal.objects.filter(pk=proposal_id, actor=actor).first()
    if pending is None:
        raise DomainError("This proposal is unavailable.", 403)
    member = access(actor, pending.event_id)
    with transaction.atomic():
        event = _lock_event(member)
        row = Proposal.objects.select_for_update().get(pk=pending.pk)
        action_permission(member, row.action, reviewing=True)
        edits = {key: data[key] for key in EDITABLE_PROPOSAL_FIELDS if key in data}
        proposal = {**row.data, **edits}
        if row.resolved_at is not None:
            if row.confirmed_data != proposal:
                raise DomainError("This proposal is already confirmed with different details.", 409)
            message = "Already saved"
        else:
            expired = timezone.now() > row.created_at + timedelta(minutes=5)
            changed = row.action not in {"request", driver_checkins.REQUEST} and row.base_revision != event.revision
            if expired or changed:
                raise DomainError("This proposal is out of date. Review the latest plan and try again.", 409)
            message = _write_action(member, row.action, proposal, proposal=row)
            row.resolved_at = timezone.now()
            row.confirmed_data = proposal
            row.save(update_fields=["resolved_at", "confirmed_data"])
            InputJournalEntry.objects.filter(proposal=row).update(
                status=InputJournalEntry.Status.CONFIRMED, summary=message[:400], confirmed_at=row.resolved_at,
            )
    updated = snapshot(actor, member.event_id)
    result = {"ok": True, "message": message, "snapshot": updated}
    if reply_language := row.data.get("_reply_language") or row.data.get("_next_task_language"):
        result["language"] = reply_language
    if next_language := row.data.get("_next_task_language"):
        result["answer"] = next_task_answer(updated, next_language)
    return result


def next_task_answer(data, language="en-IN"):
    tasks = [task for task in data["tasks"] if task["status"] != "DONE"]
    if not tasks:
        return {
            "en-IN": "There are no unfinished tasks in your current assignments.",
            "hi-IN": "आपका कोई सौंपा गया काम बाकी नहीं है।",
            "hi-en": "आपके assigned tasks में कोई काम बाकी नहीं है।",
            "bn-IN": "আপনাকে দেওয়া কাজগুলির মধ্যে আর কোনো কাজ বাকি নেই।",
        }[language]
    ready = next((task for task in tasks if task["status"] == "READY"), None)
    if ready:
        title = ready["title"]
        if ready["acknowledged_at"]:
            return {
                "en-IN": f"Start {title} next. It is ready.",
                "hi-IN": f"अब {title} शुरू करें। यह काम तैयार है।",
                "hi-en": f"{title} ready है। अब इसे शुरू करें।",
                "bn-IN": f"এবার {title} শুরু করুন। কাজটি প্রস্তুত।",
            }[language]
        return {
            "en-IN": f"Acknowledge {title} next. It is ready.",
            "hi-IN": f"{title} तैयार है। पहले पुष्टि करें कि आपको यह काम मिल गया है।",
            "hi-en": f"{title} ready है। पहले इस task को acknowledge करें।",
            "bn-IN": f"{title} প্রস্তুত। আগে জানিয়ে দিন যে কাজটি পেয়েছেন।",
        }[language]
    active = next((task for task in tasks if task["status"] == "IN_PROGRESS"), None)
    if active:
        title = active["title"]
        return {
            "en-IN": f"Continue {title}. It is already in progress.",
            "hi-IN": f"{title} पर काम चल रहा है। इसे जारी रखें।",
            "hi-en": f"{title} अभी in progress है। इस पर काम जारी रखें।",
            "bn-IN": f"{title} চলছে। কাজটি চালিয়ে যান।",
        }[language]
    upcoming = tasks[0]
    title = upcoming["title"]
    if upcoming["waiting_on"]:
        waiting = ", ".join(upcoming["waiting_on"])
        return {
            "en-IN": f"{title} is next and waits for {waiting}.",
            "hi-IN": f"अगला काम {title} है। इसके लिए {waiting} का इंतज़ार है।",
            "hi-en": f"आपका next task {title} है। अभी {waiting} का इंतज़ार है।",
            "bn-IN": f"পরের কাজ {title}। এটি {waiting}-এর জন্য অপেক্ষা করছে।",
        }[language]
    if upcoming["status"] == "BLOCKED":
        return {
            "en-IN": f"{title} is next and has a blocker. Check with your lead.",
            "hi-IN": f"अगला काम {title} है। इसमें रुकावट है। अपने टीम लीड से पूछें।",
            "hi-en": f"आपके next task {title} में blocker है। अपने team lead से पूछें।",
            "bn-IN": f"পরের কাজ {title}। এতে বাধা আছে। আপনার দলের প্রধানকে জিজ্ঞেস করুন।",
        }[language]
    start = upcoming["start"]
    return {
        "en-IN": f"{title} is next and scheduled to start at {start} IST.",
        "hi-IN": f"अगला काम {title} है। इसे {start} बजे शुरू करना है।",
        "hi-en": f"आपका next task {title} है। इसका planned start {start} बजे है।",
        "bn-IN": f"পরের কাজ {title}। এটি {start} টায় শুরু হওয়ার কথা।",
    }[language]


def remaining_minutes(snapshot, task):
    forecast = task["forecast_finish"]
    clock = snapshot["event"]["clock"]
    return max(0, time_value(forecast) - time_value(clock)) if forecast and clock else None


def answer(actor, text, event_id=None):
    data = snapshot(actor, event_id)
    cleaned = text.casefold()
    if data["role"] == Role.CLIENT:
        release = data["client_release"]
        if release is None:
            return "Your manager has not published a milestone update yet."
        if not release["time"]:
            return f"The latest published update has no confirmed time for {release['title']}. {release['note']}".strip()
        return f"The latest published update has {release['title']} at {release['time']} IST. {release['note']}".strip()
    if data["budget"] is not None and any(word in cleaned for word in ("budget", "spend", "spent")):
        budget = data["budget"]
        return (f"₹{budget['committed']:,} is committed, including ₹{budget['paid']:,} marked paid. "
                f"₹{budget['remaining']:,} remains of the approved budget.")
    if "asset" in cleaned or "rental" in cleaned:
        active = [asset["name"] for asset in data["assets"] if asset["status"] != "RETURNED"]
        return f"Still checked out: {', '.join(active)}." if active else "No visible rentals are checked out."
    if data["role"] in {Role.WORKER, Role.LEAD} and any(
        phrase in cleaned for phrase in ("next", "agla", "अगला", "পরের")
    ):
        return next_task_answer(data)
    if data.get("forecast"):
        forecast = data["forecast"]
        if not forecast["forecast"]:
            return f"The milestone forecast is unknown. {forecast.get('reason') or 'A confirmed estimate is needed.'}"
        delay = forecast["slip"]
        difference = f"{delay} minutes late" if delay > 0 else f"{-delay} minutes early" if delay < 0 else "on plan"
        chain = " → ".join(forecast["chain"])
        return f"{forecast['title']} is expected at {forecast['forecast']} IST, {difference}. {chain}. Checked at {data['event']['clock']} IST."
    if not data["tasks"]:
        return "There are no tasks in your current assignment."
    return " ".join(f"{task['title']}: {task['status'].lower().replace('_', ' ')}."
                    + (f" Waiting for {', '.join(task['waiting_on'])}." if task["waiting_on"] else "")
                    + (f" Forecast {task['forecast_finish']} IST." if task['forecast_finish'] else "")
                    for task in data["tasks"][:4])
