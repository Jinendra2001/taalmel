# Taalmel product log

**Everyone speaks. Everything connects.**

## How the idea evolved

Taalmel began with a question about Indian field crews. Could a planner delegate work by voice, let crew members report progress the same way, and ask for the current picture while moving between teams? Radios already get a message to the right people quickly. The product opportunity was to carry that message forward into decisions about timing, handoffs, staffing, and what the client needs to know.

On a large crew, a manager can hear about a delay without knowing which other teams now have to wait. Workers may give updates in different languages while their hands are occupied. A useful voice workflow lets them speak as they work, review the task and proposed change, and see the next action. Once reviewed, the change can update the shared plan and help the planner explain what changed.

Weddings and live events are the first use case. A Sangeet gives the prototype a concrete chain from transport to photography to production to a family-facing milestone. Similar handoffs are easy to imagine on film crews and at venues. Aircraft turnaround remains a fictional future illustration of dependencies between crews. Any aviation application would be a separate, safety-critical undertaking with its own operational requirements.

The research dossier and PRD turned the idea into a five-role prototype and a Build for Bharat demonstration. We chose a browser build to make it easy to try, a sample event to show a full handoff, and a separate public product site with The App, The Idea, About Jai, and Contact. The demo narration uses Hindi and English. Field testing still needs to cover the languages, accents, and noise levels crews actually work with.

## What the browser prototype does

| Role | A typical walkthrough |
| --- | --- |
| Worker | Read their assignment, acknowledge it, and report an ETA, progress, a blocker, or completion. Review the structured draft before the app applies a task change. |
| Team lead | See their team’s work and incoming handoffs, coordinate assignments within the team, and act on its tasks and equipment. |
| Manager | See current milestones, schedule, and blockers. Review the input log, run a duration simulation, apply an approved plan change, and publish an update with an optional check-in. |
| Boss or business owner | Choose an assigned event from the portfolio. See progress, timing and bottlenecks, trace the relevant updates, and ask for charts or schedules. |
| Client | See the most recent approved milestone and check-in. Submit a request and read their own replies. The published information also feeds the client’s question view. |

### Timestamped inputs

A submitted voice or typed turn that enters processing gets an input receipt tied to the event, person, role, source, and server time. The entry can hold the transcript, interpreted task, processing result, and linked proposal. A confirmed proposal adds a separate confirmation time. The simulated event time is recorded alongside those real timestamps. A failed transcription can still leave a receipt with its failure status.

The owner and manager can filter the event’s input log by source. Event membership governs access. The separate action audit records committed task or plan changes, including direct form actions. These records tell a reviewer what was reported, who confirmed it, and which change the app saved. In a field pilot, a lead would still need a way to reconcile the record with work that happened without an update.

### Analytics and questions

The event dashboard counts confirmed work tasks done and remaining, shows active and waiting work by team, and lays out planned, projected, and actual times. The completion denominator excludes zero-duration milestones. Observed and projected handoff waits are task-minutes that can overlap. Milestone slip compares the current forecast with the planned milestone time and provides an event-level view of timing.

The dependency engine evaluates tasks in predecessor order. Planned release, the event clock, prerequisite finishes, and fresh ETAs determine when downstream work can start. An active blocker or missing prerequisite finish leaves the affected forecast unknown. Where available, the identified timing dependency includes the matching confirmed report and its note.

Questions can pull up a progress chart, handoff waiting chart, timetable, bottleneck explanation, or schedule simulation. In an authenticated workspace, an optional text provider selects a supported report from the question. The report and all figures come from authorized database records and the dependency calculation. The deterministic rules mode covers common prompts without an external model. The client’s report scope follows their published view and own requests.

### A traceable example

