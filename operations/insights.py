"""Read-only event reports, with optional model routing for questions."""

import json
import os
import re

from django.db import transaction

from . import driver_checkins, services, speech

Role = services.Role
State = services.State
display_time = services.display_time

INSIGHTS_ROLES = {Role.OWNER, Role.MANAGER, Role.CLIENT}
OPERATIONS_REPORTS = ("progress", "waits", "timetable", "bottleneck", "scenario", "unknown")
PUBLISHED_REPORTS = ("milestone", "timetable", "requests", "unknown")


def _member(actor, event_id):
    member = services.access(actor, event_id)
    if member.role not in INSIGHTS_ROLES:
        raise services.DomainError("Insights are unavailable for this role.", 403)
    return member


def _event_details(event):
    return {"id": event.pk, "name": event.name, "date": event.event_date.isoformat()}


def _timetable_row(task, team, status, planned=None, projected=None, actual=None):
    return {
        "task": task, "team": team, "status": status,
        "planned_finish": planned, "forecast_finish": projected, "actual_finish": actual,
    }


def _published_dashboard(member):
    latest = services.release_info(member.event)
    timetable = []
    milestone = None
    if latest:
        milestone = {
            "title": latest["title"], "planned": None, "forecast": latest["time"],
            "delay_minutes": None, "status": "PUBLISHED",
            "note": latest["note"], "next_check_in": latest["next_check_in"],
            "published_at": latest["published_at"],
        }
        timetable.append(_timetable_row(latest["title"], None, "PUBLISHED", projected=latest["time"]))
        if latest["next_check_in"]:
            timetable.append(_timetable_row("Next check-in", None, "PUBLISHED", projected=latest["next_check_in"]))
    requests = [
        {
            "id": row.pk, "question": row.note, "reply": row.reply,
            "status": "RESOLVED" if row.resolved else "OPEN",
            "submitted_at": display_time(row.submitted_at),
        }
        for row in member.event.requests.filter(author=member.user).order_by("-pk")[:20]
    ]
    return {
        "scope": "published", "event": _event_details(member.event), "metrics": None,
        "milestone": milestone, "bottleneck": None, "teams": [], "timetable": timetable, "requests": requests,
    }


def _task_stats(event, task, forecast):
    observed_wait, projected_wait = services.handoff_waits(event, task, forecast)
    acknowledged = task.assigned_at is not None and task.acknowledged_at is not None
    return {
        "team": task.team, "status": forecast[task.pk]["status"],
        "observed_wait_minutes": observed_wait, "projected_wait_minutes": projected_wait,
        "ack_minutes": max(0, task.acknowledged_at - task.assigned_at) if acknowledged else None,
        "ack_overdue": (
            task.assigned_at is not None and task.acknowledged_at is None
            and task.state == State.ASSIGNED and event.clock - task.assigned_at >= 5
        ),
    }


def _display_metrics(metrics):
    return {
        **metrics,
        "remaining": metrics["total"] - metrics["completed"],
        "completion_percent": metrics["percent_complete"],
    }


def _milestone_path(milestone, forecast):
    # Follow the dependency selected by the schedule calculation. Task titles in
    # the plan may repeat, so match the timing and edges as well as the name.
    node = milestone
    path = [node]
    while len(forecast[node.pk]["chain"]) > 1:
        expected_chain = forecast[node.pk]["chain"][:-1]
        upstream = next(
            parent for parent in node.predecessors.all()
            if forecast[parent.pk]["chain"] == expected_chain
            and forecast[parent.pk]["finish"] == forecast[node.pk]["start"]
        )
        node = upstream
        path.insert(0, node)
    return path


def _bottleneck_source(event, task, reason):
    saved = event.audit_entries.filter(task=task).select_related("actor")
    if task.blocker:
        saved = saved.filter(action="block", input_data__note=task.blocker)
    elif reason == "Confirmed ETA":
        eta = display_time(task.eta)
        saved = saved.filter(
            action__in=("update", "correct_eta", driver_checkins.REPLY), event_time=task.eta_at,
            input_data__eta__in={eta, eta.removeprefix("0")},
        )
    else:
        return None
    entry = saved.order_by("-pk").first()
    if entry is None:
        return None
    return {
        "note": entry.input_data.get("note") or None,
        "actor": entry.actor.get_full_name() or entry.actor.username,
        "event_time": display_time(entry.event_time), "recorded_at": entry.recorded_at.isoformat(),
    }


