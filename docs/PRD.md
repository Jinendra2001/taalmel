# Taalmel product requirements and direction

**Everyone speaks. Everything connects.**

Engineering handoff, 8 December 2026. [Product log](../PRODUCT_LOG.md) records the decisions, shipped baseline and rehearsal evidence. [Product thinking](PRODUCT_THOUGHTS.md) preserves the working examples and reasons behind them. [Architecture](architecture.md) describes the original prototype. This document describes the product we want to build. Items labelled proposed or later are design ideas to validate.

## Product problem and first market

Large on-ground crews need to coordinate under time pressure while roles, dependencies and estimates change throughout a shift. A radio call or voice message gets information to a person quickly. The planner still has to work out which teams are waiting, how much schedule is left, whether the client needs an update and what can recover time. Crew members may speak different languages, be moving or using both hands, and miss a message or forget to record a completed task.

Start with Indian wedding and live-event planners and their temporary crews and vendors. A Sangeet provides a usable example from Transport to Photography to Production to the entrance. A film crew is a good second discovery setting. A baggage or aircraft-turnaround map is an offline synthetic example of handoffs in a potentially different workflow. Aviation and other safety-critical deployments require a separate process and verified controls.

Voice is the normal input for short questions and field reports. A user can ask naturally, hear the answer in the language they used and keep working. Typing, captions, visible confirmation and manual controls remain available. A field trial must measure noise, accents, mixed-language speech, unreliable networks and the time it actually takes crews to use the app.

### Product hypothesis and measures

| Hypothesis | Pilot measure and proposed target |
| --- | --- |
| Crew reporting gets easier and yields usable data | Original PRD proposed at least 90% correct first drafts in a labelled 60-clip rehearsal, including English, Hindi and mixed speech. Count required fields, task identity and material wrong commits separately. |
| Planners identify the next risk faster | Compare time to correct milestone and binding handoff with the current radio, spreadsheet and calls workflow. Original proposal was 30% faster in a matched rehearsal with three planners. |
| Enough reports arrive in time to be useful | At least 80% of observer-marked eligible handoffs confirmed within five minutes, with denominators and gaps per crew. Raise a verification prompt for missing or stale updates. |
| Clients get a useful, timely answer | Ask the client first whether the update was clear and early enough to make a decision, then collect crew and manager feedback. Track irrelevant repetition, time to correct answer, corrections, and unauthorized disclosures. Release requires zero cross-event or wrong-client disclosures in scope tests. |
| Less confusion improves repeated events | Track preventable waits, known-on-time milestones and repeat usage. Compare only similar workloads and eventually measure staffed versus worked capacity and financial results. Original trial hypothesis was at least two of three pilot firms buying a repeat event. |

## Roles and decisions

| Role | Read and act within scope |
| --- | --- |
| Organization head | Own the portfolio of events and grant manager access for each event. Open a named event or compare comparable events. Current prototype owner access is a set of event memberships. Organization-level access and delegation are proposed. |
| Event manager | See assigned events, dependencies, resources and permitted finance. Confirm schedule decisions and preview what clients will see. Publish and revoke approved updates and handle client requests. |
| Team lead | Coordinate an assigned team and its visible handoffs. Assign eligible teammates and review discrepancies where explicitly permitted. |
| Worker | See their current assignment, relevant handoff, pending check-in and next action. Acknowledge and review reports about their work. |
| Client | See the current approved customer outcome, what changed from a previous approved version, next milestone, ETA, delay status, helpful instructions and next check-in. Read and follow their own requests. Staff retain internal timelines, raw reports, spending, staffing and internal reasons. |

An internal plan and a client publication have separate histories. A planner can allow particular client-safe statuses to refresh automatically under a written policy. In the first implementation a manager reviews the publication, and a worker can separately review a structured ETA reply to an opted-in, requester-specific check-in. The assistant handles a missing update explicitly. “I don’t have an overall status update from your planner yet. The latest published plan lists the entrance at 6:05 p.m.” is the right shape when the general status is unknown.

## Examples to preserve

