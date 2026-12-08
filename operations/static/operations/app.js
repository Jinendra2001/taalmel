import { BrowserRecorder, clipFilename, microphoneAvailability } from "./media.js";
import { VoiceAssistant } from "./assistant.js";
import { analyticsMarkup, insightReport, journalMarkup } from "./insights.js";

const byId = id => document.getElementById(id);
const dashboard = byId("dashboard");
const dialog = byId("review-dialog");
const textEntry = byId("voice-text");
const taskSelect = byId("voice-task");
const voicePanel = byId("voice-panel");
const workerPhoneLayout = window.matchMedia("(max-width: 690px)");
const playback = byId("playback");
const draftPlayback = byId("draft-playback");
const trialCounter = byId("trial-counter");
const csrf = document.querySelector('input[name="csrfmiddlewaretoken"]').value;

const names = {
    worker: "Crew member", lead: "Team lead", manager: "Event manager",
    owner: "Business owner", client: "Client",
};
const menus = {
    manager: [["overview", "Overview", "◫"], ["analytics", "Analytics", "▥"], ["schedule", "Schedule", "≡"], ["input-log", "Input log", "◷"], ["requests", "Requests", "✎"], ["resources", "Resources", "▤"], ["activity", "Activity", "·"]],
    lead: [["overview", "Team board", "◫"], ["activity", "Activity", "·"]],
    worker: [["overview", "My tasks", "☑"], ["activity", "Activity", "·"]],
    owner: [["overview", "Event portfolio", "◫"], ["analytics", "Analytics", "▥"], ["input-log", "Input log", "◷"], ["schedule", "Schedule", "≡"], ["resources", "Resources", "▤"]],
    client: [["overview", "Event update", "◫"], ["analytics", "Event insights", "▥"], ["requests", "My requests", "✎"]],
};
const statusLabels = {
    DONE: ["Complete", "good"], READY: ["Ready", "good"], IN_PROGRESS: ["In progress", "live"],
    SCHEDULED: ["Scheduled", ""], WAITING: ["Waiting", "warn"], BLOCKED: ["Blocked", "danger"],
    AT_RISK: ["At risk", "warn"], ON_TRACK: ["On track", "good"], OVERDUE: ["Overdue", "danger"],
    UNKNOWN: ["Unverified", ""], RESOLVED: ["Resolved", "good"], OPEN: ["Needs review", "warn"],
    CHECKED_OUT: ["Checked out", "live"], RETURNED: ["Returned", "good"],
    PUBLISHED: ["Published", "good"], NEXT_CHECK_IN: ["Next check-in", "live"],
};
const intentLabels = {
    ack: "Acknowledge task", start: "Start task", done: "Complete task", complete: "Complete task",
    update: "Update task", progress: "Report progress", eta: "Change finish estimate", correct_eta: "Correct estimate",
    block: "Report blocker", clear_block: "Clear blocker", assign: "Assign task", help: "Request help",
    client_request: "Send change request", request: "Send change request", what_if: "Preview a schedule change",
    request_driver_checkin: "Request driver check-in", reply_driver_checkin: "Share arrival estimate",
};
const pageParams = new URLSearchParams(window.location.search);
const linkedEvent = pageParams.get("event_id");
const actionState = {
    snapshot: null, view: pageParams.get("view") || "overview",
    event: /^[1-9][0-9]*$/.test(linkedEvent ?? "") ? linkedEvent : null, signature: "",
    reply: null, scenario: null, submitting: false,
};
const trialAudio = new Map();
let activePlayback;
let trialRemaining = trialCounter ? Number(trialCounter.dataset.remaining) : null;
let insights = { ask: false };
let journal = { entries: [] };
let workspaceScope;
let voiceContextVersion = 0;
let lastDashboardMarkup;
let noticeTimer;
let dialogSubmit;
let activeVoiceProposal;
let updating = false;
let recordingContext;
let recordingAssistant;
let selectedCheckin;
let replaying = false;
const offlineActions = new Set(["ack", "start", "done", "update", "block", "clear_block"]);
const queuePrefix = "taalmel-pending:";

function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[char]));
}

function list(value) {
    return Array.isArray(value) ? value : [];
}

function chip(status) {
    const key = String(status ?? "UNKNOWN").toUpperCase();
    const [label, tone] = statusLabels[key] ?? [key.toLowerCase().replaceAll("_", " "), ""];
    return `<span class="tone-chip ${tone}">${esc(label)}</span>`;
}

function button(label, action, id = "", options = {}) {
    const css = options.primary ? "button-primary" : "button-secondary";
    const size = options.small === false ? "" : "button-small";
    return `<button type="button" class="button ${css} ${size}" data-action="${esc(action)}" data-id="${esc(id)}">${esc(label)}</button>`;
}

function card(title, body, note = "", action = "") {
    return `<section class="card card-pad"><header class="card-header"><div><h2>${esc(title)}</h2>
        ${note ? `<p>${esc(note)}</p>` : ""}</div>${action}</header>${body}</section>`;
}

function empty(text) {
    return `<p class="empty">${esc(text)}</p>`;
}

function clock(value) {
    return value === null || value === undefined || value === "" ? "—" : String(value);
}

function formatDate(value) {
    if (!/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(value ?? "")) return "";
    return new Intl.DateTimeFormat("en-IN", {
        day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Kolkata",
    }).format(new Date(`${value}T12:00:00+05:30`));
}

function rupees(value) {
    if (value === null || value === undefined) return "—";
    return new Intl.NumberFormat("en-IN", {
        style: "currency", currency: "INR", maximumFractionDigits: 0,
    }).format(Number(value));
}

function notice(message, error = false) {
    clearTimeout(noticeTimer);
    const element = byId("notice");
    element.classList.toggle("error", error);
    element.textContent = message;
    element.hidden = false;
    noticeTimer = setTimeout(() => { element.hidden = true; }, 6000);
}

function availableEventId() {
    return actionState.event ?? actionState.snapshot?.event?.id;
}

function askingInsights() {
    return actionState.view === "analytics" && insights.ask;
}

function updateTrialControls() {
    if (!trialCounter) return;
    textEntry.disabled = trialRemaining === 0;
    byId("voice-example").disabled = trialRemaining === 0;
    dashboard.querySelectorAll('[data-action="insight-prompt"]').forEach(button => {
        button.disabled = trialRemaining === 0 || actionState.submitting;
    });
}

function syncTrial(trial) {
    if (!trialCounter || !Number.isInteger(trial?.remaining) || trial.remaining < 0) return;
    // A snapshot can arrive after a newer input response.
    const remaining = Number.isInteger(trialRemaining) ? Math.min(trial.remaining, trialRemaining) : trial.remaining;
    if (remaining === trialRemaining) return;
    trialRemaining = remaining;
    trialCounter.textContent = remaining === 0 ? "0 turns left · You can still explore the event."
        : remaining === 1 ? "1 turn left" : `${remaining} turns left`;
    setRecordControl(recorder.state);
}

function saveViewLink() {
    const url = new URL(window.location.href);
    if (actionState.view === "overview") url.searchParams.delete("view");
    else url.searchParams.set("view", actionState.view);
    if (askingInsights()) url.searchParams.set("ask", "1");
    else url.searchParams.delete("ask");
    if (actionState.event) url.searchParams.set("event_id", actionState.event);
    window.history.replaceState(null, "", url);
}

function resetVoiceContext() {
    voiceContextVersion += 1;
    selectedCheckin = null;
    assistant.stop();
    recorder.cancel();
    haltPlayback();
    textEntry.value = "";
    taskSelect.value = "";
    byId("voice-result").hidden = true;
    actionState.reply = null;
    const unavailable = microphoneAvailability();
    voiceStatus(unavailable || "Record a clip up to 20 seconds.", Boolean(unavailable));
}

function refreshWorkspaceScope(data) {
    const scope = `${data.user?.username}:${data.role}:${data.event.id}`;
    if (scope === workspaceScope) return;
    const initialAsk = workspaceScope === undefined && pageParams.get("ask") === "1"
        && ["owner", "manager", "client"].includes(data.role);
    workspaceScope = scope;
    insights = { ask: initialAsk };
    journal = { entries: [] };
    lastDashboardMarkup = null;
    resetVoiceContext();
}

function analyticsKey(data) {
    return data.role === "client"
        ? JSON.stringify([data.client_release, data.requests])
        : String(data.revision ?? data.event.revision ?? data.event.clock);
}

async function refreshInsights(data, { force = false } = {}) {
    const state = insights;
    const key = analyticsKey(data);
    if (state.loading || (!force && state.key === key && state.data && !state.error)) return;
    if (!force && state.error && Date.now() - state.attempted < 8000) return;
    state.loading = true;
    state.attempted = Date.now();
    try {
        state.data = await api(`/api/insights/?event_id=${encodeURIComponent(data.event.id)}`);
        state.key = key;
        state.error = "";
    } catch (error) {
        state.error = error.message;
    } finally {
        state.loading = false;
        if (state === insights && actionState.view === "analytics") renderDashboard(actionState.snapshot);
    }
}

async function refreshJournal(data, { older = false, force = false } = {}) {
    const state = journal;
    if (state.loading || (older && !state.next)) return;
    if (!force && !older && Date.now() - (state.attempted ?? 0) < 8000) return;
    state.loading = true;
    if (!older) state.attempted = Date.now();
    try {
        const query = new URLSearchParams({ event_id: data.event.id });
        if (state.source) query.set("source", state.source);
        if (older) query.set("before", state.next);
        const feed = await api(`/api/activity/?${query}`);
        const page = list(feed.entries);
        const loaded = new Set(state.entries.map(entry => entry.id));
        if (older) {
            state.entries.push(...page.filter(entry => !loaded.has(entry.id)));
            state.next = feed.next_before;
            state.paged = true;
        } else if (state.paged && page.some(entry => loaded.has(entry.id))) {
            const incoming = new Set(page.map(entry => entry.id));
            state.entries = [...page, ...state.entries.filter(entry => !incoming.has(entry.id))];
        } else {
            state.entries = page;
            state.next = feed.next_before;
            state.paged = false;
        }
        state.loaded = true;
        state.error = "";
    } catch (error) {
        state.error = error.message;
    } finally {
        state.loading = false;
        if (state === journal && actionState.view === "input-log") renderDashboard(actionState.snapshot);
    }
}