def _bottleneck(event, tasks, milestone, forecast):
    path = _milestone_path(milestone, forecast) if milestone and milestone.state != State.DONE else []
    task = next((row for row in path if row.state != State.DONE), None)
    if task is None:
        task = next((row for row in tasks if forecast[row.pk]["status"] == "BLOCKED"), None)
        if task is None:
            return None
        path = [task]
    row = forecast[task.pk]
    if task == milestone and row["finish"] is not None:
        return None
    return {
        "task_id": task.pk, "title": task.title, "team": task.team,
        "reason": row["reason"], "status": row["status"],
        "forecast_finish": display_time(row["finish"]),
        "chain": [item.title for item in path],
        "immediate_dependents": [item.title for item in tasks if task in item.predecessors.all()],
        "source": _bottleneck_source(event, task, row["reason"]),
    }


def _operations_dashboard(event, tasks, forecast):
    work = [task for task in tasks if not (task.is_milestone and task.duration == 0)]
    analytics = services.analytics_for(event, [_task_stats(event, task, forecast) for task in work])
    team_stats = analytics.pop("by_team")
    milestone = services.primary_milestone(tasks)
    current = services.milestone_info(event, milestone, forecast)
    return {
        "scope": "operations",
        "event": {**_event_details(event), "clock": display_time(event.clock), "revision": event.revision},
        "metrics": _display_metrics(analytics),
        "milestone": {
            "title": current["title"], "planned": current["baseline"], "forecast": current["forecast"],
            "delay_minutes": current["slip"], "status": current["status"], "reason": current["reason"],
        } if milestone else None,
        "bottleneck": _bottleneck(event, tasks, milestone, forecast),
        "teams": [_display_metrics(team) for team in team_stats],
        "timetable": [
            {
                **_timetable_row(
                    task.title, task.team, forecast[task.pk]["status"], display_time(task.planned_finish),
                    display_time(forecast[task.pk]["finish"]), display_time(task.actual_finish),
                ),
                "release_at": display_time(task.release),
                "forecast_start": display_time(forecast[task.pk]["start"]),
                "actual_start": display_time(task.actual_start),
            }
            for task in tasks
        ],
    }


def _report_data(actor, event_id):
    # Operational writes lock this row. Read the clock and the dependency graph
    # under the same lock so that a report does not span two plan revisions.
    with transaction.atomic():
        member = _member(actor, event_id)
        if member.role == Role.CLIENT:
            return _published_dashboard(member), None, [], {}
        event = services._lock_event(member)
        tasks = services.task_graph(event)
        forecast = services.projection(event, tasks)
        return _operations_dashboard(event, tasks, forecast), event, tasks, forecast


def dashboard(actor, event_id=None):
    return _report_data(actor, event_id)[0]


def _model_route(provider, question, reports):
    """The model selects a report. It receives no event records or write access."""
    schema = {
        "type": "object", "properties": {"report": {"type": "string", "enum": list(reports)}},
        "required": ["report"], "additionalProperties": False,
    }
    instructions = (
        "Classify this field coordination question into one of the supplied report names. "
        "Support Hindi, English and mixed language. Return only a valid JSON object with a report field. "
        "progress means task counts or completion, waits means dependency waiting or operational efficiency, "
        "timetable means schedule, timings or milestones over time, bottleneck means current blocking cause, "
        "scenario means speeding up or a what-if, milestone means the last published update, and "
        "requests means the client's own requests and replies. These are read-only reports. "
        "Choose unknown for unrelated questions, requests to change records, or data outside the allowed reports."
    )
    message = json.dumps({"question": question, "allowed_reports": reports}, ensure_ascii=False)
    if provider == "gemini":
        model = os.getenv("GEMINI_TEXT_MODEL", "gemini-3.8-flash")
        response = speech._post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            {
                "systemInstruction": {"parts": [{"text": instructions}]},
                "contents": [{"parts": [{"text": message}]}],
                "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": schema},
            },
            {"x-goog-api-key": speech._key(provider)},
        )
        payload = response["candidates"][0]["content"]["parts"][0]["text"]
    else:
        if provider == "sarvam":
            url = f"{speech._SARVAM}/v1/chat/completions"
            model = os.getenv("SARVAM_TEXT_MODEL", "sarvam-105b")
            headers = {"api-subscription-key": speech._key(provider)}
        else:
            url = "https://api.openai.com/v1/chat/completions"
            model = os.getenv("OPENAI_TEXT_MODEL", "gpt-5.4-mini")
            headers = {"Authorization": f"Bearer {speech._key(provider)}"}
        response = speech._post(url, {
            "model": model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": message},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "insight_report", "strict": True, "schema": schema},
            },
        }, headers)
        payload = response["choices"][0]["message"]["content"]
    result = json.loads(payload)
    if isinstance(result, dict) and set(result) == {"report"} and result["report"] in reports:
        return result["report"]
    return "unknown"


