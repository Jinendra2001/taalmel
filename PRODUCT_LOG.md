# Taalmel product log

**Everyone speaks. Everything connects.**

New-session handoff, updated 8 December 2026. Read this for the decisions and verified state, [Product thinking](docs/PRODUCT_THOUGHTS.md) for Jai’s intent and working examples, [the Markdown PRD](docs/PRD.md) for the target design and tool contracts, and [Architecture](docs/architecture.md) for the original prototype’s implementation notes.

## How the idea evolved

Taalmel began with a question about Indian field crews. Could a planner delegate work by voice, let crew members report progress the same way, and ask for the current picture while moving between teams? Radios already get a message to the right people quickly. The product opportunity was to carry that message forward into decisions about timing, handoffs, staffing, and what the client needs to know.

On a large crew, a manager can hear about a delay without knowing which other teams now have to wait. Workers may give updates in different languages while their hands are occupied. A useful voice workflow lets them speak as they work, review the task and proposed change, and see the next action. Once reviewed, the change can update the shared plan and help the planner explain what changed.

Weddings and live events are the first use case. A Sangeet gives the prototype a concrete chain from transport to photography to production to a family-facing milestone. Similar handoffs are easy to imagine on film crews and at venues. Aircraft turnaround remains a fictional future illustration of dependencies between crews. Any aviation application would be a separate, safety-critical undertaking with its own operational requirements.

The research dossier and PRD turned the idea into a five-role prototype and a Build for Bharat demonstration. We chose a browser build to make it easy to try, a sample event to show a full handoff, and a separate public product site with The App, The Idea, About Jai, and Contact. The demo narration uses Hindi and English. Field testing still needs to cover the languages, accents, and noise levels crews actually work with.

The original conversation was **Voice Product Ideas**. Jai started from an event head delegating by voice, the team reporting progress back, and the head asking what was happening. The critique was that a walkie-talkie already handles a call. A durable, scoped record of handoffs, timing and outcomes is what gives the information another use. The first submission deliberately framed the problem around large on-ground crews, with weddings and films as settings. The initial product wedge remains Indian weddings and live events. The public hero dropped its geographic label. Expansion to other markets is a product thought, with no public expansion claim.

The original research included first-party material from Pulse, Bekkn, Zello, Orion Labs, Timeline Genius, Microsoft, and the Assaia/Frontier Audio partnership, plus substitutes such as radios, WhatsApp and shared runsheets. Those findings informed the design and do not establish exclusivity. The editable original PRD and research dossier were delivered as DOCX and PDF in the parent task’s `outputs/` directory. The original document generators and dated source catalogue are in the parent task’s `work/prd.py`, `work/dossier.py`, and `work/sources.py`. The source repository’s `origin/main` at `ade9841` contained `PRODUCT_LOG.md`, `README.md`, and `docs/architecture.md`, with no Markdown PRD. The new `docs/PRD.md` is the portable engineering handoff.

## Build and release history

| Work delivered | Anchor in Git history or verification |
| --- | --- |
| First browser prototype | Django, session and CSRF auth, five role workspaces, confirmation, deterministic schedule graph, replay of eligible reviewed crew actions, published client view. `a7ac3c5`, `5d638fc`. |
| Private repo and hosted demo | Render Singapore web service and PostgreSQL. Hosted fixture access separate from public access. `1852653`. |
| Early speech fixes | Short clips, mixed-language recognition, compact 24-hour times, regional evening expressions, and review readback. `eb98447`, `dc6c7a0`, `23cfa5a`. |
| Website and input audit | Product, Idea, About Jai, Contact, favicon, timestamped raw inputs with review status, event-scoped log and analytics. `5248e9d`, `e9bc7c3`, `3de1a37`. |
| No-login trial | Worker, Boss and Client roles share two submitted turns and a cloned synthetic event for one hour. Confirming a draft and replaying a reply preserve the turn count. `009c54c`. |
| Spoken assistant | Sarvam reply playback, automatic language selection, one-tap greeting, hands-free short turns in the foreground, follow-up topic and “show details” navigation. `9c8490b`, `6fcddc1`, `c7bb088`, `c603125`, `ade9841`. |
| Live voice diagnosis | Synthetic English and Hindi questions reproduced repeated summaries. Client catch-all template reused the same milestone and check-in for unlike questions. One plausible language failure was the app preferring a Hindi provider hint on a plain English transcript. The original user audio was unavailable for diagnosis. |
| Production-design decision | Keep PostgreSQL authoritative. Introduce organization/event grants, versioned schedules, confirmed task history and versioned client publications before a real pilot. First code changes belong in a feature branch with PostgreSQL integration tests. |

