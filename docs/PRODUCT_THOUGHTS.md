# Taalmel product thinking

**Everyone speaks. Everything connects.**

Working notes from Jai’s product conversations through 8 December 2026. The [product log](../PRODUCT_LOG.md) tracks what shipped and what we tested. The [PRD](PRD.md) translates these ideas into behavior, data and checks. Values and dialogue here are illustrative unless identified as fixture results.

## The problem we started with

A radio lets a crew member tell a colleague something immediately. When several teams are doing interdependent work, somebody still has to work out which handoff is late, what it affects, whether recovery is possible and what the client needs to know. Timing and knowing what to do next matter just as much as reaching somebody. Workers and supervisors may also use different languages. A worker ought to be able to speak the way they usually speak, including switching languages in the same sentence.

The first version of the hackathon problem statement sounded like a wedding planning app. Jai’s correction was to describe the whole on-ground coordination problem first and use weddings and film crews to show where it hurts. Indian weddings and live events give us a concrete first group to learn from. The public site describes ground operations without a geographic label. Jai has mentioned possible expansion across Asia and beyond as a future thought.

Jai’s experience with Wispr Flow informed the interaction. A thought arrives before its polished written version. Speaking while it is fresh helps preserve details such as a vendor name, a reason or an assumption. The partner experience on the other end should feel just as natural. A worker speaks one sentence, hears what the app understood and can correct it. A client on a phone can listen to a short status without having to look at the screen. A planner can ask a follow-up in their own words and get a useful next step.

## How a report becomes a decision

1. Capture who spoke, when the app received it, which language was detected and which event it belongs to. Keep the original transcript for authorized review under an explicit retention policy. The log should show proposed, confirmed, corrected and failed turns distinctly.
2. Link the reviewed report to the task and record the evidence. Preserve the original estimate and its correction history. A time narrated by a worker, the receipt timestamp, the clock used for the schedule and the confirmation timestamp can all differ. Relative estimates need a reference clock.
3. Recalculate the operational picture from confirmed state. Put the binding handoff, affected teams and the available options in front of the right people. Make stale or missing information visible and give team leads a way to back-check it.
4. Share the outcome a person is allowed to see. The organization head can open wedding one or wedding two. An event manager sees the event they run. A lead and worker see what they can act on. The client can ask what is happening, what changed and when to expect the next update. Financials, resource problems and raw worker reports remain internal.

## Situations the experience needs to handle

| Someone says | What Taalmel should do |
| --- | --- |
| A worker asks “कितना time लगेगा गाड़ी आने में?” | Speak a short answer in the language used, with a confirmed estimate or an honest status. Offer more detail only if it helps. If the worker needs an approved nearby handoff, show that task. |
| A client asks “Where is the driver?” | Use the latest available requester-safe estimate and attribute it. If there is none, offer to check with the assigned driver. A plain question does not need to send a duplicate request. |
| The client says “Yes, check with the driver.” The driver says “I’ll be there in 10 minutes. I’m stuck in traffic.” | Confirm the request and give the driver a clear prompt when they can safely answer. Resolve the relative time and read back what would be shared. In the fixture, 17:43 plus ten minutes becomes 17:53 IST. The requester can hear the confirmed estimate. Share a reason only when there is explicit authorization to publish it. The note about traffic is evidence of what the driver reported. |
| A client asks “Is everything going all right?” then “Show me the details.” | Say what the planner has actually published and say if overall health is unknown. The follow-up opens the matching customer update in the same conversation. A different question about where guests should wait deserves a separate answer, even if the answer is unavailable. |
| A manager asks “Where are we losing time?” and “How could we finish faster?” | Show the timing path and cite the report that changed it. In the Mehta Sangeet fixture, the 18:10 transport estimate pushed an 18:05 entrance to 18:25. Cutting portraits from ten minutes to five proposed 18:20 with the assumption that Photography can do it. The manager can take that decision and publish its outcome separately. |
| A manager asks “How much is left in the budget?” | Say the committed and remaining amounts, and show a readable split when the amounts form parts of a total. Forecast savings need an estimate of future spending. Clients have their own approved information view. |
| The owner asks “How much work is each worker doing?” or “Did we bring enough crew?” | Report open and completed assignments separately, plus planned workload where useful. Show unassigned tasks and coverage. Crew sizing takes comparable load, staffed hours and attendance. Completed counts alone cannot answer it. |

The prompt should sound like an ordinary question, even when it triggers complex analytics. A simple fact usually needs a sentence. A dependency problem benefits from a timetable or path. A comparison may need bars. A budget split can show proportional segments. Some users scan tables and others prefer charts, so a display can be chosen automatically with a way to change or hide it. A client can say “Show me” while the reply is being spoken. The screen and the answer should agree on which event, facts and timestamps they use.

## The bigger picture for AI

The long-term value is the information a crew can reuse from one event to the next. A leader could ask whether a similar event needed fewer crew, where paid teams spent time waiting, whether a shorter changeover is achievable, or how labor and vendor costs affected margin. Define what counts as comparable first. A Sangeet, film shoot and synthetic baggage exercise need distinct event vocabulary, measures and handoffs. Aircraft turnaround is a thought experiment for the data model. It is outside field deployment scope.

AI can interpret intent, resolve references such as “the driver” and remember the subject of a follow-up. It can fetch permitted facts, choose a useful format and speak in the user’s language. It can also select when to ask a human for a missing fact. Django and PostgreSQL own roles, task and plan state, calculations and confirmed writes. The assistant receives a small amount of authorized evidence and produces a reply that can be traced back to it. It should surface changes in the background when the event state warrants it, so nobody has to learn prompts to use the app.