def _contains(text, *phrases):
    return any(phrase in text for phrase in phrases)


def _rule_route(text, published):
    if published:
        if _contains(text, "request", "replied", "reply", "अनुरोध"):
            return "requests"
        if speech.check_in_question(text) or _contains(text, "timetable", "schedule", "समय", "कब"):
            return "timetable"
        if _contains(text, "update", "milestone", "latest", "status", "next", "अपडेट", "आगे"):
            return "milestone"
        return "unknown"

    if _contains(text, "what if", "faster", "speed up", "minutes earlier", "recover time", "jaldi", "जल्दी"):
        return "scenario"
    if _contains(text, "timetable", "timeline", "schedule", "on time", "when", "समय सारणी", "कब"):
        return "timetable"
    if _contains(text, "bottleneck", "lagging", "holding", "blocked", "delay", "blocker", "अटका", "देरी"):
        return "bottleneck"
    if _contains(text, "wait", "efficien", "effectiveness", "handoff", "इंतज़ार"):
        return "waits"
    if _contains(
        text, "progress", "complete", "completion", "done", "work left", "work is left",
        "remaining", "status", "kitna", "bacha", "कितना", "बाकी", "पूरा", "प्रगति",
    ):
        return "progress"
    return "unknown"


def _route(question, published, *, local_only=False):
    reports = PUBLISHED_REPORTS if published else OPERATIONS_REPORTS
    fallback = _rule_route(question.casefold(), published)
    provider = "rules" if local_only else speech.provider_status()["text"]
    if provider != "rules":
        try:
            report = _model_route(provider, question, reports)
            if report in reports and report != "unknown":
                return report, "ai"
        except (speech.SpeechError, KeyError, IndexError, TypeError, ValueError):
            pass
    return fallback, "rules"


def _result(answer, mode, title, view="summary", **presentation):
    return {"answer": answer, "insight": {"view": view, "title": title, "mode": mode, **presentation}}


def _published_answer(data, report, mode):
    milestone = data["milestone"]
    if report == "requests":
        open_count = sum(row["status"] == "OPEN" for row in data["requests"])
        resolved = len(data["requests"]) - open_count
        return _result(
            f"Your latest requests include {open_count} open and {resolved} with a reply.",
            mode, "Your requests", requests=data["requests"],
        )
    if report == "unknown":
        return _result(
            "Ask for your latest published milestone, the next check-in, or the status of your own requests.",
            mode, "Your published information",
        )
    if milestone is None:
        return _result("Your manager has not published a milestone yet.", mode, "Published milestone")
    timing = f" is published for {milestone['forecast']} IST." if milestone["forecast"] else " has no published time yet."
    answer = f"{milestone['title']}{timing}"
    if milestone["next_check_in"]:
        answer += f" The next check-in is {milestone['next_check_in']} IST."
    if milestone["note"]:
        answer += f" {milestone['note']}"
    if report == "timetable":
        return _result(answer, mode, "Published timetable", "timetable", rows=data["timetable"])
    return _result(answer, mode, "Latest published milestone")


def _times_summary(data):
    milestone = data["milestone"]
    if milestone is None:
        return "There is no milestone in this event plan."
    if milestone["forecast"] is None:
        return f"{milestone['title']} has no confirmed finish or usable forecast. {milestone['reason']}."
    if milestone["status"] == "DONE":
        return f"{milestone['title']} finished at {milestone['forecast']} IST."
    delay = milestone["delay_minutes"]
    if delay > 0:
        difference = f", {delay} minutes after plan"
    elif delay < 0:
        difference = f", {-delay} minutes ahead of plan"
    else:
        difference = ", in line with the plan"
    return f"{milestone['title']} is projected for {milestone['forecast']} IST{difference}."


