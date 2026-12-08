export const insightPrompts = {
    operations: [
        "Graph progress by team",
        "Show the timetable",
        "What is the current bottleneck?",
        "How could we finish faster?",
        "Show waiting time by team",
    ],
    published: [
        "What is the latest milestone?",
        "Show my published timetable",
        "What is the status of my requests?",
    ],
};

const journalStatuses = {
    PROCESSING: "Received",
    RECEIVED: "Received",
    TRANSCRIBED: "Transcribed",
    DRAFT: "Awaiting confirmation",
    PROPOSED: "Awaiting confirmation",
    PENDING: "Awaiting confirmation",
    PENDING_CONFIRMATION: "Awaiting confirmation",
    CONFIRMED: "Confirmed",
    REJECTED: "Rejected",
    ANSWERED: "Answered",
    CLARIFICATION: "Needs clarification",
    FAILED: "Failed",
    DISCARDED: "Discarded",
};

const journalTones = {
    CONFIRMED: "good", ANSWERED: "good", FAILED: "danger", REJECTED: "danger",
    DRAFT: "warn", PENDING: "warn", PROPOSED: "warn", PENDING_CONFIRMATION: "warn", CLARIFICATION: "warn",
    RECEIVED: "live", PROCESSING: "live", TRANSCRIBED: "live",
};

const istDate = new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata", day: "numeric", month: "short", year: "numeric",
});
const istTime = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", second: "2-digit",
});
const languageNames = typeof Intl.DisplayNames === "function" ? new Intl.DisplayNames(["en"], { type: "language" }) : null;

function journalLanguage(code) {
    const tag = String(code ?? "").toLowerCase();
    if (tag === "hinglish" || tag === "hi-en") return "Hinglish";
    if (!/^[a-z]{2,3}(?:-[a-z0-9]{2,8})*$/.test(tag) || tag === "und") return "";
    const [language] = tag.split("-");
    return languageNames?.of(language) ?? tag;
}

function stamp(value, esc) {
    if (!value) return "—";
    const date = new Date(value);
    if (!Number.isFinite(date.getTime())) return esc(value);
    return `<time datetime="${esc(value)}">${esc(istDate.format(date))} · ${esc(istTime.format(date))} IST</time>`;
}

function eventTime(value, esc) {
    if (!value) return "—";
    return /^\d{2}:\d{2}(?::\d{2})?$/.test(value) ? `${esc(value)} IST` : stamp(value, esc);
}

function legend(wait) {
    const first = wait ? "Observed" : "Complete";
    const second = wait ? "Projected" : "Remaining";
    return `<div class="insight-legend" aria-hidden="true">
        <span><i></i>${first}</span><span><i></i>${second}</span></div>`;
}

function bars(series, helpers, wait = false) {
    const { esc, empty } = helpers;
    if (!series?.length) return empty("There are no teams to compare yet.");
    const amounts = series.map(row => ({
        label: row.label ?? row.team,
        first: Number(wait ? row.observed : row.completed) || 0,
        second: wait && row.projected == null ? null : Number(wait ? row.projected : row.remaining) || 0,
    }));
    const max = Math.max(1, ...amounts.map(row => wait ? Math.max(row.first, row.second) : row.first + row.second));
    return `${legend(wait)}<ul class="insight-chart">${amounts.map(({ label, first, second }) => {
        const values = wait ? `${first} min observed · ${second === null ? "Forecast unavailable" : `${second} min projected`}`
            : `${first} complete · ${second} remaining`;
        const firstBar = `<span class="insight-bar is-first" style="--bar-width:${first * 100 / max}%"></span>`;
        const secondBar = `<span class="insight-bar is-second" style="--bar-width:${second * 100 / max}%"></span>`;
        return `<li><div class="insight-bar-label"><strong>${esc(label)}</strong><span>${values}</span></div>
            <div class="insight-bar-track${wait ? " has-parallel" : ""}" aria-hidden="true">${firstBar}${secondBar}</div></li>`;
    }).join("")}</ul>`;
}