Voice recognition and speech quality matter for the same reason. Use Sarvam to detect and respond to natural Indian-language speech and mixed phrases. Test it with actual workers, venue noise and weak network conditions, including the switch to text or a repeat request. The default path should not require choosing a language. Keep what the user said and what was heard visible for corrections. Save the language and the source, and provide visible controls to stop recording or playback.

## From voice or text to an answer or action

```mermaid
flowchart TD
    A["Front end<br/>One conversation with mic, typing, captions and replay"]
    A --> C["Django backend<br/>Checks sign-in, selected event and role"]
    C -->|Voice| B["Sarvam transcribes and detects language"]
    C -->|Typed message| D
    B --> D["Save the turn<br/>Who, when, event, language and transcript"]
    D --> E["Assistant understands the request<br/>Chooses an approved tool and its inputs"]
    E --> F["Server checks the tool request<br/>Applies the person's permissions"]
    F -->|Read| G["Fetch permitted facts or notes from PostgreSQL<br/>For example, get the driver's latest ETA"]
    F -->|Change something| H["Draft the action and read it back<br/>For example, request a driver check-in"]
    H -->|User confirms by voice or tap| I["Save the approved change and its history<br/>Refresh affected tasks, people or milestones"]
    H -->|User corrects the draft| E
    G --> J["Compose an answer from the returned facts"]
    I --> J
    J --> K["Sarvam speaks the reply"]
    J --> L["Choose and render a visual if helpful"]
    K --> M["Same conversation<br/>Hear the answer and continue talking"]
    L --> M
```

Voice and text lead to the same conversation. A worker can ask in their usual language and keep working while Taalmel answers. On a phone, the conversation should be the first thing the worker sees. Assignments, handoffs and analytics should be within a scroll or a spoken “Show me.” On a laptop, the wider screen can keep operational context visible beside the conversation.

The tool call happens in the backend. For “When will the driver arrive?”, the assistant selects the ETA tool and identifies the transport task. Django verifies access to that event and task, and the tool returns the available estimate, source and update time. When no permitted estimate is available, Taalmel can offer to ask the assigned driver. That action creates a draft. Confirmation sends the request and records what happened. The diagram describes the intended interaction, including voice confirmation as a product goal. See the product log for the confirmation methods and flows verified in the prototype.

`select_display` decides how much the screen can help. One ETA usually needs a spoken sentence. “Show me” can open a card for the same ETA, a blocked handoff can open a timetable, and a budget breakdown can open a proportional chart. `render_display` validates the chosen format and draws it from the same permitted facts used in the reply. It includes units and an update time, and can use a table if the figures do not form a meaningful chart.

## Where PostgreSQL and pgvector fit

```mermaid
flowchart TD
    A["Driver says<br/>I expect to arrive at 18:10. The access road is blocked."]
    A --> B["Taalmel records the input<br/>Event, speaker, timestamp and original wording"]
    B --> C["Driver reviews and confirms the ETA"]
    C --> D[("PostgreSQL<br/>Confirmed ETA is 18:10 in the task record")]
    B --> E[("Same PostgreSQL database<br/>Source note and who may see it")]
    E --> F["Start with keyword search and event vocabulary"]
    E -.->|Add if it improves multilingual search| G[("Optional pgvector in PostgreSQL<br/>A searchable numerical representation of each eligible note")]
    H["When will the driver arrive?"] --> I["Read the exact ETA the viewer is allowed to see"]
    D --> I
    J["Why couldn't the car get in?"] --> K["Search only notes this person can access<br/>Match wording such as access road blocked"]
    F --> K
    G -.-> K
    K --> L["Fetch the original note and timestamp<br/>Attribute the reason to the driver's report"]
    I --> M["Answer with the permitted facts"]
    L --> M
```

PostgreSQL keeps the exact task fields, event permissions and source records. An arrival question reads the confirmed ETA or the permitted client publication. A question about why the arrival was delayed can look up what someone reported. It returns the original note and timestamp so Taalmel can say “The driver reported the access road was blocked” and preserve the distinction between a report and verified conditions.

First try keyword search, event vocabulary and multilingual aliases. Test examples such as “Why couldn’t the car get in?” against the note “The access road is blocked,” using English, Hindi, Hinglish and transliterated variants. If tests show a meaningful improvement, pgvector can find notes with similar meaning in the same PostgreSQL database. Search within the viewer’s approved event and records, attach results to their original note, and remove the searchable copy when the source expires. The assistant still reads timing, financial and permission data from the exact records. [PostgreSQL text search](https://www.postgresql.org/docs/current/textsearch.html) · [pgvector](https://github.com/pgvector/pgvector)

## Questions to carry into the next session

- Which handoffs and status fields warrant a timed check-in? Decide based on impact, whether there is an assigned person, reply burden and how soon another team has to act. A missed or conflicting update should be visible to a lead.
- What makes a client answer useful? Ask them first whether it gave them enough warning to act. Follow up with workers about effort and corrections, and with managers about timing decisions. Include the original baseline and visible denominators.
- Which views do different crews actually need? Start with planned versus projected tasks, binding handoffs, tasks by assignee, and shared client milestones. Compare crew levels and costs only after collecting comparable actuals and covering meaningful missing records.
- What should happen when the worker is unavailable? A future check-in can expire, reroute to the designated lead or offer an update when the app is active again. The local experiment proves the explicit, reviewed in-app flow. It does not deliver push messages or telephone calls.
- How should the site explain the product? The App page should eventually show a timestamped input or screenshot and the resulting report. The Idea page should connect that example to timing, staffing and event economics. Leave the short About Jai copy open for later refinement.
- Where will search help? Try keyword search and aliases against real multilingual notes first. Add event-scoped vector retrieval if it materially improves finding the reported reason or related incident. Budget arithmetic, ETAs, permissions and schedule dependencies have their own exact queries and calculations.