function refreshDashboardData(data) {
    if (actionState.view === "analytics") void refreshInsights(data);
    if (actionState.view === "input-log") void refreshJournal(data);
}

function requestKey() {
    return window.crypto?.randomUUID?.()
        ?? `taalmel-${Date.now()}-${Array.from(window.crypto.getRandomValues(new Uint32Array(2))).join("-")}`;
}

async function api(path, data, { media = false } = {}) {
    const headers = {};
    let body;
    if (data instanceof FormData) {
        body = data;
        if (availableEventId() && !body.has("event_id")) body.append("event_id", availableEventId());
    } else if (data) {
        body = JSON.stringify({ ...(availableEventId() ? { event_id: availableEventId() } : {}), ...data });
        headers["Content-Type"] = "application/json";
    }
    if (data) headers["X-CSRFToken"] = csrf;
    const result = await fetch(path, {
        method: data ? "POST" : "GET", body, headers, credentials: "same-origin", cache: "no-store",
    });
    const contentType = result.headers.get("Content-Type") ?? "";
    if (result.ok && media && !contentType.includes("application/json") && !contentType.includes("text/html")) return result.blob();
    const parsed = contentType.includes("application/json") ? await result.json() : {};
    syncTrial(parsed.trial ?? parsed.snapshot?.trial);
    if (!result.ok || parsed.error || !contentType.includes("application/json")) {
        const expired = trialCounter ? "This demo session ended. Return to the role picker."
            : "Your session ended. Sign in to continue.";
        const error = new Error(parsed.error ?? parsed.message
            ?? (result.status === 401 || result.redirected ? expired : "The service didn’t return an update. Try again."));
        error.status = result.status;
        throw error;
    }
    return parsed;
}

function renderSync(text, tone) {
    const element = byId("sync-state");
    element.className = `sync-state ${tone ? `is-${tone}` : ""}`;
    element.lastElementChild.textContent = text;
}

async function refresh({ force = false } = {}) {
    if (updating) return;
    updating = true;
    try {
        const event = actionState.event;
        const query = event ? `?event_id=${encodeURIComponent(event)}` : "";
        const response = await api(`/api/snapshot/${query}`);
        const snapshot = response.snapshot ?? response;
        if (event !== actionState.event) return;
        actionState.snapshot = snapshot;
        const signature = JSON.stringify(snapshot);
        if (force || signature !== actionState.signature) {
            actionState.signature = signature;
            render(snapshot);
        }
        refreshDashboardData(snapshot);
        renderSync("Live", "live");
        if (["worker", "lead"].includes(snapshot.role)) await replayPending(snapshot);
    } catch (error) {
        renderSync(actionState.snapshot ? "Last confirmed view" : "Connection unavailable", "stale");
        if (!actionState.snapshot) {
            byId("page-header").innerHTML = "<div><h1>Workspace unavailable</h1><p>Reconnect to load the event.</p></div>";
            dashboard.innerHTML = card("Couldn’t load the event", empty(error.message), "", button("Retry", "refresh"));
        }
    } finally {
        updating = false;
    }
}

function renderNav(role) {
    const nav = byId("nav");
    const key = `${role}:${actionState.view}`;
    if (nav.dataset.rendered === key) return;
    nav.innerHTML = (menus[role] ?? menus.worker).map(([view, text, icon]) =>
        `<button class="nav-button" type="button" data-view="${view}"${view === actionState.view ? ' aria-current="page"' : ""}>
        <span class="nav-icon" aria-hidden="true">${icon}</span>${esc(text)}</button>`).join("");
    nav.dataset.rendered = key;
}

function forecastCard(data) {
    const forecast = data.forecast ?? list(data.milestones)[0];
    if (!forecast) return "";
    const headline = forecast.title ?? "Next milestone";
    const path = list(forecast.chain);
    const cause = path.length > 1 ? path.join(" → ") : forecast.reason;
    const slip = forecast.slip;
    const slipText = slip == null ? "Unverified" : slip > 0 ? `${slip} min late` : slip < 0 ? `${-slip} min early` : "On baseline";
    const activePreview = actionState.scenario;
    const previewAction = activePreview ? button("Apply preview", "apply-preview")
        : button("What-if preview", "preview");
    const publicAction = button("Publish client update", "publish");
    return `<section class="card forecast-card" aria-label="Next milestone forecast">
        <div><div class="block-label">Next milestone</div><h2>${esc(headline)}</h2>
            ${cause ? `<p class="forecast-cause">${esc(cause)}</p>` : ""}
        </div>
        <div class="forecast-time-wrap">
            <div class="forecast-time">${esc(clock(forecast.forecast ?? forecast.finish ?? forecast.time))}</div>
            <div class="forecast-baseline">Baseline ${esc(clock(forecast.baseline))} · ${esc(slipText)}</div>
        </div>
        <div class="forecast-actions inline-actions">${chip(forecast.status)}
            ${data.role === "manager" ? `${previewAction}${publicAction}` : ""}
        </div>
    </section>${activePreview ? scenarioCard(activePreview) : ""}`;
}

function scenarioCard(scenario) {
    const forecast = scenario.forecast?.forecast ?? scenario.forecast?.finish ?? scenario.forecast
        ?? scenario.finish ?? scenario.time;
    return card("Schedule preview", `<div class="list-row"><div class="list-copy"><strong>${esc(scenario.title ?? "Proposed duration")}</strong>
        <p>Live schedule stays the same until you apply.</p></div><strong>${esc(clock(forecast))} IST</strong></div>`,
    "", button("Dismiss", "dismiss-preview"));
}

function metrics(data) {
    const tasks = list(data.tasks);
    if (!tasks.length) return "";
    const counts = data.analytics;
    const done = counts?.completed ?? tasks.filter(task => task.status === "DONE").length;
    const total = counts?.total ?? tasks.length;
    const waiting = counts ? counts.waiting + counts.blocked : tasks.filter(task => ["WAITING", "BLOCKED"].includes(task.status)).length;
    const progress = Math.round(done / total * 100);
    return `<div class="metric-row" aria-label="Task counts">
        <div class="card metric"><span>Completed</span><strong>${done}/${total}</strong>
            <div class="progress-track" aria-hidden="true"><span style="width:${progress}%"></span></div></div>
        <div class="card metric"><span>Waiting or blocked</span><strong>${waiting}</strong></div>
        <div class="card metric"><span>Event clock · IST</span><strong>${esc(clock(data.event.clock))}</strong>
            ${data.role === "manager" ? '<button class="quiet-button clock-control" type="button" data-action="advance-clock">Advance demo clock</button>' : ""}</div>
    </div>`;
}

function minutes(value) {
    return value == null ? "—" : `${value} min`;
}

function teamProgress(data) {
    const analytics = data.analytics;
    if (!analytics || !list(analytics.by_team).length) return "";
    const rows = analytics.by_team.map(team => {
        const completion = team.total ? Math.round(100 * team.completed / team.total) : 0;
        return `<tr><th scope="row">${esc(team.team)}<span class="team-completion-bar" aria-hidden="true"><span style="width:${completion}%"></span></span></th>
            <td>${esc(team.completed)}/${esc(team.total)}</td><td>${esc(team.waiting)}</td><td>${esc(team.blocked)}</td>
            <td>${esc(minutes(team.observed_wait_minutes))}</td><td>${esc(minutes(team.projected_wait_minutes))}</td></tr>`;
    }).join("");
    const acknowledgement = analytics.ack_sample_count
        ? `Median acknowledgement ${minutes(analytics.ack_median_minutes)} across ${analytics.ack_sample_count} recorded replies.`
        : "Acknowledgement timing appears when replies are confirmed.";
    const body = `<div class="team-progress-scroll"><table class="team-progress">
        <thead><tr><th scope="col">Team</th><th scope="col">Complete</th><th scope="col">Waiting</th>
            <th scope="col">Blocked</th><th scope="col">Wait to date</th><th scope="col">Wait forecast</th></tr></thead>
        <tbody>${rows}</tbody></table></div>
        <p class="metrics-footnote">${esc(acknowledgement)} Wait totals add the minutes across tasks.</p>`;
    return card("Team progress", body, `As of ${analytics.tracked_as_of || data.event.clock} IST`);
}

function taskControls(task, role, username) {
    if (!["worker", "lead", "manager"].includes(role)) return "";
    const status = String(task.status).toUpperCase();
    if (status === "DONE") return "";
    const actions = [button("Report", "voice-focus", task.id)];
    if (!task.acknowledged_at && task.assignee === username) actions.push(button("Acknowledge", "ack", task.id));
    if (status === "READY") actions.push(button("Start", "start", task.id, { primary: true }));
    if (status === "IN_PROGRESS" || status === "READY") actions.push(button("Complete", "done", task.id));
    if (status === "IN_PROGRESS" && ["worker", "lead"].includes(role)) actions.push(button("Update ETA", "edit-progress", task.id));
    if (["worker", "lead"].includes(role) && status !== "BLOCKED") actions.push(button("Blocker", "report-blocker", task.id));
    if (status === "BLOCKED") actions.push(button("Clear blocker", "clear_block", task.id));
    if (role === "manager" || role === "lead") actions.push(button("Assign", "assign", task.id));
    return actions.join("");
}

