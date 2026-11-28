# Taalmel architecture

[Run and demo the prototype](../README.md)

## High-level design

Taalmel is a same-origin browser app. Django owns application state and authorizes both reads and writes. The speech and language adapters recognize and interpret utterances. The dependency engine computes forecasts from confirmed records. Each browser refresh takes a role-scoped snapshot from Django, so a client and a manager can see different approved views of the same event.

```mermaid
flowchart LR
    subgraph Browser[Browser over HTTPS or localhost]
        Crew[Worker and team lead]
        Management[Manager and business owner]
        Client[Client]
        UI[Role dashboard, recorder, review and playback]
        Crew --> UI
        Management --> UI
        Client --> UI
    end
    subgraph Server[Django application]
        API[Session, CSRF and scoped API]
        Domain[Permissions and action validation]
        Forecast[Forecast, alerts and analytics]
        Release[Approved client projection]
        Voice[Speech and intent adapters]
        API --> Domain
        API --> Voice
        Domain --> Forecast
        Domain --> Release
    end
    DB[(PostgreSQL on Render, SQLite locally)]
    Speech[Sarvam transcription, translation and synthesis]
    Text[Sarvam, OpenAI or Gemini text model]
    UI <-->|Snapshots, actions and short audio| API
    Domain --> DB
    Forecast --> DB
    Release --> DB
    Voice -->|Scoped interpretation| Domain
    Voice <-->|Clip or readback text| Speech
    Voice <-->|Transcript and role-scoped context| Text
```

[`taalmel/settings.py`](../taalmel/settings.py) configures hosting, sessions, database and static assets. [`operations/views.py`](../operations/views.py) validates request shape, applies voice quotas and calls the service layer. [`operations/speech.py`](../operations/speech.py) wraps providers and the rules fallback. [`operations/services.py`](../operations/services.py) derives snapshots, enforces action permissions, calculates forecasts and saves confirmed changes. [`operations/static/operations/app.js`](../operations/static/operations/app.js) renders each role and reviews proposals. [`operations/static/operations/media.js`](../operations/static/operations/media.js) handles microphone lifecycle and codec selection.

### Role and data boundaries

| Role | Read scope | Write scope |
| --- | --- | --- |
| Worker | Assigned tasks, visible handoff status, related task Activity and rentals in their custody | Acknowledge, start, report progress or ETA, block or clear, complete, and record their rental returns |
| Team lead | Tasks and members in their team, associated Activity and team rentals | Perform crew actions within the team and reassign to eligible team members |
| Manager | Event tasks, milestones, resources, metrics, Activity and client requests, with a portfolio of their managed events | Operational actions, assignment, reasoned ETA correction, preview/application of a duration change, client publication and request replies, rental returns, spend records and simulated clock |
| Business owner | Assigned event portfolio, operational schedule, metrics, resources and approved release | Read-only |
| Client | Latest approved milestone title, time, note and check-in, plus their own requests and replies | Submit a change request for manager review |

Membership ties the authenticated user to an event. Django filters task lookups by assignment or team and rechecks permissions at mutation time, including for voice proposals and manual forms. When a dependency belongs to another crew, the worker or lead can see the handoff by team. Client snapshots return early from the internal snapshot path and use the persisted release record. An internal forecast change and a client-visible publication are separate actions. Audit rows are scoped to the reader, and recent activity in the API is bounded.

## Low-level design

### Voice and confirmation sequence

```mermaid
sequenceDiagram
    actor C as Crew member
    participant B as Browser
    participant A as Django operations API
    participant P as Speech and text adapters
    participant D as Database
    C->>B: Select task and reply language, then speak
    B->>A: POST /api/voice/ with clip and selected context
    A->>D: Load membership and role-filtered context
    A->>P: Recognize mixed-language audio and interpret transcript
    P-->>A: Transcript, detected language and structured candidate
    A->>A: Validate candidate and role scope
    alt Ambiguous speech or read-only question
        A-->>B: Clarification or grounded answer
    else Write proposal
        A->>D: Store proposal with actor, event and revision
        A-->>B: Show transcript, fields and review controls
        opt Readback enabled
            B->>A: POST /api/speak/ with display text and locale
            A->>P: Localize if needed, verify numbers and synthesize
            P-->>A: Synthesized audio
            A-->>B: MP3 playback
        end
        C->>B: Confirm or edit and confirm
        B->>A: POST /api/confirm/ with proposal ID and edits
        A->>D: Lock event, validate revision and task version, write action and audit
        D-->>A: Commit completed
        A-->>B: Updated scoped snapshot and confirmation
    end
```

Typing a phrase uses the same interpretation and confirmation path from `/api/propose/`, skipping transcription. For a read-only question, Django produces a grounded answer from the scoped snapshot. If a supported phrase pairs a completion with “what is next?”, the follow-up is computed after the completion is saved. A duration simulation returns a preview and has a separate manager confirmation to apply. When input is ambiguous, the person can select a task, clarify a field, or use the corresponding form. The review preserves the original transcript and keeps recognition language distinct from the requested reply language. Rule-based interpretation covers supported common phrases when no text provider is configured or an unavailable provider falls back.