function timetable(rows, helpers, published = false) {
    const { esc, empty, chip, clock } = helpers;
    if (!rows?.length) return empty(published ? "Your planner hasn’t published any timings yet." : "The timetable is empty.");
    return `<div class="insight-table-scroll" tabindex="0" role="region" aria-label="${published ? "Published timetable" : "Timetable"}">
        <table class="insight-table">
            <thead><tr><th scope="col">${published ? "Update" : "Task"}</th><th scope="col">Status</th>
                ${published ? '<th scope="col">Published time</th>' : '<th scope="col">Planned</th><th scope="col">Forecast</th><th scope="col">Actual</th>'}
            </tr></thead>
            <tbody>${rows.map(row => `<tr><th scope="row">${esc(row.task)}${row.team && !published ? `<small>${esc(row.team)}</small>` : ""}</th>
                <td>${chip(row.status)}</td>
                ${published ? `<td>${esc(clock(row.forecast_finish ?? row.actual_finish ?? row.planned_finish))}</td>`
                    : `<td>${esc(clock(row.planned_finish))}</td><td>${esc(clock(row.forecast_finish))}</td><td>${esc(clock(row.actual_finish))}</td>`}
            </tr>`).join("")}</tbody>
        </table>
    </div>`;
}

function requestList(requests, { esc, chip, clock, empty }) {
    if (!requests?.length) return empty("You haven’t sent any requests for this event.");
    return `<div class="compact-list">${requests.map(request => `<div class="list-row">
        <div class="list-copy"><strong>${esc(request.question)}</strong>
            <p>${request.reply ? esc(request.reply) : "Awaiting planner reply"}</p></div>
        <div class="list-tail">${chip(request.status)}
            <span class="list-meta">${esc(clock(request.submitted_at))} IST</span></div></div>`).join("")}</div>`;
}

function analyticsSummary(data, helpers) {
    const { esc, chip, card, empty, clock } = helpers;
    const { event, metrics, milestone, bottleneck } = data;
    const stats = metrics ? [
        [metrics.completed, "Complete"],
        [metrics.remaining, "Remaining"],
        [metrics.blocked, "Blocked"],
        [metrics.waiting, "Waiting"],
    ] : [];
    const published = data.scope === "published";
    const heading = published ? "Latest published milestone" : "Milestone forecast";
    const delay = milestone?.delay_minutes;
    const deviation = delay == null ? "No finish estimate" : delay === 0 ? "On plan"
        : delay > 0 ? `${delay} min behind plan` : `${Math.abs(delay)} min ahead of plan`;
    const milestoneCard = milestone ? `<section class="card insight-milestone">
        <div><p class="block-label">${heading}</p><h2>${esc(milestone.title)}</h2>
        ${milestone.note ? `<p class="insight-milestone-copy">${esc(milestone.note)}</p>` : ""}</div>
        <div class="insight-milestone-time"><strong>${esc(clock(milestone.forecast))}</strong><span>IST</span></div>
        <div class="insight-milestone-foot">${chip(milestone.status)}<span>${
            published
                ? milestone.next_check_in ? `Next check-in ${esc(milestone.next_check_in)} IST` : ""
                : `Planned ${esc(clock(milestone.planned))} IST · ${deviation}`
        }</span></div>
    </section>` : card(heading, empty(published ? "Your planner hasn’t published an update yet." : "No milestone has been scheduled."));
    if (published) {
        return milestoneCard + card("Published timetable", timetable(data.timetable, helpers, true), "All times are in IST.")
            + card("Your requests", requestList(data.requests, helpers));
    }
    const chain = bottleneck?.chain ?? [];
    const source = bottleneck?.source;
    const sourceNote = source ? `<div class="insight-source"><p><strong>${esc(source.actor)}</strong>${source.event_time
        ? ` · ${eventTime(source.event_time, esc)} event clock` : ""}</p>
        ${source.note ? `<p>${esc(source.note)}</p>` : ""}</div>` : "";
    const bottleneckCard = card("Current bottleneck", bottleneck
        ? `<div class="insight-blocker"><strong>${esc(bottleneck.title)}</strong>
            <span>${esc(bottleneck.team)}</span><p>${esc(bottleneck.reason)}</p>
            ${sourceNote}
            ${chain.length > 1 ? `<div class="insight-chain" aria-label="Affected handoffs">${chain.map(task =>
                `<span>${esc(typeof task === "string" ? task : task.title)}</span>`).join("")}</div>` : ""}</div>`
        : empty("No bottleneck has been identified."));
    return `<div class="insight-summary-grid">${milestoneCard}${bottleneckCard}</div>
        ${stats.length ? `<div class="insight-metrics" aria-label="Task counts">${stats.map(([value, label]) =>
            `<div class="card metric"><span>${label}</span><strong>${esc(value)}</strong></div>`).join("")}</div>` : ""}
        ${card("Progress by team", bars(data.teams, helpers), `Event clock ${clock(event.clock)} IST · Counts reflect task status.`)}
        ${card("Timetable", timetable(data.timetable, helpers), "All times are in IST. Forecasts reflect recorded dependencies and estimates.")}`;
}