function taskCard(data) {
    const title = data.role === "worker" ? "My tasks" : data.role === "lead" ? "Team handoffs" : "Run of show";
    const subtitle = data.role === "worker" ? "Acknowledge, report progress or ask for help."
        : data.role === "lead" ? "Confirm progress and clear handoffs." : "A shared view of each task and its dependencies.";
    const rows = list(data.tasks).map(task => {
        const waiting = list(task.waiting_on).join(", ");
        const timing = [
            task.team, task.assignee_name,
            task.actual_finish ? `Finished ${task.actual_finish}`
                : task.forecast_finish ? `Forecast ${task.forecast_finish}` : task.planned_finish ? `Due ${task.planned_finish}` : "",
            waiting ? `Waiting for ${waiting}` : "",
        ].filter(Boolean).join(" · ");
        const complete = String(task.status).toUpperCase() === "DONE";
        return `<div class="task-row${complete ? " is-done" : ""}">
            <div class="task-heading"><span class="task-check" aria-hidden="true">${complete ? "✓" : ""}</span>
                <div><strong>${esc(task.title)}</strong><p>${esc(timing)}</p>
                ${task.blocker ? `<p>${esc(task.blocker)}</p>` : ""}</div>
            </div><div class="task-ops">${chip(task.status)}${taskControls(task, data.role, data.user?.username)}</div>
        </div>`;
    }).join("");
    return card(title, rows ? `<div class="task-list">${rows}</div>` : empty("No tasks have been assigned here."), subtitle);
}

function timeline(data) {
    const entries = list(data.tasks).filter(task => !task.is_milestone || task.forecast_finish).map(task => {
        const finish = task.actual_finish ?? task.forecast_finish;
        const warning = ["WAITING", "BLOCKED"].includes(String(task.status).toUpperCase());
        const note = [task.planned_finish && `Plan ${task.planned_finish}`, ...list(task.waiting_on).map(name => `Waits for ${name}`)].filter(Boolean).join(" · ");
        return `<li class="timeline-row${warning ? " warn" : ""}"><div class="timeline-line"><strong>${esc(task.title)}</strong>
            <time>${esc(clock(finish))}</time></div>${note ? `<p>${esc(note)}</p>` : ""}</li>`;
    }).join("");
    return card("Timeline", entries ? `<ol class="timeline">${entries}</ol>` : empty("No scheduled tasks yet."), "Forecast or actual finish · IST");
}

function activityCard(data) {
    const entries = list(data.audit ?? data.activity).map(item => {
        const capture = item.capture;
        return `<div class="list-row"><div class="list-copy"><strong>${esc(item.task ?? (intentLabels[item.action] ?? item.action?.replaceAll("_", " ")))}</strong>
        <p>${esc([item.actor, item.note].filter(Boolean).join(" · "))}</p>
        ${capture?.transcript ? `<details class="activity-detail"><summary>Reported update</summary>
        <p>${esc(capture.transcript)}</p>${capture.english && capture.english !== capture.transcript ? `<p>${esc(capture.english)}</p>` : ""}</details>` : ""}</div>
        <span class="list-meta">${esc(clock(item.time))}</span></div>`;
    }).join("");
    return card("Activity", entries ? `<div class="compact-list">${entries}</div>` : empty("Confirmed updates will appear here."), "Most recent confirmed updates");
}

function resourceCards(data) {
    const assets = list(data.assets ?? data.rentals);
    const rows = assets.map(asset => `<div class="list-row">
        <div class="list-copy"><strong>${esc(asset.name)}</strong><p>${esc([
            asset.team, asset.due && `Due ${[formatDate(asset.due_date), asset.due].filter(Boolean).join(", ")}`,
        ].filter(Boolean).join(" · "))}</p></div>
        <div class="list-tail">${chip(asset.status)}${["manager", "worker", "lead"].includes(data.role) && asset.status !== "RETURNED" ? button("Mark returned", "return-asset", asset.id) : ""}</div></div>`).join("");
    const rentals = card("Rentals", rows ? `<div class="compact-list">${rows}</div>` : empty("No rental returns to track."));
    const budget = data.budget;
    if (!budget) return rentals;
    const figures = [["Allocated", budget.approved_total ?? budget.allocated], ["Committed", budget.committed],
        ["Paid", budget.paid], ["Remaining", budget.remaining]].filter(([, amount]) => amount != null);
    const costs = figures.map(([label, value]) => `<div><span>${label}</span><strong>${esc(rupees(value))}</strong></div>`).join("");
    const expenseRows = list(budget.entries).map(entry => `<div class="list-row"><div class="list-copy"><strong>${esc(entry.label)}</strong>
        ${entry.paid_at ? `<p>Paid ${esc(clock(entry.paid_at))}</p>` : ""}</div>
        <div class="list-tail"><span class="list-meta">${esc(rupees(entry.amount))}</span>
        ${data.role === "manager" && !entry.paid_at && "paid_at" in entry ? button("Mark paid", "pay-cost", entry.id) : ""}</div></div>`).join("");
    const add = data.role === "manager" ? button("Record cost", "add-cost") : "";
    return `<div class="split-grid">${rentals}${card("Budget", `<div class="cost-row">${costs}</div>
        ${expenseRows ? `<div class="compact-list">${expenseRows}</div>` : ""}`, "", add)}</div>`;
}

function requestsCard(data) {
    const rows = list(data.requests).map(item => {
        const actions = data.role === "manager" && item.status === "OPEN"
            ? `<div class="inline-actions">${button("Reply and resolve", "resolve-request", item.id)}</div>` : "";
        return `<div class="list-row"><div class="list-copy request-copy"><strong>${esc(item.note)}</strong>
            <p>${esc(item.reply ?? "")}</p>${actions}</div>
            <div class="list-tail">${chip(item.status)}<span class="list-meta">${esc(clock(item.submitted_at))}</span></div></div>`;
    }).join("");
    const title = data.role === "client" ? "My requests" : "Client requests";
    const action = data.role === "client" ? button("New request", "client-request") : "";
    return card(title, rows ? `<div class="compact-list">${rows}</div>` : empty("No requests yet."), "", action);
}

function portfolio(data) {
    const entries = list(data.events).map(event => `<div class="list-row">
        <div class="list-copy"><strong>${esc(event.name)}</strong><p>${esc([event.venue, event.manager, event.title].filter(Boolean).join(" · "))}</p></div>
        <div class="list-tail">${chip(event.status)}<span class="list-meta">${esc(clock(event.forecast))}</span>
        ${button("Open", "open-event", event.id)}</div></div>`).join("");
    return card("Event portfolio", entries ? `<div class="compact-list">${entries}</div>` : empty("No events are available."));
}

function clientRelease(data) {
    const release = data.client_release;
    if (!release) return card("Event updates", empty("Your planner hasn’t published an update yet."));
    return `<section class="card forecast-card" aria-label="Approved milestone">
        <div><div class="block-label">Latest update from your planner</div><h2>${esc(release.title)}</h2>
            ${release.note ? `<p class="forecast-cause">${esc(release.note)}</p>` : ""}</div>
        <div class="forecast-time-wrap"><div class="forecast-time">${esc(clock(release.time))}</div>
            <p class="forecast-baseline">IST</p></div>
        <div class="forecast-actions"><span class="block-label">
            ${release.next_check_in ? `Next check-in ${esc(release.next_check_in)} IST` : `Published ${esc(clock(release.published_at))} IST`}
        </span></div></section>`;
}

function dashboardMarkup(data) {
    const helpers = { esc, list, chip, clock, card, empty, button };
    if (actionState.view === "analytics") return analyticsMarkup(insights, helpers, { ask: insights.ask, role: data.role });
    if (actionState.view === "input-log") return journalMarkup(journal, helpers);
    if (actionState.view === "activity") return activityCard(data);
    if (actionState.view === "requests") return requestsCard(data);
    if (actionState.view === "resources") return resourceCards(data);
    if (actionState.view === "schedule") return forecastCard(data) + timeline(data) + teamProgress(data) + taskCard(data);
    if (data.role === "client") return clientRelease(data) + requestsCard(data);
    if (data.role === "owner") return portfolio(data) + forecastCard(data) + teamProgress(data) + resourceCards(data);
    if (data.role === "worker" || data.role === "lead") {
        const ownProgress = data.role === "worker" ? metrics(data) : "";
        return ownProgress + pendingCard(data) + taskCard(data) + (list(data.assets).length ? resourceCards(data) : "");
    }
    const lower = `<div class="split-grid">${timeline(data)}${requestsCard(data)}</div>`;
    const sections = {
        work: taskCard(data),
        progress: teamProgress(data),
        resources: resourceCards(data),
        coordination: lower,
    };
    const preferred = preference(data);
    const order = [preferred, ...Object.keys(sections).filter(section => section !== preferred)];
    return forecastCard(data) + metrics(data) + order.map(section => sections[section]).join("");
}

function activeCheckin(data = actionState.snapshot) {
    return list(data?.driver_checkins).find(row => row.id === selectedCheckin && row.status === "pending");
}

function checkinTime(value) {
    const date = new Date(value ?? "");
    if (!Number.isFinite(date.getTime())) return "";
    return new Intl.DateTimeFormat("en-IN", {
        timeZone: "Asia/Kolkata", hour: "numeric", minute: "2-digit",
    }).format(date);
}