| Action in the Mehta Sangeet fixture | Result |
| --- | --- |
| Start at the simulated 17:43 IST event clock | One of four work tasks is complete. The grand entrance is planned and published for 18:05. |
| Worker reviews and confirms an 18:10 Transport handover ETA | Couple portraits and the stage cue move in the forecast. The entrance is projected for 18:25. |
| Planner asks what happens if portraits take five minutes | The duration simulation projects an 18:20 entrance, five minutes earlier than the live forecast, if Photography can deliver the shorter session. |
| Manager applies the revised plan and publishes the milestone | The client’s 18:05 publication can be replaced with an approved 18:20 update and check-in. |

These times explain the prototype. A rehearsal would be needed to measure time gained in actual work.

## Public trial and private workspace

The public demo opens at `/demo/`. Visitors choose a worker, boss, or client role and explore a synthetic event. The sandbox is separate from authenticated events and their input log. Sample interactions let visitors see what a reviewed voice update changes and how the same event looks through different roles.

The one-hour trial shares two submitted turns across its roles. Browsing, role changes, and confirming a draft preserve the remaining turns. The server applies hourly trial-start limits per connection peer and a daily limit for the service. Public demo answers use built-in reports. Sarvam detects the spoken language and reads back the reply. Each public reply can be synthesized once, with replay handled in the browser. Use synthetic details in a public trial.

The voice assistant begins with a bundled Sarvam welcome. Once started, the browser alternates between listening and speaking. A request to show details can open the assigned work, published client update, or operational analytics while the assistant replies. The greeting is free, and each submitted question counts as one turn. The web session runs in the active workspace tab.

Authenticated workspace access is distributed privately. Each event uses membership and role checks for data reads and writes. Owners and managers can view operational inputs. Clients see the approved publication and their own requests. The app uses Django sessions and CSRF protection. The private speech quota is fifteen counted calls per account per minute in the current single-process setup. Production scale would require a quota shared across application instances.

The app captures audio on an explicit browser action and submits the clip for transcription. The saved journal contains the transcript, detected language, and timestamps. A configured operational text provider may receive the utterance and role-scoped context needed to interpret a worker update. Analytics routing sends the question and allowed report names, and the results are assembled within Taalmel. For spoken replies, Sarvam can localize a grounded response and synthesize it in the detected language. A field pilot needs agreed transcript retention, provider data handling, and a process for correcting or removing personal data.

Render’s free Django service wakes up after an idle period. The public pages can move to static hosting in a later release while the demo and workspace continue on Render. An always-on web service is another option when the trial needs a consistently fast first request.

## What to validate next

1. **Run a rehearsal with one crew.** Ask clients first whether they got a clear update early enough to act, then collect feedback from workers, team leads, and planners. Measure confirmation corrections, time for a planner to find the binding handoff, and on-time milestone rate. The PRD’s pilot target is at least 80% of eligible observed handoffs confirmed in the app within five minutes.
2. **Close the reporting loop.** Decide which handoffs need a timed check-in and who should follow up when an update is missing. Test reminder timing and lead back-checks with a crew. Review whether the dashboard helps managers prioritize without treating missing reports as evidence of poor performance.
3. **Expand analytics from the recorded work.** Start with a timetable showing planned and projected task windows and a workload view by assignee, including unassigned tasks. Show open assignments and planned task minutes. Use confirmed start and finish times for elapsed durations, with coverage shown. For staffing comparisons, gather comparable event scope, crew hours, and attendance. Margin comparisons also need recorded revenue and full labor and vendor costs.
4. **Test search before adding infrastructure.** Keep relational records authoritative for counts, times, money, and access. If pilots show value in finding related notes across a long event history, test keyword search first and compare it with event-scoped vector retrieval. Results should carry a timestamp and record reference, and apply permissions before retrieval. The report engine can still calculate charts and what-if comparisons from authorized structured data.
5. **Expand with configurable event templates.** Model the role permissions, handoffs, and high-priority updates for the next crew type before adapting the dashboard. Field-tested capture, review, and forecasting should guide decisions about a native app and integrations.

See the task graph rules and authenticated action endpoints in [Architecture](docs/architecture.md).