- **Delay.** “कितना time लगेगा गाड़ी आने में?” should get a short spoken estimate grounded in the latest visible transport record. If a worker says they are in traffic, attribute the reason to the worker and name when they said it. Forecasting an arrival 15 minutes late requires both an ETA and a planned time. A customer can hear the approved effect on arrival or a milestone. The walkthrough uses an 18:10 transport ETA on a 17:43 event clock, a planned entrance of 18:05 and an internal forecast of 18:25.
- **Schedule recovery.** “How could we finish faster?” can show the binding handoffs and a scenario. The sample five-minute portraits option produces a projected 18:20 entrance if Photography can deliver it. The manager applies the preview only after review, then separately publishes a client update. Preserve the original baseline.
- **Budget.** “How much is left?” can mean cash unspent, budget uncommitted or projected headroom. The illustrative ₹10 lakh case has ₹6 lakh spent, ₹2 lakh committed and unpaid, and ₹1 lakh forecast over and above known commitments. It has ₹4 lakh unspent and ₹1 lakh projected headroom. Avoid double-counting settled commitments. The actual prototype fixture has a separate ₹1,20,000 budget, ₹62,000 paid and ₹24,000 committed and unpaid. Forecast headroom requires expected additional costs.
- **Meaningful follow-up.** A client asks “Is everything going all right?”, then “Show me the details.” The first reply uses the latest approved status or says it is unknown. The details command opens the same release or request status referenced in speech. A question about where guests should wait can be answered only if the approved release includes that instruction. A distinct follow-up should get its own relevant answer or a targeted clarification.
- **Callback.** If a client asks where the driver is and the current client-approved estimate is missing or stale, speak what is known and offer to check. An explicit “Check with the driver” creates a reviewable request. Once confirmed, a single in-app prompt reaches the current authorized assignee. The worker is offered a spoken prompt when already active and opted in, can answer by voice, and confirms the proposed ETA. The requester sees that confirmed check-in and can hear it from the assistant. In the lab this is an in-app workflow, with no planned access to the driver’s live GPS or phone. A pending request can be shown while waiting. No reply means unknown, with a later lead escalation policy to validate.
- **Different events.** A wedding manager wants guest-facing milestone risk and vendor handoffs. A film crew may care about setup readiness, shooting progress and scene or location changes. A synthetic baggage exercise may care about queues and turnaround handoffs. The shared operations schema, event vocabulary, measurement definitions and display choices adapt to the configured workflow.

## Proposed production PostgreSQL model

```mermaid
erDiagram
    ORGANIZATION ||--o{ EVENT : owns
    ORGANIZATION ||--o{ ORG_MEMBER : includes
    USER ||--o{ ORG_MEMBER : joins
    USER ||--o{ EVENT_GRANT : receives
    EVENT ||--o{ EVENT_GRANT : authorizes
    EVENT ||--o{ TEAM : contains
    EVENT ||--o{ TASK : defines
    EVENT ||--o{ PLAN_REVISION : versions
    PLAN_REVISION ||--o{ PLAN_ITEM : contains
    PLAN_REVISION ||--o{ DEPENDENCY : versions
    TASK ||--o{ PLAN_ITEM : schedules
    TASK ||--|| TASK_CURRENT : projects
    TASK ||--o{ TASK_ASSIGNMENT : assigns
    TEAM ||--o{ TASK_ASSIGNMENT : staffs
    TASK ||--o{ TASK_EVENT : records
    EVENT ||--o{ FINANCIAL_ENTRY : accounts
    EVENT ||--o{ SHIFT : schedules
    SHIFT ||--o{ ATTENDANCE_INTERVAL : verifies
```

```mermaid
erDiagram
    EVENT ||--o{ CONVERSATION : scopes
    CONVERSATION ||--o{ INPUT_TURN : records
    INPUT_TURN ||--o{ PROVIDER_RUN : processes
    INPUT_TURN ||--o| PROPOSAL : drafts
    PROPOSAL o|--o| TASK_EVENT : authorizes
    EVENT ||--o{ CLIENT_RELEASE : publishes
    CLIENT_RELEASE ||--o{ RELEASE_ITEM : contains
    EVENT ||--o{ CLIENT_REQUEST : receives
    EVENT ||--o{ CHECK_IN : tracks
    TASK_ASSIGNMENT ||--o{ CHECK_IN : routes
    CLIENT_REQUEST ||--o| CHECK_IN : requests
    CHECK_IN ||--o| CHECK_IN_ANSWER : resolves
    INPUT_TURN ||--o| ASSISTANT_REPLY : answers
    ASSISTANT_REPLY ||--o{ ANSWER_EVIDENCE : cites
    RELEASE_ITEM o|--o{ ANSWER_EVIDENCE : supports
    CHECK_IN_ANSWER o|--o{ ANSWER_EVIDENCE : supports
    TASK_EVENT o|--o{ ANSWER_EVIDENCE : supports
    FINANCIAL_ENTRY o|--o{ ANSWER_EVIDENCE : supports
    INPUT_TURN ||--o{ NOTE_CHUNK : indexes
    NOTE_CHUNK ||--o| EMBEDDING : may_have
```

