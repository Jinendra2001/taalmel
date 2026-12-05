# Taalmel

**Everyone speaks. Everything connects.**

Taalmel is a voice-first operations desk for on-ground teams in India. Crew members report progress, timing or problems as they work. Team leads coordinate handoffs, managers see how changes affect the schedule, business owners follow several events, and clients see the milestone updates their planner publishes. The browser prototype uses a synthetic sangeet and exhibition. All demo names, dates, schedule figures and budget amounts are illustrative.

## Hosted prototype

Open the [public trial](https://taalmel.onrender.com/demo/) and choose Worker, Boss, or Client. Each browser trial has its own synthetic event and two voice or typed conversation turns shared across its roles. You can still browse and confirm a pending draft after using both turns.

Use the [private workspace sign-in](https://taalmel.onrender.com/login/) for the full walkthrough. The six fixture accounts are `worker` (Aman Shah), `photo` (Ishaan Verma), `lead` (Neha Kapoor), `manager` (Riya Sharma), `owner` (Arjun Rao) and `client` (Anaya Mehta). Find the hosted fixture password as `TAALMEL_DEMO_PASSWORD` in the [Render service environment](https://dashboard.render.com/web/srv-dc59q0uc6qcc73899vcg/env). Use `manager` for operational admin actions. See the [product log](PRODUCT_LOG.md) for decisions and next steps.

## Run locally

Use the Python version in [`.python-version`](.python-version). Run these commands from the project directory after cloning the private repository with your authorized GitHub account.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Open [Taalmel on localhost](http://localhost:8000/). The fixture password is `taalmel-demo` for a fresh local database unless `TAALMEL_DEMO_PASSWORD` was set before seeding. The fixture command can be rerun without resetting the event or updating existing demo passwords. For a deliberate practice reset, `python manage.py seed_demo --reset` deletes the two named fixture events and their related history, recreates them, and resets demo account passwords. Use it only with disposable demo data.

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

## Five-role walkthrough

Use separate browser profiles or devices to keep several roles signed in at once. With a fresh fixture, Mehta Sangeet has an event clock of **17:43 IST**, a **18:05** grand entrance baseline and a published **18:05** client update. Keep the demo clock at its starting value for the forecast sequence below.

| Sign-in | What to do | What to verify |
| --- | --- | --- |
| `worker` · Aman · Transport | Go to **My tasks**. Select Transport handover in the **Voice desk**, then record or type “Gaadi late hai. Couple shaam 6:10 tak lobby pahunch jayega.” Review the task and the 18:10 ETA, then confirm. | The transcript and proposal are reviewable before the write. The confirmed ETA becomes part of the worker’s task and Activity. The worker sees assigned tasks, with other teams’ dependencies shown as handoffs. |
| `lead` · Neha · Photography | Open **Team board**. Inspect Couple portraits and its Transport handoff. Acknowledge the assignment or review an assignment to `photo`, the other synthetic Photography crew member. | The team board updates after confirmation. Photography can coordinate the handoff and see its kit. Task controls apply to the lead’s own team. |
| `manager` · Riya · Production | Check **Overview** and **Schedule** after Aman's update. Use **What-if preview**, choose Couple portraits and set its duration to 5 minutes. Review and separately **Apply preview**. Then **Publish client update**, with an optional note and next check-in. | The live forecast goes from 18:05 to 18:25 after the ETA update. The proposal estimates 18:20 and leaves live at 18:25 until applied. The client view stays at the previous published time until the manager publishes 18:20. |
| `owner` · Arjun | Open **Event portfolio** and switch between Mehta Sangeet and Bharat Design Expo. Ask “Are we on schedule?” or “What is our budget?” under the selected event. | The portfolio shows both scoped events. Answers are assembled from the current forecast or recorded amounts. Owner views are read-only. |
| `client` · Anaya | Open **Event update** to check the last published milestone. Confirm a change request, for example “Please keep the entrance aisle clear for our grandparents.” Switch to `manager`, open **Requests**, write a reply and close the request. | The client can read the reply in **My requests**. Sending or closing the request is separate from changing the internal schedule. |

The manager can also use **Resources** to record a spend commitment and mark a recorded item paid. The lead or manager can record the camera tripod kit return. Under **Overview**, **Advance demo clock** lets a manager demonstrate an overdue acknowledgement or a stale ETA. The [architecture notes](docs/architecture.md) define the calculations and access boundaries.

## Microphone and playback

- Open the hosted HTTPS URL or a localhost URL on the same device. Check browser site permission and the operating system’s microphone permission. For a phone on a different device, use the hosted HTTPS URL. An ordinary HTTP LAN address generally cannot request microphone access.
- In the **Voice desk**, select the reply language, then press **Start recording** and speak a short update. Press **Stop and review** to send it. Capture stops after 20 seconds. If a correction is needed, edit the supported proposed fields or discard and retry; task ambiguity calls for choosing a task or speaking its name.
- For noisy spaces, bring the mic closer, keep the utterance short and say the task and time clearly. The recorder requests browser echo cancellation and noise suppression where supported. The language selector controls the reply; automatic speech recognition can handle mixed-language input, and reliability varies with speakers, site noise and audio format.
- Play a reply with its audio controls if the browser blocks autoplay. The draft review has its own player and reads the fields as edited. Local playback may use an installed device voice when the returned text matches that language. Typed text and action forms are available if permission is denied, the recording fails, or the provider is unavailable. Validate microphone permissions and playback on the actual device and browser used for the demo.

## Deploy the private repository on Render

1. Create a **Blueprint** in Render from the private repository and grant Render access to that repository if prompted. [`render.yaml`](render.yaml) defines a free web service and a free PostgreSQL database in Singapore, with the database connection supplied to the web service.
2. The build installs dependencies and collects static assets. [`start.sh`](start.sh) applies migrations, seeds the synthetic fixture when enabled, and starts Gunicorn. A restart preserves existing fixture state on the database. Render checks `/health/`, which tests whether the application can query the database.
3. Find `TAALMEL_DEMO_PASSWORD` in the Render service’s **Environment** settings. The Blueprint generates it for the private fixture accounts. Set `SARVAM_API_KEY` in the same settings to enable server speech, and redeploy following any environment change. Open the service’s HTTPS URL for the product site, `/demo/` for the public trial, or `/login/` for the private fixture accounts.

Treat this as a hosted synthetic demo. Check the free service and database terms in Render before relying on the link for a scheduled event. Allow time for the service to start before the demo.

### Environment and providers

The app reads the running process environment. [`.env.example`](.env.example) lists optional values as a reference. Export the variables before starting the app locally, or enter them in Render. Keep credentials out of Git.

| Variable | Behavior |
| --- | --- |
| `DATABASE_URL` | Connects Django to the configured database. The Render Blueprint supplies PostgreSQL. Local development can use SQLite without a URL, with `TAALMEL_SQLITE_PATH` to choose the file. |
| `SECRET_KEY`, `TAALMEL_HTTPS`, `TAALMEL_ALLOWED_HOSTS`, `TAALMEL_DEBUG` | Django signing and hosting settings. Render requires a signing secret, enables HTTPS and supplies its hostname. On another host, set a strong signing secret, disable debug, enable HTTPS behind a trusted proxy, and allow the appropriate comma-separated hostnames. |
| `TAALMEL_SEED_DEMO`, `TAALMEL_DEMO_PASSWORD` | `start.sh` seeds when `TAALMEL_SEED_DEMO=1`. The password is used when fixture accounts are created. Update existing passwords separately when rotating credentials. |
| `SARVAM_API_KEY`, `STT_PROVIDER`, `TTS_PROVIDER` | Sarvam is the implemented server audio provider. With the key alone the selectors default to auto and select Sarvam. The adapters use code-mixed Saaras recognition, Mayura translation where needed, and Bulbul speech synthesis. |
| `TEXT_PROVIDER` | Selects `sarvam`, `openai`, `gemini`, or `rules`. Unset or `auto` picks the first configured key in that order, then rules. Unsupported or unconfigured selections use rules, and an unavailable model can fall back to supported rule-based commands. |
| `SARVAM_TEXT_MODEL`, `OPENAI_TEXT_MODEL`, `GEMINI_TEXT_MODEL` | Override the respective adapter’s model default. `OPENAI_API_KEY` and `GEMINI_API_KEY` authenticate the respective text adapters. Use an available model that supports the adapter’s JSON response format. |

To switch from OpenAI to Gemini, set `TEXT_PROVIDER=gemini`, add `GEMINI_API_KEY`, set `GEMINI_TEXT_MODEL` if you need a different compatible model, and restart. Speech remains on Sarvam if configured. Use `TEXT_PROVIDER=rules` for a local, provider-free text and form walkthrough. For new demo data, create another fixture with Django’s models and migrations. The app reads task, membership and forecast inputs from its database, and has no live calendar or spreadsheet connector.