Public entry is [taalmel.onrender.com](https://taalmel.onrender.com/). The public role picker is [/demo/](https://taalmel.onrender.com/demo/). The authenticated workspace uses `/login/` and fixture users from `seed_demo`. Hosted credentials and provider keys live in Render environment settings. Use only synthetic data in the public trial. The final demo video opens with the logo and a short Codex narration, then walks through the Mehta Sangeet with Hindi and English audio. The video, captions and edit exports are in the parent task’s `outputs/` directory.

Render metadata and the 7 December email verified that `taalmel-db` was available on the free plan on 8 December, with suspension scheduled for **28 December 2026 at 14:44 IST**. Export and test-restore a private backup before that deadline if the stored demo history is worth keeping. Render provides a 14-day paid recovery window after suspension. Decide separately whether the public demo warrants an in-place paid database upgrade. The design and local experiments do not require a cloud migration. The hosted free web service’s cold start was measured at approximately 33 seconds versus 0.14 seconds for the warm request. Those were spot measurements. [Render’s free database policy](https://render.com/docs/free#free-postgres)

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

### Baseline rerun on 8 December

I reran the documented flow on an isolated seed database against `main` at `ade9841`. An audio upload used a synthetic transcription fixture. Django handled the actual intent extraction, authorization, writes, schedule calculation, and response assembly. The voice API returned ready-to-speak text. This run did not benchmark live Sarvam, device speakers, microphone behavior or field conditions.

- “Transport handover expected at 18:10” returned “I heard 18:10 IST for the estimate. Check the draft before saving.” The task stayed unchanged until confirmation. The journal preserved the transcript, actor `worker`, English language code, distinct receipt and confirmation timestamps, and `confirmed` status.
- After confirmation, transport → portraits → stage cue → entrance drove **18:05 planned → 18:25 forecast**. The client still had the previously published **18:05**. The explicit analytics query “How could we finish faster?” simulated a five-minute portraits slot and showed **18:20**, with a possible recovery of five minutes. Applying the reviewed preview and publishing were separate manager actions.
- The budget query returned **₹86,000 committed**, including **₹62,000 paid**, against **₹1,20,000 approved**, leaving **₹34,000 uncommitted**. It returned a sentence without a chart and had no estimate for further costs.
- “Is everything going all right?” and “Where will guests wait?” got the same generic milestone answer. This reproduces the failure the user reported. After publication, “Tell me what’s going on?” returned the approved **18:20** and **18:00** check-in. “Show me the details” opened the published Event insights view.

The follow-on experiment is on local branch `draft/agent-harness-local` in the `taalmel-agent-lab` worktree. Its goal is to verify a bounded display choice and a scoped driver check-in round trip against this baseline. See the local rehearsal section at the end for the measured results.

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

## Local agent rehearsal on 8 December 2026

Tests used the synthetic Mehta Sangeet seed. The API rehearsal replaced Sarvam transcription with fixed transcripts and exercised Django’s real confirmation, journal, forecast and permissions. The browser rehearsal used typed turns through the Voice Assistant. Speech text and the workflow were verified. Live recognition, spoken playback quality, field noise and multilingual handoff reliability still need a device rehearsal.

| Prompt or action | Observed in the local draft |
| --- | --- |
| Worker reports “Transport handover expected at 18:10” and confirms the draft | The journal records who spoke, their detected test language (`en-IN`), the original transcript, when it was received and when it was confirmed. The linked ETA starts affecting the plan after confirmation. |
| Manager asks “Where are we losing time?” | The assistant names Transport handover, quotes the confirmed 18:10 report and opens the timetable. Grand entrance is forecast for 18:25, 20 minutes after plan, via portraits and the stage cue. |
| Manager asks “How could we finish faster?” | A five-minute portraits slot projects 18:20 and a five-minute recovery, conditional on Photography delivering it. The preview leaves the 18:25 live forecast in place until a manager applies the change. The client sees the old 18:05 milestone until a new one is published. |
| Manager asks “How are we doing on budget?” | The reply and chart use the same seed values. Of ₹1,20,000 approved, ₹62,000 is paid, ₹24,000 is committed and unpaid, and ₹34,000 is uncommitted. At 390 CSS pixels, the three proportions and labels remained readable. An over-budget fixture returned the facts without rendering the composition bar. |
| Manager asks for progress by team, then for a voice-only reply | The first request renders a team progress bar in the current view. A speech-only request clears the previous report and returns a short reply. It does not mute the conversation or change the live plan. |
| Client asks “Is everything going all right?” and then “Where will guests wait?” | The first reply says the planner has yet to publish overall health and gives the approved 18:05 entrance. The second says there is no approved answer about waiting. After the manager publishes 18:20, “Show me the details” opens the client’s approved timetable. |
| Client asks “Where is the driver?” | With no approved estimate, the assistant offers to check. “Could you check with the driver?” opens a draft. Confirming creates one pending in-app check-in for the assigned driver. Repeating the request while pending reuses it. |
| Driver answers “I’ll be there in 10 minutes. I’m stuck in traffic” at the simulated 17:43 clock | The worker reviews 17:53 IST. After confirmation, the requesting client can ask “Has the driver replied?” and hear the estimate attributed to the driver. Traffic stays in the internal journal. Other clients do not see the check-in. The published grand entrance still reads 18:05 in this separate seed run. |

The callback uses an explicit request and a confirm-to-share step. The local worker receives it in an open workspace. The experiment does not deliver a telephone call, background push or GPS location. To carry the callback into a field pilot, validate that qualified status questions can offer a check-in, deduplication and expiry work, and a lead can follow up when a worker cannot respond. Any worker-facing prompt must leave room for the worker to answer once safe.

### How to reproduce

Use the `draft/agent-harness-local` worktree and a fresh, disposable SQLite file. The default local demonstration accounts are `worker`, `manager`, `owner` and `client`, with password `taalmel-demo` in the fixture. Keep these on localhost.

```sh
export TAALMEL_SQLITE_PATH="$(mktemp /tmp/taalmel-rehearsal.XXXXXX)"
export TEXT_PROVIDER=rules
python manage.py migrate
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8823
```

Open `/login/?next=/app/`, sign into each role and use **Voice Assistant**. Start the driver flow from a fresh seed as the client, request and confirm the check-in, use **Respond** on the driver card, then return as the client and ask for the reply. In a separate fresh seed, run the handoff scenario and keep the manager and client views open to compare the forecast and approved publication.

```sh
python manage.py test operations.tests_assistant operations.tests_driver_checkins operations.tests_insights
python manage.py makemigrations --check --dry-run
```

The implementation is a local draft. The proposed PostgreSQL schema, broader tool harness and production rollout checks are in [PRD](docs/PRD.md).