Use stable IDs suitable for Django and enforce same-organization, same-event references at the database boundary. Use composite target keys and foreign keys where a child must match both its event and target. Test a non-owner application database role and row-level policies alongside Django authorization before a real pilot. Use UTC `timestamptz` for facts and store the event timezone for display and calendar boundaries. Existing prototype event minutes have a limited same-day meaning. Migration should preserve original timestamps, store unknown times as unknown, and baseline only values supported by the seed or a record.

`TaskCurrent` answers routine reads quickly. Confirmed task events, assignments and approved baseline revisions preserve the past with correction links and snapshots of the relevant fields. Use the event lock and record versions around confirmed writes. Use unique idempotency keys and source versions to avoid repeating a write or applying a stale scenario. Readouts return their plan version, data timestamps and freshness. Store transcripts with controlled retention and store receipts that can remain meaningful after payload removal. Evidence links are typed and scoped. Client-visible answers cite an approved release item, a consented requester-only check-in answer or their own request message.

## Agent harness and display

1. Resolve organization, event and role in a trusted server context. Save the submitted turn with actor, receipt time, source, detected locale and event-time context. Treat transcript text as input data. Then identify whether the user is asking, reporting, offering a correction or requesting an action.
2. Resolve references to current task, named handoff, milestone, client release or request. Carry a small event-bound thread of the last subject, sources and reply style. If there are two viable events or drivers, ask rather than guessing.
3. Fetch fresh, role-filtered facts with typed tools. Use deterministic code for totals, forecast, durations, budget commitments, task states and coverage. Attach record IDs, units, version and timestamp. Pull short notes when the user asks why. Distinguish the wording of a field report from verified cause and confirmed schedule state.
4. Compose the shortest useful spoken answer from those facts in the detected language. Allow controlled variation in wording, with the same numbers, facts and attribution. Provide an accessible transcript for correction and replay. If language signals conflict, use the current utterance and context, then let a natural correction such as “English please” switch the reply. Avoid inferring the user’s language from a single low-confidence signal.
5. Choose a display only when useful. A question about one arrival mainly needs speech, optionally an ETA card. Schedule comparisons suit a timeline and before/after table. Breakdown of budget use and remaining commitments suits a stacked bar. A percentage does not need a fabricated denominator, and a missing forecast is shown explicitly. A server-validated display specification names a supported renderer, approved metric and source IDs. The renderer builds the view and labels using the same facts as the spoken answer.
6. For a proposed write, describe the effect and target in the review. Confirmation applies through the existing domain authorization, version and replay guards. For a check-in, reply immediately with pending status after confirmation. A separately delivered completion notification can be heard if the app is active and the person has opted in.

### Tool catalog and priority