def _matches_label(text, label):
    return bool(re.search(r"(?<!\w)" + re.escape(label.casefold()) + r"(?!\w)", text))


def _task_timing(task, row, question):
    asking_start = any(_matches_label(question, verb) for verb in ("start", "starts", "begin", "begins"))
    if asking_start:
        if row["actual_start"]:
            return f"{task.title} started at {row['actual_start']} IST."
        if row["forecast_start"]:
            return f"{task.title} is projected to start at {row['forecast_start']} IST."
        return f"{task.title} has no usable start forecast yet."
    if row["actual_finish"]:
        return f"{task.title} finished at {row['actual_finish']} IST."
    if row["forecast_finish"]:
        return f"{task.title} is projected to finish at {row['forecast_finish']} IST."
    return f"{task.title} has no usable finish forecast yet."


def _timetable_answer(question, data, tasks, named_teams, mode):
    team_names = {row["team"] for row in named_teams}
    scoped = [(task, row) for task, row in zip(tasks, data["timetable"]) if not team_names or task.team in team_names]
    named = [
        (task, row) for task, row in scoped
        if any(_matches_label(question, label) for label in [task.title, task.code] if label)
    ]
    if not named and _contains(question, "what time", "when", "due", "कब"):
        named = [
            (task, row) for task, row in scoped
            if any(_matches_label(question, alias) for alias in task.aliases if isinstance(alias, str) and alias)
        ]
    answer = _task_timing(*named[0], question) if len(named) == 1 else _times_summary(data)
    return _result(answer, mode, "Event timetable", "timetable", rows=[row for _, row in (named or scoped)])


def _scenario(question, data, event, tasks, forecast, mode):
    milestone = services.primary_milestone(tasks)
    if milestone is None or milestone.state == State.DONE:
        return _result(
            "There is no upcoming milestone to simulate. Add one to compare alternative schedules.",
            mode, "Schedule what-if",
        )
    live_finish = forecast[milestone.pk]["finish"]
    if live_finish is None:
        return _result(
            f"{_times_summary(data)} Verify that input before estimating how much time can be saved.",
            mode, "Schedule what-if",
        )

    named = [
        task for task in tasks
        if any(_matches_label(question, label) for label in [task.title, task.code, *task.aliases] if isinstance(label, str) and label)
    ]
    requested_duration = re.search(r"(?<!\w)(\d{1,3})\s*(?:minutes?|mins?|मिनट)(?!\w)", question)
    if requested_duration and len(named) != 1:
        return _result(
            "Name one unstarted task and its proposed duration, for example, “What if couple portraits take 5 minutes?”",
            mode, "Schedule what-if",
        )
    candidates = [
        task for task in (named or _milestone_path(milestone, forecast))
        if task.state == State.ASSIGNED and not task.is_milestone and not task.blocker and task.duration > 1
    ]
    if not candidates:
        return _result(
            "There is no unstarted task I can shorten on the current milestone path. Check for a confirmed ETA or review the plan.",
            mode, "Schedule what-if",
        )
    scenarios = []
    for task in candidates:
        duration = int(requested_duration[1]) if requested_duration else (task.duration + 1) // 2
        if not 0 < duration < task.duration:
            continue
        finish = services.projection(event, tasks, {task.pk: duration})[milestone.pk]["finish"]
        if finish is not None:
            scenarios.append((live_finish - finish, task, duration, finish))
    best = max(scenarios, key=lambda row: row[0], default=None)
    if best is None:
        return _result(
            "I need a shorter, positive duration for an unstarted task to estimate time gained.",
            mode, "Schedule what-if",
        )
    recovery, task, duration, finish = best
    if recovery:
        action = f"Try a {duration}-minute slot for {task.title} if the {task.team} team can deliver it."
        impact = (
            f"{milestone.title} would move from {display_time(live_finish)} to {display_time(finish)} IST "
            f"in this simulation, recovering {recovery} minutes."
        )
    else:
        action = f"I tested a {duration}-minute slot for {task.title}."
        impact = f"The simulated change leaves {milestone.title} at {display_time(finish)} IST."
    return _result(
        f"{action} {impact} The live plan stays as it is.",
        mode, "Schedule what-if",
        scenario={
            "action": action, "task": task.title, "milestone": milestone.title,
            "baseline": display_time(live_finish), "forecast": display_time(finish),
            "recovery_minutes": recovery, "duration_before": task.duration, "duration_after": duration,
        },
    )