function driverCheckins(data) {
    if (!["worker", "client"].includes(data.role)) return "";
    const worker = data.role === "worker";
    const rows = list(data.driver_checkins).filter(row => !worker || row.status === "pending");
    if (!rows.length) {
        return worker ? "" : card("Driver check-in", empty("To request a fresh arrival estimate, say “Ask the driver for an updated arrival time” in Voice Assistant."));
    }
    const items = rows.map(item => {
        const selected = worker && item.id === selectedCheckin;
        const answered = item.status === "answered";
        const time = checkinTime(answered ? item.answered_at : item.requested_at);
        const description = selected ? "Say or type when transport will arrive." : worker
            ? "A client asked for a fresh transport arrival estimate." : answered
                ? "The driver shared this estimate." : "Waiting for the driver to confirm an estimate.";
        return `<div class="list-row"><div class="list-copy"><strong>${answered ? `Estimated arrival ${esc(item.estimated_arrival)} IST`
            : selected ? "Replying to this check-in" : worker ? "Arrival estimate needed" : "Driver check-in requested"}</strong>
            <p>${description}${time ? ` · ${answered ? "Shared" : "Requested"} ${esc(time)} IST` : ""}</p></div>
            ${worker && trialRemaining !== 0 ? button(selected ? "Exit check-in" : "Respond", selected ? "leave-checkin" : "respond-checkin", item.id) : ""}
            ${!worker ? `<span class="tone-chip ${answered ? "good" : "warn"}">${answered ? "Answered" : "Awaiting driver"}</span>` : ""}</div>`;
    }).join("");
    return card(worker ? "Driver check-ins" : "Driver check-in",
        `<div class="compact-list" role="status">${items}</div>`);
}

function assistantReportMarkup(data) {
    if (!assistant.current?.report) return "";
    const scope = data.role === "client" ? "published" : "operations";
    const helpers = { esc, list, chip, clock, card, empty, button };
    const body = insightReport(assistant.current.report, { scope }, helpers,
        { read: "read-assistant-report", dismiss: "dismiss-assistant-report" });
    return `<div class="insight-answer-live assistant-report" aria-label="Voice Assistant report" aria-live="polite">${body}</div>`;
}

function renderDashboard(data) {
    if (!data) return;
    const markup = assistantReportMarkup(data) + driverCheckins(data) + dashboardMarkup(data);
    if (markup === lastDashboardMarkup) return;
    const focused = document.activeElement;
    const activeAction = dashboard.contains(focused) ? focused.dataset.action : null;
    const activeId = focused?.dataset.id;
    const openDetails = new Set([...dashboard.querySelectorAll("details[open][data-journal-detail]")]
        .map(detail => detail.dataset.journalDetail));
    dashboard.innerHTML = markup;
    lastDashboardMarkup = markup;
    updateTrialControls();
    if (openDetails.size) {
        dashboard.querySelectorAll("details[data-journal-detail]").forEach(detail => {
            detail.open = openDetails.has(detail.dataset.journalDetail);
        });
    }
    if (activeAction) {
        [...dashboard.querySelectorAll("button[data-action]")].find(button =>
            button.dataset.action === activeAction && button.dataset.id === activeId
        )?.focus({ preventScroll: true });
    }
}

function preferenceKey(data) {
    return `taalmel-order:${data.user.username}:${data.event.id}`;
}

function preference(data) {
    try {
        const visible = localStorage.getItem(preferenceKey(data));
        return ["work", "progress", "resources", "coordination"].includes(visible) ? visible : "work";
    } catch {
        return "work";
    }
}

function renderVoiceContext(data) {
    const ask = askingInsights();
    const active = Boolean(assistant.current);
    const worker = data.role === "worker";
    const checkin = activeCheckin(data);
    const hidden = !active && !checkin && (actionState.view === "input-log" || (actionState.view === "analytics" && !ask));
    const current = taskSelect.value;
    const tasks = list(data.tasks);
    if (![...taskSelect.options].slice(1).every((option, index) => option.value === String(tasks[index]?.id))
        || taskSelect.options.length !== tasks.length + 1) {
        taskSelect.innerHTML = '<option value="">Any task</option>' + tasks.map(task =>
            `<option value="${esc(task.id)}">${esc(task.title)}</option>`).join("");
        if ([...taskSelect.options].some(option => option.value === current)) taskSelect.value = current;
    }
    byId("voice-task-field").hidden = active || Boolean(checkin) || ask || data.role === "client" || !tasks.length;
    const example = ask ? ""
        : data.role === "worker" ? "Gaadi late hai. Couple shaam 6:10 tak lobby pahunch jayega."
        : data.role === "client" ? "Stage ka design alag hai."
            : "Are we on schedule for the entrance?";
    byId("voice-heading").textContent = active || worker ? "Type instead"
        : ask ? "Ask AI" : data.role === "client" ? "Request a change" : "Voice desk";
    byId("voice-copy").textContent = ask ? "Speak or type a question about this event."
        : data.role === "client" ? "Your planner reviews each request." : "Ask what’s next or report a change.";
    byId("voice-copy").hidden = active;
    byId("voice-entry-label").textContent = checkin ? "Arrival estimate"
        : active || worker ? "Message" : ask ? "Your question" : "Type an update or question";
    byId("voice-example").textContent = `Try “${example}”`;
    byId("voice-example").dataset.example = example;
    byId("voice-example").hidden = !example;
    textEntry.placeholder = checkin ? "We’ll arrive at 18:10." : ask ? data.role === "client" ? "When is the next check-in?" : "Which tasks are holding up the milestone?"
        : data.role === "client" ? "What would you like changed?" : "What changed, or what do you need to know?";
    voicePanel.hidden = hidden;
    voicePanel.parentElement.classList.toggle("voice-hidden", hidden);
    voicePanel.parentElement.classList.toggle("insight-asking", ask);
    voicePanel.parentElement.classList.toggle("assistant-active", active);
    voicePanel.parentElement.classList.toggle("assistant-details", Boolean(assistant.current?.showingDetails || assistant.current?.report));
    voicePanel.parentElement.classList.toggle("worker-checkin", worker && Boolean(checkin));
    voicePanel.setAttribute("aria-labelledby", worker && !checkin ? (active ? "assistant-heading" : "worker-voice-heading") : "voice-heading");
    byId("assistant-entry")?.setAttribute("aria-expanded", String(active));
    if (worker) {
        const entry = byId("worker-assistant-entry");
        const status = byId("worker-voice-status");
        entry.setAttribute("aria-expanded", String(active));
        status.textContent = trialRemaining === 0 ? "Both demo turns have been used. You can still see your work."
            : hasVoiceRecognition() ? microphoneAvailability() : "Voice is unavailable here. You can type below.";
        status.hidden = !status.textContent;
    }
    setRecordControl(recorder.state);
    if (!actionState.submitting && recorder.state === "idle") {
        if (trialRemaining === 0) voiceStatus("Both demo turns have been used.");
        else if (!hasVoiceRecognition()) {
            voiceStatus(ask || trialCounter ? "Microphone transcription is unavailable here. Type your question or update below."
                : "Speech recognition needs a server key. Typed updates are available.");
        }
    }
}

function positionWorkerWorkspace(role) {
    const worker = role === "worker";
    const grid = voicePanel.parentElement;
    if (worker && grid.firstElementChild !== voicePanel) grid.prepend(voicePanel);
    if (!worker && grid.lastElementChild !== voicePanel) grid.append(voicePanel);
    const nav = byId("nav");
    if (worker && workerPhoneLayout.matches) {
        const slot = byId("worker-nav-slot");
        if (nav.parentElement !== slot) slot.append(nav);
    } else {
        const sidebarBottom = document.querySelector(".sidebar-bottom");
        if (nav.parentElement !== sidebarBottom.parentElement) sidebarBottom.before(nav);
    }
}

function render(data) {
    if (!data.role || !data.event) throw new Error("No event is available for your account.");
    refreshWorkspaceScope(data);
    if (!(menus[data.role] ?? menus.worker).some(([view]) => view === actionState.view)) {
        actionState.view = "overview";
        saveViewLink();
    }
    document.body.className = `app-body role-${data.role}`;
    positionWorkerWorkspace(data.role);
    const profileName = data.user?.name ?? data.user?.username ?? names[data.role];
    byId("profile-name").textContent = profileName;
    byId("profile-role").textContent = names[data.role] ?? data.role;
    byId("profile-avatar").textContent = profileName.split(/\s+/).slice(0, 2).map(part => part[0]).join("").toUpperCase();
    renderNav(data.role);
    const viewName = (menus[data.role] ?? menus.worker).find(item => item[0] === actionState.view)?.[1] ?? "Overview";
    byId("breadcrumb").innerHTML = `${esc(data.event.name)} <span aria-hidden="true">/</span> <strong>${esc(viewName)}</strong>`;
    const heading = actionState.view === "overview"
        ? data.role === "worker" ? "My work" : data.role === "lead" ? "Team board"
            : data.role === "owner" ? "Event portfolio" : data.event.name
        : viewName;
    const meta = [data.event.venue, formatDate(data.event.date)].filter(Boolean).join(" · ");
    byId("page-header").innerHTML = `<div><h1>${esc(heading)}</h1>${meta ? `<p>${esc(meta)}</p>` : ""}</div>
        <div class="inline-actions">
            ${data.role === "manager" && actionState.view === "overview" ? button("Arrange overview", "arrange") : ""}
            ${data.role === "worker" ? "" : `<button type="button" class="button button-primary" id="assistant-entry" data-action="assistant-start"
                    aria-controls="voice-assistant" aria-expanded="false"><span class="mic-icon" aria-hidden="true"></span>Voice Assistant</button>`}
        </div>`;
    renderDashboard(data);
    renderVoiceContext(data);
    document.title = `${heading} · Taalmel`;
}

function voiceStatus(message, error = false) {
    byId("voice-status").textContent = message;
    byId("voice-status").classList.toggle("error", error);
}

function hasVoiceRecognition() {
    return actionState.snapshot?.speech?.stt !== "none";
}