| Priority | Capability and example name | Contract and boundary |
| --- | --- | --- |
| First | Resolve entity and topic · `resolve_subject` | User’s phrase plus recent authorized subject gives an unambiguous entity ID or choices. Request context comes from the server. |
| First | Role-scoped situation · `get_event_status` | Return approach-relevant health, top milestone, open blockers or the approved client view, with timestamps and evidence. |
| First | Arrival and field update · `get_task_forecast`, `get_latest_task_report` | Separate planned finish, projected finish, estimate source, actual finish and freshness. Internal reports stay role-scoped. |
| First | Schedule reasoning · `explain_handoff_delay`, `get_timetable` | Return binding path, affected downstream tasks and planned/projected/actual windows, including unknown values. |
| First | Budget position · `get_budget_position` | Manager/owner returns approved allocation, paid subtotal, unpaid committed, uncommitted balance, and an optional forecast with coverage and basis. |
| First | Approved history · `get_client_release`, `compare_client_releases` | Restrict to the correct audience and approved facts. Explicitly mark missing health status or insufficient versions. |
| First | Task and client draft · `draft_task_update`, `draft_client_release` | Validate mutable fields, target IDs, effective time and expected revision. Return review payload. A separate user confirmation commits. |
| First | Check-in lifecycle · `draft_driver_check_in`, `get_my_check_ins`, `draft_check_in_reply` | Route confirmed request to current allowed assignee, return existing pending ID on duplicate, and expose reviewed shareable ETA only to requester. |
| First | Analytics · `get_event_metrics`, `preview_plan_change` | Role-scoped calculation of completion, delay, wait or scenario. Label metric denominator, rule, source time and covered observations. Scenarios provide assumptions and impact. |
| First | Presentation · `select_display`, `render_display` | Infer useful format from the question, available facts, role and preference. Validate metric and chart types before rendering. Use sentence, card, bar, composition, timeline, or table. Keep labels readable and values comparable. |
| First | Reply composition · `compose_grounded_reply`, `speak_reply` | Ground creative language in the returned facts. Apply language, brevity and attribution constraints. Generate speech with Sarvam and keep a textual answer available. |
| First | Reliability · `get_freshness`, `get_reply_evidence` | Detect obsolete ETAs, unknown fields and stale plan/version. Offer clarification, check-in or escalation based on context and explicit user intent. |
| Later | `search_report_notes`, `compare_event_cohort` | Retrieve matching source text under event and viewer policy. Compare historical events only after comparable templates and verified data accrue. |
| Later | `get_crew_capacity`, `get_margin_position` | Join staffed and attended hours, actual task involvement and comparable workloads. Join recorded revenue and full costs with documented currency and accounting assumptions. |
| Later | `plan_check_in_escalation`, `notify_recipient` | Durable retries, acknowledgement, timeout and escalation, with explicit channel policies. Notifications contain only what the recipient may see. |

The initial tools can be ordinary Django service functions behind a bounded dispatcher. Add a model to select intent and compose within typed evidence. Its quality is judged on unscripted answers and consistent permissions. Taalmel can compute state and surface changes after confirmation without asking a user to choose a report or prompt a model. Start with understandable scope and measure inference cost, end-of-speech latency, audio generation failures and interpretation corrections before increasing complexity.

## Retrieval and analytics decisions

Keep exact IDs, dates, budgets, histories, role grants and schedule calculations in PostgreSQL. Start note search with event and task filters, keyword search, multilingual aliases and timestamps. Build a test set of real English, Hindi, Hinglish and other scoped phrases. Add `pgvector` if semantic retrieval materially improves finding valid evidence, such as matching “access jam at the gate” with “road blocked outside the venue.” Do the same comparison on transliterated notes. Use authorized documents only, remove indexes when source data expires, keep original record references, and benchmark recall and latency under event filters. Review policy at query time. [PostgreSQL full-text search](https://www.postgresql.org/docs/current/textsearch.html) · [pgvector](https://github.com/pgvector/pgvector)

Progress uses confirmed completed work divided by eligible work items, excluding zero-duration milestones. Delay is forecast or confirmed finish minus the frozen baseline. Waiting task-minutes may overlap and should stay separate from calendar delay. Assignee workload shows open tasks and assigned planned minutes. Task cycle requires accepted start and finish observations. Staffing recommendations require actual capacity, attendance and workload, and margin requires revenue and full direct costs. Missing evidence should remain visible and should not be used to score workers.

## Implementation order and exit checks

1. **Prototype rehearsal.** Exercise a worker-confirmed delay, a manager’s forecast and scenario, and a client publication. Add the role-aware display seam and in-app check-in experiment locally. Test alternate phrasing, missing info, duplicate requests, review confirmation, stale sessions and wrong role/event reads.
2. **Production data foundation.** Add PostgreSQL CI and production-like fixture restore tests, then additive migrations for organizations, event grants, same-event constraints, real timestamps, schedule versions and confirmed task history. Preserve scope on reads, jobs and migrations. Segregate synthetic public demos from real pilot data.
3. **Client and voice evidence.** Implement versioned approved releases, structured status and next check-in, scoped answer evidence, retention controls, role revocation and a multilingual eval set. Establish honest unknown and fallback behavior. Verify approval and client-safe display across writes, replies, audio and replays.
4. **One crew rehearsal and repeat decision.** Observe the actual workflow, obtain permission for voice capture, stress test noise and network, and review actionable results with client and crew. Add scheduling and push channels only with approved delivery policy. Expand measurements when real evidence warrants it.

The existing prototype, the local branch experiments and the proposed production design are tracked separately in the [product log](../PRODUCT_LOG.md).