| Interface | Data and effect |
| --- | --- |
| `GET /api/snapshot/` | Optional `event_id`. Returns permitted dashboard data, including provider availability. Visible tabs poll around every two seconds. |
| `POST /api/propose/` | JSON with `text` and optional `event_id`, `task_id` and `language`. Returns a question answer, clarification, preview or staged update. |
| `POST /api/voice/` | Multipart `audio` with the same context. Validates format and size before calling Sarvam for transcription. |
| `POST /api/speak/` | JSON display `text`, `language` and optional `event_id`. Returns MP3 or 503. The browser can offer local speech for a matching installed language. |
| `POST /api/confirm/` | JSON `proposal_id` and allowed edits. Only its creator can confirm. Confirmations expire after five minutes, check applicable revisions and act once. |
| `POST /api/action/` | Explicit form action, with current task version or event revision where required. Supports an idempotency key for retryable actions and returns a refreshed snapshot after applying. |

The event write and corresponding audit entry commit together. The service uses a database transaction and an event row lock on PostgreSQL. SQLite write contention returns a retry message. A replayed confirmation with identical details is accepted as already saved. Stale proposal or task versions require review. A browser can queue selected, already reviewed crew and lead form actions in session storage while disconnected. On reconnect they are replayed under their original event/account scope, task version and idempotency key, with conflicts surfaced for review. Voice processing and manager/client actions need connectivity. Signing out clears queued items for that browser session.

### Data model

| Record | Contents and relationship |
| --- | --- |
| `Event` | Date, venue, simulated IST minutes, revision, plan revision, approved budget. An event contains tasks, memberships, requests, assets, commitments and audit entries. |
| `Membership` | One user/event pairing with role and optional team. The user’s event scope follows these pairings. |
| `Task` | Event-scoped code, team, aliases, assignee, predecessor links, planned release/finish and duration, actual timing, progress, independent ETA and ETA confirmation time, assignment and acknowledgement, blocker and version. A milestone is a task flagged as such. |
| `Proposal` | Actor and event, structured candidate and original capture, event revision and recorded confirmation fields. Stores the review separately from the applied action. |
| `AuditEntry` | Actor/action, event and optional task, real recorded timestamp, event-clock timestamp, note and structured input. Captures relevant transcript and interpretation, or a client release or task correction. |
| `ClientRelease` and `ClientRequest` | Latest authorized publication per event. Separate author-scoped requests hold the client's note, response and status. |
| `Asset` and `BudgetEntry` | Checked-out equipment with team, custodian, due date/time and recorded return; commitments with amount in whole rupees and a separate paid marker. |

### Dependency and metric semantics

Each event is evaluated as a directed graph. An unstarted task’s projected start is the latest of its release, the current event clock and its predecessors’ available finish times. Its finish is that projected start plus duration. When a predecessor lacks a verified estimate, downstream tasks inherit an unknown forecast and the reason. A configured blocker also suppresses the task forecast. The engine rejects cross-event dependencies and cycles. A confirmed actual finish takes precedence over estimates. For active work, the engine uses a current ETA if supplied, then a recent plan-based estimate if the recorded start plus duration is still in the future. A fifteen-minute freshness window applies separately to ETA and progress updates. Forecasts stretching into the next day are unknown in this fixture engine.

| Signal | Definition and interpretation |
| --- | --- |
| Milestone baseline, forecast and slip | Baseline is the milestone’s planned finish. The computed finish is the forecast. Slip is forecast minus baseline in minutes, with unknown displayed separately. The binding handoff chain identifies the branch that drove the date when available. |
| Completed percentage | Confirmed complete tasks divided by scoped tasks, rounded to a whole percentage. A report that an individual task is 75% done and the percentage of tasks fully complete are different measures. |
| Waiting, blocked, ready and scheduled | Waiting means a prerequisite remains unfinished, blocked means a confirmed blocker on the task, ready means the prerequisites and release permit work, and scheduled means its release is in the future. The persisted task state has assigned, in progress and done; the other dashboard statuses are derived. |
| Observed and projected handoff wait | Per affected task, elapsed waiting is the positive difference between release and the latest observed predecessor finish, or the current clock for an unfinished handoff. Projected waiting is the positive difference between release and the latest predecessor forecast. A missing input makes the projected aggregate unknown. Summed waits are task-minutes and can overlap, so use milestone slip to discuss impact on the event clock. |
| Assignment acknowledgement | The interval from recorded assignment to acknowledgement, summarized as a median with sample count. Still-assigned tasks with no acknowledgement after five minutes are flagged. |
| Budget and rentals | Remaining approved spend equals allocation minus commitments. The recorded paid subtotal is included in commitments. A rental is overdue once its due date and time passes on the event clock without a recorded return. |

### Privacy and prototype limits

Audio is captured on explicit action and forwarded to the server speech provider. Taalmel persists relevant transcripts and reviewed fields. A configured text provider may receive an utterance and the visible task, member and asset context needed to interpret it. Localization and synthesis can send selected response text to Sarvam. Use synthetic data in the hosted demo. Deployment with real crew and client updates requires a decision on vendor retention, operational access and application data retention.

The server checks session and CSRF tokens, scopes each request, and applies a small per-account voice quota in the single-process demo. Playback and transcription require provider configuration for the complete server voice path. Codec negotiation and typed fallback keep basic flows accessible, while recognition accuracy, mixed-language behavior in noise, mobile permissions and installed device voices still depend on the actual recording environment. A forecast uses the available facts and acknowledges missing inputs. Progress remains self-reported, and the audit explains who confirmed a change without proving the work physically happened.

The prototype clock is manually advanced and stays within one simulated day per event. The check-in time and acknowledgement markers are dashboard signals. New verticals require data setup and deliberate choices about dependencies, acceptance and reporting. Continuous radio, native apps, notifications, live calendar or ERP integration, verified field evidence and safety-critical workflows are outside this implementation.