function setRecordControl(state) {
    const element = byId("record");
    const recording = state === "recording";
    element.setAttribute("aria-pressed", String(recording));
    element.disabled = actionState.submitting || state === "starting" || state === "stopping"
        || (trialRemaining === 0 && !recording) || !hasVoiceRecognition();
    byId("send-text").disabled = actionState.submitting || trialRemaining === 0 || state !== "idle";
    byId("assistant-done").disabled = !recording;
    byId("assistant-mic").disabled = trialRemaining === 0;
    byId("worker-assistant-entry").disabled = trialRemaining === 0 || actionState.submitting;
    updateTrialControls();
    byId("record-label").textContent = recording ? "Stop and review" : state === "starting" ? "Opening mic…" : "Start recording";
    byId("cancel-recording").hidden = state !== "recording" && state !== "starting";
    if (state === "starting") voiceStatus("Allow microphone access in your browser.");
    if (state === "recording") voiceStatus("Recording · up to 20 seconds");
    if (state === "stopping") voiceStatus("Finishing your clip…");
}

function currentVoiceContext(session = null) {
    const context = { event_id: availableEventId(), task_id: taskSelect.value || null, language: "auto" };
    const checkin = activeCheckin();
    if (checkin) Object.assign(context, { checkin_id: checkin.id, task_id: checkin.task_id });
    if (session) {
        return { ...context, assistant: "1", assistant_role: actionState.snapshot?.role, assistant_context: session.topic || null };
    }
    return askingInsights() ? { ...context, task_id: null, mode: "insights" } : context;
}

function applyResponse(response) {
    if (response.snapshot) {
        const snapshot = { ...response.snapshot, speech: response.snapshot.speech ?? actionState.snapshot?.speech };
        actionState.snapshot = snapshot;
        actionState.signature = JSON.stringify(snapshot);
        render(snapshot);
        refreshDashboardData(snapshot);
    }
    if (response.message) notice(response.message);
}

function describeDraft(proposal) {
    const task = list(actionState.snapshot?.tasks).find(item => item.id === Number(proposal.task_id));
    const action = intentLabels[proposal.intent ?? proposal.action] ?? "Review change";
    const lines = [action + (task ? ` for ${task.title}` : "")];
    if (proposal.eta) {
        const label = (proposal.intent ?? proposal.action) === "reply_driver_checkin" ? "Estimated arrival" : "Estimated finish";
        lines.push(`${label} ${proposal.eta} IST`);
    }
    if (proposal.progress != null && proposal.progress !== "") lines.push(`Progress ${proposal.progress} percent`);
    if (proposal.assignee) {
        const member = list(actionState.snapshot?.members).find(person => person.username === proposal.assignee);
        lines.push(`Assign to ${member?.name || proposal.assignee}`);
    }
    if (proposal.note) lines.push(proposal.note);
    return lines.join(". ") + ".";
}

function textField(label, name, value, options = {}) {
    if (options.multiline) {
        return `<label class="field"><span>${esc(label)}</span><textarea name="${esc(name)}" rows="3" maxlength="${options.max ?? 240}"${options.required ? " required" : ""}>${esc(value)}</textarea></label>`;
    }
    return `<label class="field"><span>${esc(label)}</span><input name="${esc(name)}" type="${esc(options.type ?? "text")}"
        value="${esc(value)}"${options.required ? " required" : ""}${options.min != null ? ` min="${options.min}"` : ""}
        ${options.max != null && options.type === "number" ? ` max="${options.max}"` : ` maxlength="${options.max ?? 240}"`}></label>`;
}

function memberField(task, current = "") {
    const members = list(actionState.snapshot?.members).filter(person => !task?.team || person.team === task.team);
    const options = members.map(person =>
        `<option value="${esc(person.username)}"${person.username === current ? " selected" : ""}>${esc(person.name || person.username)}</option>`).join("");
    return `<label class="field"><span>Assignee</span><select name="assignee" required><option value="">Choose a team member</option>${options}</select></label>`;
}

function openDialog({ heading, description = "", fields = "", label = "Confirm", submit }) {
    if (recordingAssistant) assistant.pauseMicrophone("Microphone muted while you review this change.");
    activeVoiceProposal = null;
    byId("dialog-heading").textContent = heading;
    byId("dialog-description").textContent = description;
    byId("dialog-description").hidden = !description;
    byId("dialog-fields").innerHTML = fields;
    byId("dialog-error").hidden = true;
    byId("dialog-submit").textContent = label;
    byId("dialog-submit").disabled = false;
    dialogSubmit = submit;
    if (dialog.open) return;
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
}

function closeDialog() {
    if (typeof dialog.close === "function") dialog.close();
    else dialog.removeAttribute("open");
}

function readback(response, fallback = "", language = "en-IN") {
    return {
        text: response.readback?.text || fallback,
        language: response.readback?.language || response.language || language,
        token: response.readback?.token,
    };
}

function proposalReview(response, fromVoice, session) {
    const proposal = response.proposal;
    const task = list(actionState.snapshot?.tasks).find(item => item.id === Number(proposal.task_id));
    const proposalId = response.proposal_id ?? proposal.id;
    const intent = proposal.intent ?? proposal.action;
    const requestsCheckin = intent === "request_driver_checkin";
    const answersCheckin = intent === "reply_driver_checkin";
    const reply = readback(response, describeDraft(proposal));
    const fields = [];
    if (response.transcript) {
        fields.push(`<p class="section-note"><strong>Heard</strong> “${esc(response.transcript)}”</p>`);
    }
    if (response.readback?.text) fields.push(`<p lang="${displayLanguage(reply.text)}">${esc(reply.text)}</p>`);
    if (proposal.eta || answersCheckin || ["eta", "correct_eta"].includes(intent)) {
        fields.push(textField(answersCheckin ? "Estimated arrival (IST)" : "Expected finish (IST)", "eta",
            proposal.eta || "", { type: "time", required: true }));
    }
    if (intent === "progress") {
        fields.push(textField("Progress (%)", "progress", proposal.progress ?? "", { type: "number", min: 0, max: 99 }));
    }
    if (intent === "assign") fields.push(memberField(task, proposal.assignee));
    const requiredNote = ["block", "help", "client_request", "request"].includes(intent);
    if (!requestsCheckin && !answersCheckin) {
        fields.push(textField(requiredNote ? "Details" : "Note", "note", proposal.note ?? "",
            { multiline: true, required: requiredNote, max: ["client_request", "request"].includes(intent) ? 400 : 240 }));
    }
    fields.push(`<button class="action-link" type="button" data-action="read-draft">Read draft aloud</button>`);
    openDialog({
        heading: intentLabels[intent] ?? "Review update",
        description: requestsCheckin ? "Send an in-app request to the worker assigned to transport."
            : answersCheckin ? "Only the client who asked will see this estimate."
            : task ? `${task.title} · Check the details before saving.` : "Check the details before saving.",
        fields: fields.join(""),
        label: requestsCheckin ? "Send check-in" : answersCheckin ? "Share estimate"
            : ["client_request", "request"].includes(intent) ? "Send request" : "Confirm update",
        submit: async values => {
            const result = await api("/api/confirm/", { ...values, proposal_id: proposalId });
            return () => {
                applyResponse(result);
                const confirmation = readback(result, result.answer ?? result.message ?? "Update saved", reply.language);
                showResult(confirmation);
                voiceStatus("Update saved.");
                if (session) assistant.confirmed(session, confirmation);
                else if (fromVoice) void speak(confirmation);
            };
        },
    });
    const initialFields = JSON.stringify(Object.fromEntries(new FormData(byId("review-form"))));
    activeVoiceProposal = { proposal, reply, initialFields };
    if (fromVoice && !session) void speak(reply, draftPlayback);
    return reply;
}

function showResult(reply) {
    actionState.reply = reply;
    const element = byId("voice-result");
    element.innerHTML = `<p lang="${displayLanguage(reply.text)}">${esc(reply.text)}</p><button class="action-link" type="button" data-action="read-reply">Read aloud</button>`;
    element.hidden = false;
}

function showAssistantView(directive) {
    const data = actionState.snapshot;
    if (!directive?.view || !menus[data.role]?.some(([view]) => view === directive.view)) return;
    assistant.current.showingDetails = true;
    actionState.view = directive.view;
    if (directive.view === "analytics") insights.ask = Boolean(directive.ask);
    saveViewLink();
    render(data);
    refreshDashboardData(data);
    const heading = byId("page-header").querySelector("h1");
    heading.tabIndex = -1;
    heading.focus();
}

function assistantReport(result, reply) {
    const detail = result.insight;
    const role = actionState.snapshot.role;
    if (!detail || !["client", "owner", "manager"].includes(role)) return null;
    if (!["summary", "bar", "timetable"].includes(detail.view) || result.assistant?.display === "speech") return null;
    const ownRequests = detail.view === "summary" && Array.isArray(detail.requests);
    if (role === "client" && detail.view !== "timetable" && !ownRequests) return null;
    if (result.assistant?.display !== "report" && detail.view === "summary"
        && !detail.scenario && !list(detail.facts).length) return null;
    return {
        detail, answer: reply.text, answerLanguage: displayLanguage(reply.text), reply,
        question: result.transcript, asOf: detail.event_clock,
    };
}