function budgetComposition(split) {
    if (!split) return "";
    const { approved, committed, paid, committed_unpaid, uncommitted } = split;
    const amounts = [approved, committed, paid, committed_unpaid, uncommitted];
    if (!amounts.every(value => Number.isSafeInteger(value) && value >= 0)
        || approved === 0 || paid + committed_unpaid !== committed || committed + uncommitted !== approved) return "";

    const money = new Intl.NumberFormat("en-IN", {
        style: "currency", currency: "INR", maximumFractionDigits: 0,
    });
    const segments = [
        ["paid", "Paid", paid],
        ["unpaid", "Committed, unpaid", committed_unpaid],
        ["uncommitted", "Uncommitted", uncommitted],
    ];
    return `<figure class="insight-budget" aria-label="Approved budget split">
        <figcaption><strong>Approved budget split</strong><span>${money.format(approved)} total</span></figcaption>
        <div class="insight-budget-track" aria-hidden="true">${segments.filter(([, , amount]) => amount > 0)
            .map(([kind, , amount]) => `<span class="budget-${kind}" style="--share:${amount / approved * 100}%"></span>`).join("")}</div>
        <dl class="insight-budget-values">${segments.map(([kind, label, amount]) => `<div>
            <dt><span class="budget-${kind}" aria-hidden="true"></span>${label}</dt>
            <dd>${money.format(amount)}</dd></div>`).join("")}</dl>
    </figure>`;
}

export function insightReport(report, data, helpers, { read = "read-insight", dismiss = "" } = {}) {
    const { esc, card, clock, button } = helpers;
    const { answer, detail, asOf, question } = report;
    const published = data?.scope === "published";
    const explanation = detail.mode === "ai" ? "AI matched the question · Calculated from event data" : "Built-in analysis · Event data";
    const recovery = detail.scenario;
    const facts = Array.isArray(detail.facts) ? detail.facts : [];
    const controls = `<div class="inline-actions">${button("Read aloud", read)}
        ${dismiss ? button("Dismiss", dismiss) : ""}</div>`;
    return card(detail.title ?? "Answer", `<div class="insight-answer">
        ${question ? `<p class="insight-question">“${esc(question)}”</p>` : ""}
        <p class="insight-answer-text" lang="${esc(report.answerLanguage)}">${esc(answer)}</p>
        ${detail.view === "bar" && !published ? bars(detail.series, helpers, detail.metric === "wait") : ""}
        ${detail.view === "timetable" ? timetable(detail.rows, helpers, published) : ""}
        ${facts.length && !published ? `<dl class="insight-recovery insight-facts">${facts.map(fact =>
            `<div><dt>${esc(fact.label)}</dt><dd>${esc(fact.value)}</dd></div>`).join("")}</dl>` : ""}
        ${!published ? budgetComposition(detail.budget_split) : ""}
        ${published && detail.requests ? requestList(detail.requests, helpers) : ""}
        ${recovery && !published ? `<dl class="insight-recovery"><div><dt>Current forecast</dt><dd>${esc(clock(recovery.baseline))}</dd></div>
            <div><dt>With this change</dt><dd>${esc(clock(recovery.forecast))}</dd></div>
            <div><dt>Potential recovery</dt><dd>${esc(recovery.recovery_minutes)} min</dd></div></dl>
            <p class="section-note">What-if preview · ${esc(recovery.action)} The live schedule is unchanged.</p>` : ""}
    </div>`, `${explanation}${asOf ? ` · Event clock ${asOf} IST` : ""}`, controls);
}