def _operations_answer(question, data, event, tasks, forecast, report, mode):
    teams = data["teams"]
    named_teams = [row for row in teams if row["team"] and _matches_label(question, row["team"])]
    teams = named_teams or teams
    if report == "progress":
        series = [{"label": row["team"], "completed": row["completed"], "remaining": row["remaining"]} for row in teams]
        completed = sum(row["completed"] for row in series)
        remaining = sum(row["remaining"] for row in series)
        if len(named_teams) == 1:
            scope = f"{teams[0]['team']} has"
        elif named_teams:
            scope = "The selected teams have"
        else:
            scope = "The event has"
        answer = f"{scope} {completed} of {completed + remaining} work tasks complete, with {remaining} left. Only confirmed finishes count."
        return _result(answer, mode, "Confirmed progress by team", "bar", metric="progress", series=series)
    if report == "waits":
        series = [
            {"label": row["team"], "observed": row["observed_wait_minutes"], "projected": row["projected_wait_minutes"]}
            for row in teams
        ]
        longest = max(series, key=lambda row: row["observed"], default=None)
        if longest and longest["observed"]:
            measured = f"{longest['label']} has the most observed handoff waiting so far at {longest['observed']} minutes. "
        else:
            measured = "There is no observed handoff wait past release for the teams shown. "
        return _result(
            measured + "Handoff waits start at planned release and may overlap. "
            "A missing estimate means at least one prerequisite needs a usable finish time.",
            mode, "Handoff waiting by team", "bar", metric="wait", series=series,
        )
    if report == "timetable":
        return _timetable_answer(question, data, tasks, named_teams, mode)
    if report == "bottleneck":
        item = data["bottleneck"]
        if item is None:
            return _result(
                f"No dependency currently sets back the tracked milestone. {_times_summary(data)}",
                mode, "Current bottleneck",
            )
        source = item["source"]
        reported_note = source["note"] if source and source["note"] != item["reason"] else None
        detail = f" The confirmed report says “{reported_note}”." if reported_note and len(reported_note) <= 140 else ""
        milestone = data["milestone"]
        if milestone and milestone["forecast"] is None and milestone["reason"] == item["reason"]:
            timing = f" {milestone['title']} has no usable forecast."
        else:
            timing = f" {_times_summary(data)}"
        selected_ids = {item["task_id"]}
        milestone_task = services.primary_milestone(tasks)
        if milestone_task:
            path_ids = {task.pk for task in _milestone_path(milestone_task, forecast)}
            if item["task_id"] in path_ids:
                selected_ids = path_ids
        rows = [row for task, row in zip(tasks, data["timetable"]) if task.pk in selected_ids]
        return _result(
            f"{item['title']} is the current timing dependency. {item['reason'].rstrip('.')}.{detail}{timing}",
            mode, "Current bottleneck", "timetable", rows=rows, bottleneck=item,
        )
    if report == "scenario":
        return _scenario(question, data, event, tasks, forecast, mode)
    return _result(
        "I can use this event's confirmed records to show team progress, handoff waits, the timetable, "
        "the current bottleneck, or a schedule what-if. Try “Graph progress by team.”",
        mode, "What you can ask",
    )


def answer_insights(actor, event_id, text, *, local_only=False, report_hint=None):
    member = _member(actor, event_id)
    question = services.clean_text(text, limit=1000, required=True)
    published = member.role == Role.CLIENT
    allowed = PUBLISHED_REPORTS if published else OPERATIONS_REPORTS
    report, mode = ((report_hint, "rules") if report_hint in allowed else
                    _route(question, published, local_only=local_only))
    data, event, tasks, forecast = _report_data(actor, member.event_id)
    if published != (data["scope"] == "published"):
        raise services.DomainError("Your event role changed. Open Insights again.", 403)
    if published:
        result = _published_answer(data, report, mode)
        if speech.check_in_question(question):
            result["insight"]["next_check_in"] = (data["milestone"] or {}).get("next_check_in")
        return result
    result = _operations_answer(question.casefold(), data, event, tasks, forecast, report, mode)
    result["insight"].update(
        report=report, event_clock=data["event"]["clock"], event_revision=data["event"]["revision"],
    )
    return result