function receiveUpdate(result, fromVoice, session) {
    applyResponse(result);
    let reply = readback(result, result.answer ?? result.clarification);
    if (session) {
        session.report = assistantReport(result, reply);
        showAssistantView(result.assistant);
        renderDashboard(actionState.snapshot);
        renderVoiceContext(actionState.snapshot);
    }
    if (result.insight && !session && askingInsights()) {
        insights.report = {
            detail: result.insight,
            answer: reply.text,
            answerLanguage: displayLanguage(reply.text),
            reply,
            question: result.transcript,
            asOf: result.insight.event_clock ?? insights.data?.event?.clock ?? actionState.snapshot.event.clock,
        };
        byId("voice-result").hidden = true;
        renderDashboard(actionState.snapshot);
        voiceStatus("Answer ready in Analytics.");
    } else if (result.proposal) {
        reply = proposalReview(result, fromVoice, session);
        voiceStatus("Review the draft before saving.");
    } else if (result.clarification) {
        showResult(reply);
        voiceStatus("The update needs clarification.");
    } else if (result.answer) {
        if (result.preview) {
            actionState.scenario = result.preview;
            render(actionState.snapshot);
        }
        showResult(reply);
        voiceStatus("Answer ready.");
    }
    if (session) return {
        heard: result.transcript,
        topic: result.assistant?.topic,
        reply,
        review: Boolean(result.proposal),
        player: result.proposal ? draftPlayback : playback,
    };
    if (fromVoice && !result.proposal && reply.text) void speak(reply);
}

async function sendUpdate(path, payload, message, session = null) {
    if (actionState.submitting || trialRemaining === 0 || recorder.state !== "idle") return;
    const fromVoice = path === "/api/voice/";
    const context = fromVoice ? Object.fromEntries(payload) : payload;
    const mode = context.mode;
    const requestEvent = String(context.event_id ?? availableEventId());
    const version = voiceContextVersion;
    const appliesHere = () => requestEvent === String(availableEventId()) && version === voiceContextVersion
        && (mode !== "insights" || askingInsights()) && (!session || assistant.isCurrent(session));
    if (session) assistant.processing(session);
    haltPlayback();
    actionState.submitting = true;
    setRecordControl(recorder.state);
    voiceStatus(message);
    let delivered;
    try {
        const result = await api(path, payload);
        if (!appliesHere()) return false;
        delivered = receiveUpdate(result, fromVoice, session);
        return true;
    } catch (error) {
        if (!appliesHere()) return false;
        const message = error.message === "Failed to fetch" ? "Connection lost. Try again when you’re online." : error.message;
        voiceStatus(message, true);
        if (session) assistant.captureError(session, message);
        return false;
    } finally {
        actionState.submitting = false;
        setRecordControl(recorder.state);
        if (delivered) assistant.delivered(session, delivered);
    }
}

const recorder = new BrowserRecorder({
    onState: setRecordControl,
    onError: message => {
        voiceStatus(message, true);
        if (recordingAssistant) assistant.captureError(recordingAssistant, message);
        recordingAssistant = null;
    },
    onClip: blob => {
        const session = recordingAssistant;
        recordingAssistant = null;
        const payload = new FormData();
        payload.append("audio", blob, clipFilename(blob));
        for (const [name, value] of Object.entries(recordingContext ?? currentVoiceContext())) {
            if (value != null) payload.append(name, value);
        }
        const message = session || payload.get("mode") === "insights" ? "Processing your voice…" : "Listening to your update…";
        void sendUpdate("/api/voice/", payload, message, session);
    },
});

const assistantPanel = byId("voice-assistant");
const assistant = new VoiceAssistant({
    panel: assistantPanel,
    greeting: {
        text: "Hi, I’m Taalmel. What would you like to know?",
        url: assistantPanel.dataset.greetingUrl,
    },
    play: speak,
    stopAudio: haltPlayback,
    listen(session, silenceMs) {
        haltPlayback();
        recordingContext = currentVoiceContext(session);
        recordingAssistant = session;
        void recorder.start({
            silenceMs,
            onSpeech: () => {
                if (assistant.isCurrent(session)) assistant.setState("listening", "Listening. Pause when you’re done.");
            },
            onNoSpeech: () => {
                recordingAssistant = null;
                assistant.captureError(session, "No speech heard. Tap Listen now to try again.");
            },
            onManual: () => {
                if (assistant.isCurrent(session)) assistant.setState("listening", "Tap Done speaking when you finish.");
            },
        });
    },
    cancelMic() {
        if (!recordingAssistant) return;
        recordingAssistant = null;
        recorder.cancel();
    },
    sendNow: () => recorder.stop(),
    availability() {
        if (document.visibilityState !== "visible") return "Bring Taalmel back to the foreground to listen.";
        if (trialRemaining === 0) return "Both demo turns have been used.";
        if (!hasVoiceRecognition()) return "Voice transcription is unavailable here. Type below.";
        if (dialog.open) return "Finish reviewing the draft to continue.";
        return microphoneAvailability();
    },
    onChange() {
        if (!actionState.snapshot) return;
        renderDashboard(actionState.snapshot);
        renderVoiceContext(actionState.snapshot);
    },
});

function displayLanguage(text) {
    if (/\p{Script=Devanagari}/u.test(text)) return "hi-IN";
    if (/\p{Script=Bengali}/u.test(text)) return "bn-IN";
    return "en-IN";
}

function playbackStatus(player, message = "", error = false) {
    const element = byId(player === draftPlayback ? "draft-playback-status" : "reply-playback-status");
    element.textContent = message;
    element.classList.toggle("error", error);
    element.hidden = !message;
}

function browserReadback(run) {
    const { player, reply } = run;
    const synth = window.speechSynthesis;
    if (!synth || !window.SpeechSynthesisUtterance) return false;
    const locale = displayLanguage(reply.text).toLowerCase();
    const prefix = locale.split("-")[0];
    const voices = synth.getVoices().filter(voice => voice.localService);
    const voice = voices.find(item => item.lang.toLowerCase() === locale)
        ?? voices.find(item => item.lang.toLowerCase().split("-")[0] === prefix);
    if (!voice) return false;
    const utterance = new SpeechSynthesisUtterance(reply.text);
    utterance.lang = voice.lang;
    utterance.voice = voice;
    utterance.addEventListener("end", () => {
        if (activePlayback !== run) return;
        run.utterance = null;
        playbackStatus(player);
        run.finish();
    });
    utterance.addEventListener("error", () => {
        if (activePlayback !== run) return;
        run.utterance = null;
        playbackStatus(player, "Playback couldn’t start. Use Read aloud to try again.", true);
        run.finish();
    });
    try {
        run.utterance = utterance;
        synth.speak(utterance);
        playbackStatus(player, "Reading with a voice on this device.");
        return true;
    } catch {
        run.utterance = null;
        return false;
    }
}

function haltPlayback() {
    const run = activePlayback;
    if (!run) return;
    activePlayback = null;
    const { player } = run;
    if (run.media) {
        player.pause();
        player.removeAttribute("src");
        player.load();
        player.hidden = true;
    }
    if (run.url) URL.revokeObjectURL(run.url);
    if (run.utterance) window.speechSynthesis?.cancel();
    playbackStatus(player);
    run.finish();
}

function serverReadback(reply) {
    if (reply.token) {
        if (!trialAudio.has(reply.token)) trialAudio.set(reply.token, api("/api/speak/", { token: reply.token }, { media: true }));
        return trialAudio.get(reply.token);
    }
    if (!trialCounter && actionState.snapshot?.speech?.tts !== "none") {
        return api("/api/speak/", { text: reply.text.slice(0, 600), language: reply.language }, { media: true });
    }
    return null;
}

async function playAudio(run) {
    const { player } = run;
    if (!player.paused || run.playing) return;
    run.playing = true;
    try {
        if (player.ended) player.currentTime = 0;
        await player.play();
        if (activePlayback === run) playbackStatus(player);
    } catch (error) {
        if (activePlayback !== run) return;
        if (error.name === "NotAllowedError") {
            playbackStatus(player, "Press Play to hear the reply.");
            run.onBlocked?.();
        } else {
            fallbackReadback(run);
        }
    } finally {
        run.playing = false;
    }
}

function fallbackReadback(run) {
    if (activePlayback !== run || run.utterance) return;
    if (run.media) {
        run.media = false;
        run.player.removeAttribute("src");
        run.player.load();
        run.player.hidden = true;
    }
    if (!browserReadback(run)) {
        playbackStatus(run.player, "Audio is unavailable. You can read the reply above.", true);
        run.finish();
    }
}

async function speak(reply, player = playback, { onBlocked } = {}) {
    if (!reply?.text || recorder.state !== "idle" || (dialog.open && player !== draftPlayback)) return;
    if (activePlayback?.reply === reply && activePlayback.player === player) {
        if (activePlayback.media) return playAudio(activePlayback);
        if (activePlayback.preparing || activePlayback.utterance) return;
    }
    haltPlayback();
    let finish;
    const finished = new Promise(resolve => { finish = resolve; });
    const run = { player, reply, preparing: true, finish, onBlocked };
    activePlayback = run;
    if (reply.url) {
        run.preparing = false;
        run.media = true;
        player.src = reply.url;
        player.hidden = false;
        void playAudio(run);
        return finished;
    }
    try {
        const audio = serverReadback(reply);
        if (audio) {
            playbackStatus(player, "Preparing audio…");
            const blob = await audio;
            if (activePlayback !== run) return;
            if (blob instanceof Blob && blob.size) {
                run.url = URL.createObjectURL(blob);
                run.media = true;
                player.src = run.url;
                player.hidden = false;
                void playAudio(run);
                return finished;
            }
        }
    } catch {
        // The text remains available while a device voice is tried below.
    } finally {
        run.preparing = false;
    }
    fallbackReadback(run);
    return finished;
}

function focusVoice(id) {
    if (trialRemaining === 0) {
        trialCounter.focus();
        return;
    }
    if (id && [...taskSelect.options].some(option => option.value === String(id))) taskSelect.value = String(id);
    voicePanel.scrollIntoView({ block: "nearest", behavior: "auto" });
    if (actionState.snapshot?.role === "worker") {
        const workerMic = byId(assistant.current ? "assistant-mic" : "worker-assistant-entry");
        if (hasVoiceRecognition() && !microphoneAvailability()) workerMic.focus({ preventScroll: true });
        else textEntry.focus({ preventScroll: true });
        return;
    }
    const record = byId("record");
    if (record.disabled || microphoneAvailability()) textEntry.focus({ preventScroll: true });
    else record.focus({ preventScroll: true });
}