export function analyticsMarkup(state, helpers, { ask, role }) {
    const { esc, button, card, empty } = helpers;
    const scope = role === "client" ? "published" : "operations";
    const prompts = insightPrompts[scope];
    const toolbar = `<div class="insight-toolbar">
        <div role="group" aria-label="Analytics mode" class="insight-tabs">
            <button type="button" data-action="insight-mode" data-id="overview" aria-pressed="${!ask}">Overview</button>
            <button type="button" data-action="insight-mode" data-id="ask" aria-pressed="${ask}">Ask AI</button>
        </div>
        <p>${scope === "published" ? "Planner-published updates and your requests" : "Recorded work, live forecasts and handoffs"}</p>
    </div>`;
    const promptsCard = ask ? card("Ask about this event", `<div class="insight-prompts">${prompts.map(prompt =>
        button(prompt, "insight-prompt", prompt)).join("")}</div>`, "Choose a question or use the voice desk.") : "";
    const answer = ask && state.report
        ? insightReport(state.report, state.data ?? { scope }, helpers) : "";
    const summary = state.data ? analyticsSummary(state.data, helpers)
        : card("Event analytics", empty(state.error ? "The analytics could not be loaded." : "Loading event analytics…"));
    const error = state.error ? `<div class="insight-warning" role="status"><span>${esc(state.error)}</span>${button("Retry", "insight-reload")}</div>` : "";
    return toolbar + promptsCard + `<div id="insight-answer" class="insight-answer-live" aria-live="polite">${answer}</div>` + error + summary;
}

function journalEntry(entry, esc) {
    const key = String(entry.status ?? "RECEIVED").toUpperCase();
    const status = journalStatuses[key] ?? key.toLowerCase().replaceAll("_", " ");
    const actor = typeof entry.actor === "object" ? entry.actor?.name ?? entry.actor?.username : entry.actor;
    const task = typeof entry.task === "object" ? entry.task?.title : entry.task;
    const confirmedBy = typeof entry.confirmed_by === "object" ? entry.confirmed_by?.name ?? entry.confirmed_by?.username : entry.confirmed_by;
    const source = { voice: "Voice", text: "Typed", typed: "Typed", action: "App action" }[entry.source] ?? entry.source ?? "Update";
    const role = { owner: "Owner", manager: "Manager", client: "Client", worker: "Crew member", lead: "Team lead" }[entry.role];
    const context = [role, source, journalLanguage(entry.language), entry.mode === "insights" ? "Analytics question" : "", task].filter(Boolean);
    return `<li class="journal-entry"><div class="journal-entry-heading">
        <div><strong>${esc(actor || entry.username || "Unknown contributor")}</strong><span>${context.map(esc).join(" · ")}</span></div>
        <span class="tone-chip ${journalTones[key] ?? ""}">${esc(status)}</span></div>
        ${entry.transcript ? `<p class="journal-transcript">${esc(entry.transcript)}</p>` : ""}
        ${entry.english && entry.english !== entry.transcript ? `<details class="activity-detail" data-journal-detail="${esc(entry.id)}-translation"><summary>English interpretation</summary><p>${esc(entry.english)}</p></details>` : ""}
        ${entry.summary ? `<details class="activity-detail" data-journal-detail="${esc(entry.id)}-result"><summary>Processing result</summary><p>${esc(entry.summary)}</p></details>` : ""}
        <dl class="journal-times">
            <div><dt>Received</dt><dd>${stamp(entry.received_at, esc)}</dd></div>
            <div><dt>Event clock</dt><dd>${eventTime(entry.event_time, esc)}</dd></div>
            <div><dt>Confirmed</dt><dd>${stamp(entry.confirmed_at, esc)}${confirmedBy ? `<span> by ${esc(confirmedBy)}</span>` : ""}</dd></div>
        </dl>
    </li>`;
}

export function journalMarkup(state, helpers) {
    const { esc, button, card, empty } = helpers;
    const filters = [["", "All inputs"], ["voice", "Voice"], ["typed", "Typed"]];
    const controls = `<div role="group" aria-label="Input source" class="insight-tabs journal-filters">${filters.map(([value, label]) =>
        `<button type="button" data-action="journal-filter" data-id="${value}" aria-pressed="${(state.source ?? "") === value}">${label}</button>`).join("")}</div>`;
    const emptyLabel = state.source ? `No ${state.source} inputs have been recorded for this event yet.`
        : "No inputs have been recorded for this event yet.";
    const entries = state.entries.length ? `<ol class="journal-entries">${state.entries.map(entry => journalEntry(entry, esc)).join("")}</ol>`
        : empty(state.error ? "The input log could not be loaded." : state.loaded ? emptyLabel : "Loading inputs…");
    return card("Input history",
        `${controls}${state.error ? `<p class="field-error" role="status">${esc(state.error)}</p>` : ""}${entries}
        ${state.next ? `<div class="journal-more">${button("Load older inputs", "journal-more")}</div>` : ""}`,
        "Received is the server timestamp. Event clock is the time recorded in this event’s run of show.",
        button("Refresh", "journal-reload"));
}