async function perform(action, details = {}) {
    const result = await api("/api/action/", { action, ...details });
    if (result.preview) actionState.scenario = result.preview;
    if (action === "apply_preview") actionState.scenario = null;
    applyResponse(result);
    return result;
}

function queueKey(data) {
    return `${queuePrefix}${data.user.username}:${data.event.id}`;
}

function pendingUpdates(data) {
    try {
        return list(JSON.parse(sessionStorage.getItem(queueKey(data)) ?? "[]"))
            .filter(item => Date.now() - item.savedAt < 12 * 60 * 60 * 1000);
    } catch {
        return [];
    }
}

function savePending(data, entries) {
    if (entries.length) sessionStorage.setItem(queueKey(data), JSON.stringify(entries));
    else sessionStorage.removeItem(queueKey(data));
}

function pendingCard(data) {
    const rows = pendingUpdates(data).map(item => {
        const task = list(data.tasks).find(candidate => candidate.id === Number(item.details.task_id));
        const action = intentLabels[item.action] || item.action;
        return `<div class="list-row"><div class="list-copy"><strong>${esc(task ? `${task.title} · ${action}` : action)}</strong>
        <p>${esc(item.problem || "Waiting for the connection. The team will see this only after it is saved.")}</p></div>
        <div class="inline-actions">${item.problem && task ? button("Review", "review-pending", item.details.idempotency_key) : ""}
        ${button("Discard", "discard-pending", item.details.idempotency_key)}</div></div>`;
    }).join("");
    return rows ? card("Pending updates", `<div class="compact-list">${rows}</div>`) : "";
}

async function performOrQueue(action, details) {
    const data = actionState.snapshot;
    const scoped = data && ["worker", "lead"].includes(data.role) && offlineActions.has(action) && details.version;
    const payload = { ...details, event_id: availableEventId() };
    if (!scoped) return perform(action, payload);
    if (navigator.onLine) {
        try {
            return await perform(action, payload);
        } catch (error) {
            if (!(error instanceof TypeError) || error.status) throw error;
        }
    }
    const entries = pendingUpdates(data);
    if (entries.some(item => Number(item.details.task_id) === Number(payload.task_id))) {
        throw new Error("One update is already pending for this task. Review it before adding another.");
    }
    savePending(data, [...entries, { action, details: payload, savedAt: Date.now(), problem: "" }]);
    render(data);
    renderSync("Offline · update pending", "stale");
    notice("Saved in this tab. It will sync after reconnecting.");
    return null;
}

async function replayPending(data) {
    if (replaying || !navigator.onLine) return;
    const entries = pendingUpdates(data);
    if (!entries.some(item => !item.problem)) return;
    replaying = true;
    try {
        for (const item of entries.filter(candidate => !candidate.problem)) {
            const key = item.details.idempotency_key;
            if (!pendingUpdates(data).some(candidate => candidate.details.idempotency_key === key)) continue;
            try {
                const result = await api("/api/action/", { ...item.details, action: item.action });
                savePending(data, pendingUpdates(data).filter(candidate => candidate.details.idempotency_key !== key));
                if (availableEventId() === data.event.id) applyResponse(result);
            } catch (error) {
                if (!error.status || error.status >= 500) break;
                if (error.status === 401) {
                    savePending(data, []);
                    break;
                }
                savePending(data, pendingUpdates(data).map(candidate => candidate.details.idempotency_key === key
                    ? { ...candidate, problem: error.message } : candidate));
            }
        }
        if (availableEventId() === data.event.id && actionState.snapshot) render(actionState.snapshot);
    } finally {
        replaying = false;
    }
}

function reviewAction(action, details, config) {
    const key = requestKey();
    openDialog({
        ...config,
        submit: values => performOrQueue(action, { ...details, ...values, idempotency_key: key }),
    });
}

function previewDialog(data) {
    const choices = list(data.tasks).filter(task => task.state === "assigned" && !task.is_milestone);
    if (!choices.length) {
        notice("A preview needs an unstarted task.", true);
        return;
    }
    const preferred = choices.find(task => /portrait/i.test(task.title)) ?? choices[0];
    const options = choices.map(task => `<option value="${esc(task.id)}"${task === preferred ? " selected" : ""}>${esc(task.title)} (${esc(task.duration)} min)</option>`).join("");
    reviewAction("preview", {}, {
        heading: "Preview a schedule change",
        description: "Try a new duration and see its effect on the next milestone.",
        fields: `<label class="field"><span>Unstarted task</span><select name="task_id" required>${options}</select></label>`
            + textField("Proposed duration in minutes", "duration", Math.max(1, preferred.duration - 5), { type: "number", min: 1, max: 240, required: true }),
        label: "Preview",
    });
}

function applyPreview() {
    const scenario = actionState.scenario;
    if (!scenario) return;
    reviewAction("apply_preview", { task_id: scenario.task_id, duration: scenario.duration, revision: scenario.revision }, {
        heading: "Apply schedule preview",
        description: `${scenario.task} will take ${scenario.duration} min. The next milestone is expected at ${clock(scenario.forecast)} IST.`,
        fields: textField("Reason for change", "note", "", { multiline: true }),
        label: "Apply to live schedule",
    });
}

function publicationDialog(data) {
    const forecast = data.forecast ?? {};
    const details = { revision: data.revision };
    reviewAction("publish", details, {
        heading: "Publish client update",
        description: forecast.forecast ? `The client will see ${forecast.title} at ${forecast.forecast} IST.`
            : "The client will see an unconfirmed milestone time.",
        fields: textField("Message to the client", "note", "", { multiline: true, max: 280 })
            + textField("Next check-in (IST)", "next_check_in", "", { type: "time" }),
        label: "Publish update",
    });
}

function taskAction(action, task, data) {
    if (!task) return;
    const details = { task_id: task.id, version: task.version };
    if (action === "ack") {
        void performOrQueue("ack", { ...details, idempotency_key: requestKey() }).catch(error => notice(error.message, true));
        return;
    }
    if (action === "assign") {
        reviewAction("assign", details, { heading: "Assign task", description: task.title,
            fields: memberField(task, task.assignee ?? ""), label: "Assign" });
        return;
    }
    const onBehalf = ["start", "done"].includes(action) && task.assignee !== data.user?.username;
    reviewAction(action, details, {
        heading: intentLabels[action], description: task.title,
        fields: onBehalf ? textField("Reason for submitting on behalf", "note", "", { multiline: true, required: true }) : "",
        label: "Confirm",
    });
}

const actionHandlers = {
    refresh: () => refresh({ force: true }),
    "close-dialog": closeDialog,
    "voice-focus": focusVoice,
    "assistant-start": () => {
        if (trialRemaining === 0) return;
        if (!assistant.current && recorder.state !== "idle") recorder.cancel();
        const useText = actionState.snapshot?.role === "worker" && (!hasVoiceRecognition() || microphoneAvailability());
        assistant.start(undefined, { textMode: Boolean(useText) });
        if (useText) textEntry.focus();
    },
    "respond-checkin": (id, data) => {
        if (data.role !== "worker" || actionState.submitting || trialRemaining === 0) return;
        const checkin = list(data.driver_checkins).find(row => String(row.id) === id && row.status === "pending");
        if (!checkin) return;
        assistant.stop();
        recorder.cancel();
        selectedCheckin = checkin.id;
        taskSelect.value = String(checkin.task_id);
        assistant.start({ text: "A client asked for a fresh arrival estimate. When will transport arrive?", language: "en-IN" });
        if (!hasVoiceRecognition() || microphoneAvailability()) textEntry.focus();
    },
    "leave-checkin": (_, data) => {
        selectedCheckin = null;
        taskSelect.value = "";
        if (assistant.current) assistant.stop();
        renderDashboard(data);
        renderVoiceContext(data);
    },
    "read-reply": () => {
        assistant.pauseMicrophone();
        return speak(actionState.reply);
    },
    "read-insight": () => {
        assistant.pauseMicrophone();
        return speak(insights.report?.reply);
    },
    "read-assistant-report": () => {
        assistant.pauseMicrophone();
        return speak(assistant.current?.report?.reply);
    },
    "dismiss-assistant-report": (_, data) => {
        if (!assistant.current) return;
        assistant.current.report = null;
        renderDashboard(data);
        renderVoiceContext(data);
    },
    "insight-mode": (id, data) => {
        if (!data || actionState.view !== "analytics" || insights.ask === (id === "ask")) return;
        if (!assistant.current) resetVoiceContext();
        insights.ask = id === "ask";
        saveViewLink();
        render(data);
    },
    "insight-prompt": prompt => {
        if (!askingInsights()) return;
        if (assistant.current?.stage === "listening") assistant.pauseMicrophone();
        const session = assistant.current;
        return sendUpdate("/api/propose/", { ...currentVoiceContext(session), text: prompt }, "Checking the event data…", session);
    },
    "insight-reload": (_, data) => refreshInsights(data, { force: true }),
    "journal-reload": (_, data) => refreshJournal(data, { force: true }),
    "journal-more": (_, data) => refreshJournal(data, { older: true }),
    "journal-filter": (source, data) => {
        if ((journal.source ?? "") === source) return;
        journal = { source, entries: [] };
        renderDashboard(data);
        return refreshJournal(data);
    },
    "read-draft": () => {
        if (!activeVoiceProposal) return;
        const { proposal, reply, initialFields } = activeVoiceProposal;
        const editedFields = Object.fromEntries(new FormData(byId("review-form")));
        const current = JSON.stringify(editedFields) === initialFields ? reply
            : readback({}, describeDraft({ ...proposal, ...editedFields }));
        void speak(current, draftPlayback);
    },
    "advance-clock": () => reviewAction("advance_clock", {}, {
        heading: "Advance demo clock",
        description: "Move the event clock forward to test scheduled work and stale reports.",
        fields: textField("Minutes to advance", "minutes", 5, { type: "number", min: 1, max: 120, required: true }),
        label: "Advance clock",
    }),
    "edit-progress": (id, data) => {
        const task = list(data.tasks).find(item => item.id === Number(id));
        if (!task) return;
        reviewAction("update", { task_id: task.id, version: task.version }, {
            heading: "Update estimate", description: task.title,
            fields: textField("Estimated finish (IST)", "eta", "", { type: "time", required: true })
                + textField("Progress note", "note", "", { multiline: true }),
            label: "Confirm estimate",
        });
    },
    "report-blocker": (id, data) => {
        const task = list(data.tasks).find(item => item.id === Number(id));
        if (!task) return;
        reviewAction("block", { task_id: task.id, version: task.version }, {
            heading: "Report a blocker", description: task.title,
            fields: textField("What is blocking this task?", "note", "", { multiline: true, required: true }),
            label: "Confirm blocker",
        });
    },
    "discard-pending": (id, data) => {
        savePending(data, pendingUpdates(data).filter(item => item.details.idempotency_key !== id));
        render(data);
    },
    "review-pending": (id, data) => {
        const item = pendingUpdates(data).find(entry => entry.details.idempotency_key === id);
        const task = list(data.tasks).find(candidate => candidate.id === Number(item?.details.task_id));
        if (!item || !task) return;
        const confirmKey = requestKey();
        openDialog({
            heading: intentLabels[item.action] || "Review pending update",
            description: `${task.title} · ${statusLabels[task.status]?.[0] ?? task.status}. ${item.details.eta ? `Pending estimate ${item.details.eta} IST.` : ""}`,
            fields: item.details.note ? textField("Note", "note", item.details.note, { multiline: true }) : "",
            label: "Confirm against current status",
            submit: async values => {
                await perform(item.action, { ...item.details, ...values, version: task.version, idempotency_key: confirmKey });
                savePending(data, pendingUpdates(data).filter(entry => entry.details.idempotency_key !== id));
                render(actionState.snapshot);
            },
        });
    },
    arrange: (_, data) => {
        const choices = [["work", "Run of show"], ["progress", "Team progress"], ["resources", "Rentals and budget"], ["coordination", "Timeline and requests"]];
        const current = preference(data);
        openDialog({
            heading: "Arrange overview", description: "Choose the first section below the milestone. This preference is saved in this browser.",
            fields: `<label class="field"><span>First section</span><select name="section">${choices.map(([id, label]) =>
                `<option value="${id}"${id === current ? " selected" : ""}>${label}</option>`).join("")}</select></label>`,
            label: "Save order", submit: async values => {
                localStorage.setItem(preferenceKey(data), values.section);
                render(actionState.snapshot);
            },
        });
    },
    preview: (_, data) => previewDialog(data),
    "apply-preview": applyPreview,
    "dismiss-preview": (_, data) => { actionState.scenario = null; render(data); },
    publish: (_, data) => publicationDialog(data),
    "open-event": async id => {
        resetVoiceContext();
        insights = { ask: false };
        journal = { entries: [] };
        lastDashboardMarkup = null;
        actionState.scenario = null;
        actionState.event = Number(id);
        actionState.view = "schedule";
        actionState.snapshot = null;
        actionState.signature = "";
        saveViewLink();
        dashboard.innerHTML = card("Loading event", empty("Opening the selected workspace…"));
        voicePanel.hidden = true;
        await refresh({ force: true });
    },
    "return-asset": id => reviewAction("asset_return", { asset_id: id }, {
        heading: "Confirm rental return", fields: textField("Return note", "note", "", { multiline: true }), label: "Mark returned",
    }),
    "add-cost": () => reviewAction("budget_add", {}, {
        heading: "Record cost",
        fields: textField("Cost label", "label", "", { required: true, max: 100 })
            + textField("Amount (₹)", "amount", "", { type: "number", min: 1, max: 100000000, required: true }),
        label: "Record cost",
    }),
    "pay-cost": id => reviewAction("budget_pay", { entry_id: id }, {
        heading: "Confirm payment", description: "Mark this recorded cost as paid.",
        label: "Mark paid",
    }),
    "client-request": () => reviewAction("request", {}, {
        heading: "Request a change", description: "Your planner will review this request.",
        fields: textField("What would you like changed?", "note", "", { multiline: true, max: 400, required: true }),
        label: "Send request",
    }),
    "resolve-request": id => reviewAction("request_resolve", { request_id: id }, {
        heading: "Reply to client", description: "This reply will appear for the client who asked.",
        fields: textField("Reply", "note", "", { multiline: true, max: 400, required: true }), label: "Send and resolve",
    }),
};

document.addEventListener("click", async event => {
    const trigger = event.target.closest("button[data-action], button[data-view]");
    if (!trigger) return;
    const data = actionState.snapshot;
    if (trigger.dataset.view && data) {
        const next = trigger.dataset.view;
        if (!(menus[data.role] ?? menus.worker).some(([view]) => next === view)) return;
        if (!assistant.current && next !== actionState.view && (askingInsights() || (next === "analytics" && insights.ask))) resetVoiceContext();
        actionState.view = next;
        saveViewLink();
        render(data);
        refreshDashboardData(data);
        const active = byId("nav").querySelector('[aria-current="page"]');
        active?.focus();
        return;
    }
    const action = trigger.dataset.action;
    if (!action) return;
    const id = trigger.dataset.id;
    try {
        if (actionHandlers[action]) await actionHandlers[action](id, data);
        else if (data && ["ack", "start", "done", "clear_block", "assign"].includes(action)) {
            taskAction(action, list(data.tasks).find(task => task.id === Number(id)), data);
        }
    } catch (error) {
        notice(error.message, true);
    }
});

byId("review-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (!dialogSubmit) return;
    const values = Object.fromEntries(new FormData(event.currentTarget));
    const submit = byId("dialog-submit");
    const errorMessage = byId("dialog-error");
    errorMessage.hidden = true;
    submit.disabled = true;
    if (activePlayback?.player === draftPlayback) haltPlayback();
    try {
        const afterClose = await dialogSubmit(values);
        closeDialog();
        if (typeof afterClose === "function") afterClose();
    } catch (error) {
        errorMessage.textContent = error.message;
        errorMessage.hidden = false;
        if (error.status === 409) void refresh({ force: true });
    } finally {
        submit.disabled = false;
    }
});

byId("review-form").addEventListener("input", () => {
    if (activePlayback?.player === draftPlayback) haltPlayback();
});

dialog.addEventListener("close", () => {
    if (!dialog.open) {
        activeVoiceProposal = null;
        dialogSubmit = null;
        if (activePlayback?.player === draftPlayback) haltPlayback();
        assistant.reviewClosed();
    }
});

for (const player of [playback, draftPlayback]) {
    player.addEventListener("playing", () => {
        if (activePlayback?.player === player) playbackStatus(player);
    });
    player.addEventListener("ended", () => {
        if (activePlayback?.player === player) activePlayback.finish();
    });
    player.addEventListener("error", () => {
        if (activePlayback?.player === player && activePlayback.media) fallbackReadback(activePlayback);
    });
}

byId("record").addEventListener("click", () => {
    if (recorder.state === "recording") recorder.stop();
    else {
        assistant.stop();
        haltPlayback();
        recordingContext = currentVoiceContext();
        void recorder.start();
    }
});

byId("cancel-recording").addEventListener("click", () => {
    if (recordingAssistant) assistant.pauseMicrophone();
    else recorder.cancel();
    voiceStatus("Recording discarded.");
});

byId("voice-form").addEventListener("submit", async event => {
    event.preventDefault();
    const text = textEntry.value.trim();
    if (!text) {
        voiceStatus("Type a short update or question first.", true);
        return;
    }
    if (!assistant.current && actionState.snapshot?.role === "worker" && trialRemaining !== 0) {
        assistant.start(undefined, { textMode: true });
    }
    const session = assistant.current;
    const sent = await sendUpdate("/api/propose/", { ...currentVoiceContext(session), text },
        askingInsights() ? "Checking the event data…" : "Preparing your update…", session);
    if (sent && textEntry.value.trim() === text) textEntry.value = "";
});

for (const event of ["focus", "input"]) {
    textEntry.addEventListener(event, () => {
        if (recordingAssistant) assistant.pauseMicrophone();
    });
}

byId("voice-example").addEventListener("click", event => {
    textEntry.value = event.currentTarget.dataset.example;
    textEntry.focus();
});

window.speechSynthesis?.getVoices();
workerPhoneLayout.addEventListener("change", () => {
    if (actionState.snapshot?.role === "worker") positionWorkerWorkspace("worker");
});
document.querySelector('form[action="/logout/"]')?.addEventListener("submit", () => {
    try {
        Object.keys(sessionStorage).filter(key => key.startsWith(queuePrefix)).forEach(key => sessionStorage.removeItem(key));
    } catch {
        // The browser can disable session storage. Server sign-out still proceeds.
    }
});
window.addEventListener("pagehide", () => {
    assistant.stop();
    recorder.cancel();
    haltPlayback();
});
document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible") assistant.stop();
});
window.addEventListener("online", () => void refresh({ force: true }));
window.addEventListener("offline", () => renderSync("Offline · last confirmed view", "stale"));
const unavailable = microphoneAvailability();
if (unavailable) voiceStatus(unavailable, true);
void refresh();
setInterval(() => {
    if (document.visibilityState === "visible") void refresh();
}, 2000);
