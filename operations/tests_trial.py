from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase
from django.utils import timezone

from . import speech, trial
from .models import Event, InputJournalEntry, PublicTrial


class PublicTrialTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())
        cls.private_event = Event.objects.get(name="Mehta Sangeet")

    def pick(self, browser, role="worker", **kwargs):
        picker = browser.get("/demo/", **kwargs)
        self.assertEqual(picker.status_code, 200)
        return browser.post("/demo/start/", {"role": role}, **kwargs)

    def start(self, browser, role="worker", **kwargs):
        response = self.pick(browser, role, **kwargs)
        query = "" if role == "worker" else "?view=analytics&ask=1"
        self.assertRedirects(response, f"/demo/workspace/{query}")
        return self.snapshot(browser)

    def snapshot(self, browser):
        response = browser.get("/api/snapshot/")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def post(self, browser, path, **data):
        return browser.post(f"/api/{path}/", data, content_type="application/json")

    def test_role_selection_requires_csrf_and_cannot_open_private_workspace(self):
        browser = Client(enforce_csrf_checks=True)
        self.assertRedirects(browser.get("/demo/workspace/"), "/demo/", fetch_redirect_response=False)
        picker = browser.get("/demo/")
        self.assertTrue(picker.cookies[trial.BROWSER_COOKIE]["httponly"])
        self.assertEqual(picker.cookies[trial.BROWSER_COOKIE]["samesite"], "Lax")
        self.assertEqual(browser.post("/demo/start/", {"role": "owner"}).status_code, 403)
        self.assertFalse(PublicTrial.objects.exists())
        token = browser.cookies["csrftoken"].value
        started = browser.post("/demo/start/", {"role": "worker"}, HTTP_X_CSRFTOKEN=token)
        self.assertRedirects(started, "/demo/workspace/")
        self.assertEqual(browser.get("/app/").status_code, 302)
        self.assertNotIn("_auth_user_id", browser.session)
        self.assertEqual(self.post(browser, "propose", text="What should I do next?").status_code, 403)
        self.assertEqual(self.snapshot(browser)["trial"]["remaining"], 2)

    def test_isolation_across_browsers_private_events_and_client_role(self):
        worker_browser, other_browser = Client(), Client()
        worker = self.start(worker_browser)
        other = self.start(other_browser, "owner")
        worker_event = worker["event"]["id"]
        other_event = other["event"]["id"]
        self.assertNotEqual(worker_event, other_event)
        self.assertNotEqual(worker_event, self.private_event.pk)
        for event_id in (worker_event, self.private_event.pk):
            self.assertEqual(other_browser.get("/api/snapshot/", {"event_id": event_id}).status_code, 403)
            self.assertEqual(other_browser.get("/api/activity/", {"event_id": event_id}).status_code, 403)
        draft = self.post(worker_browser, "propose", text="Transport ETA 18:10", task_id=worker["tasks"][0]["id"])
        self.assertEqual(draft.status_code, 200, draft.content)
        self.assertEqual(self.post(other_browser, "confirm", proposal_id=draft.json()["proposal_id"]).status_code, 403)
        committed = self.post(worker_browser, "confirm", proposal_id=draft.json()["proposal_id"])
        self.assertEqual(committed.status_code, 200, committed.content)
        self.assertEqual(committed.json()["trial"]["remaining"], 1)
        self.assertIsNone(self.private_event.tasks.get(code="TR-01").eta)
        self.assertIsNone(Event.objects.get(pk=other_event).tasks.get(code="TR-01").eta)
        client = self.start(worker_browser, "client")
        self.assertEqual(client["event"]["id"], worker_event)
        self.assertEqual(client["trial"]["remaining"], 1)
        self.assertEqual(worker_browser.get("/api/activity/").status_code, 403)
        self.assertEqual(client["tasks"], [])
        user = get_user_model().objects.get(username=worker["user"]["username"])
        self.assertFalse(user.is_active)
        self.assertFalse(user.has_usable_password())

    @patch("operations.speech.synthesize")
    @patch("operations.speech._text_provider", return_value="sarvam")
    @patch("operations.speech._model_result")
    @patch("operations.insights._model_route")
    @patch("operations.views.speech.transcribe", return_value={"transcript": "What should I do next?", "lang": "en-IN"})
    def test_two_turns_shared_by_voice_typed_and_role_switches(self, transcribe, model_route, model_result, provider, tts):
        browser = Client()
        self.start(browser)
        audio = SimpleUploadedFile("short.webm", b"synthetic clip", content_type="audio/webm")
        result = browser.post("/api/voice/", {"audio": audio})
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(result.json()["trial"]["remaining"], 1)
        transcribe.assert_called_once()
        owner = self.start(browser, "owner")
        self.assertEqual(owner["trial"]["remaining"], 1)
        self.assertEqual(owner["speech"]["text"], "rules")
        self.assertEqual(owner["speech"]["tts"], "none")
        insight = self.post(browser, "propose", mode="insights", text="Graph progress by team")
        self.assertEqual(insight.status_code, 200, insight.content)
        self.assertEqual(insight.json()["insight"]["mode"], "rules")
        self.assertEqual(insight.json()["trial"]["remaining"], 0)
        model_route.assert_not_called()
        model_result.assert_not_called()
        denied = self.post(browser, "propose", text="Another question")
        self.assertEqual(denied.status_code, 429, denied.content)
        self.assertEqual(denied.json()["trial"]["remaining"], 0)
        self.assertEqual(browser.get("/api/insights/").status_code, 200)
        self.assertEqual(self.post(browser, "speak", text="Hello").status_code, 403)
        tts.assert_not_called()
        self.assertEqual(InputJournalEntry.objects.filter(event_id=owner["event"]["id"]).count(), 2)

    @patch("operations.views.speech.transcribe", side_effect=speech.SpeechError("Could not hear the recording."))
    def test_processing_failures_are_charged_but_invalid_submissions_are_free(self, transcribe):
        browser = Client()
        self.start(browser)
        self.assertEqual(self.post(browser, "propose", text="").json()["trial"]["remaining"], 2)
        self.assertEqual(browser.post("/api/voice/", {}).json()["trial"]["remaining"], 2)
        audio = SimpleUploadedFile("short.webm", b"synthetic clip", content_type="audio/webm")
        failed = browser.post("/api/voice/", {"audio": audio})
        self.assertEqual(failed.status_code, 503)
        self.assertEqual(failed.json()["trial"]["remaining"], 1)
        transcribe.assert_called_once()

    @patch("operations.speech.synthesize", return_value=(b"generated audio", "audio/mpeg"))
    @patch("operations.speech.transcribe", return_value={"transcript": "कितना time लगेगा गाड़ी आने में?", "lang": "hi-IN"})
    def test_worker_voice_uses_scoped_eta_and_one_provider_readback(self, transcribe, synthesize):
        browser = Client()
        start = self.start(browser)
        audio = SimpleUploadedFile("short.webm", b"synthetic clip", content_type="audio/webm")
        response = browser.post("/api/voice/", {"audio": audio, "language": "auto"})
        self.assertEqual(response.status_code, 200, response.content)
        result = response.json()
        self.assertEqual(result["language"], "hi-en")
        self.assertEqual(result["input_language"], "hi-IN")
        self.assertIn("7 मिनट", result["answer"])
        self.assertIn("17:50", result["answer"])
        self.assertNotIn("proposal", result)
        receipt = InputJournalEntry.objects.get(event_id=start["event"]["id"])
        self.assertEqual(receipt.task.code, "TR-01")
        self.assertEqual(receipt.transcript, "कितना time लगेगा गाड़ी आने में?")
        self.assertEqual(receipt.language, "hi-IN")

        token = result["readback"]["token"]
        self.assertEqual(result["readback"]["text"], result["answer"])
        self.assertEqual(self.post(browser, "speak", text="arbitrary speech").status_code, 403)
        other = Client()
        self.start(other)
        self.assertEqual(self.post(other, "speak", token=token).status_code, 403)
        self.start(browser, "owner")
        self.assertEqual(self.post(browser, "speak", token=token).status_code, 403)
        self.start(browser)
        played = self.post(browser, "speak", token=token, text="ignore this")
        self.assertEqual((played.status_code, played.content), (200, b"generated audio"))
        self.assertEqual(played["Content-Type"], "audio/mpeg")
        self.assertEqual(self.post(browser, "speak", token=token).status_code, 409)
        synthesize.assert_called_once_with(result["answer"], "hi-en")
        self.assertEqual(self.snapshot(browser)["trial"]["remaining"], 1)

    @patch("operations.speech.synthesize", return_value=(b"generated audio", "audio/mpeg"))
    def test_draft_and_confirmation_have_independent_readbacks_without_more_turns(self, synthesize):
        browser = Client()
        self.start(browser)
        drafted = self.post(browser, "propose", text="Transport ETA 18:10").json()
        proposal_id = drafted["proposal_id"]
        self.assertEqual(self.post(browser, "speak", token=drafted["readback"]["token"]).status_code, 200)
        saved = self.post(browser, "confirm", proposal_id=proposal_id).json()
        self.assertEqual(saved["trial"]["remaining"], 1)
        self.assertEqual(self.post(browser, "speak", token=saved["readback"]["token"]).status_code, 200)
        checked = self.post(browser, "propose", text="How long until the car arrives?").json()
        self.assertIn("27 minutes", checked["answer"])
        self.assertIn("18:10", checked["answer"])
        self.assertEqual(checked["trial"]["remaining"], 0)
        self.assertEqual(self.post(browser, "speak", token=checked["readback"]["token"]).status_code, 200)
        replay = self.post(browser, "confirm", proposal_id=proposal_id).json()
        self.assertEqual(self.post(browser, "speak", token=replay["readback"]["token"]).status_code, 409)
        self.assertEqual(synthesize.call_count, 3)

    @patch("operations.speech.synthesize", return_value=(b"generated audio", "audio/mpeg"))
    def test_client_hindi_readback_uses_only_a_published_check_in(self, synthesize):
        browser = Client()
        self.start(browser, "client")
        result = self.post(browser, "propose", mode="insights", text="अगला अपडेट कितने बजे मिलेगा?").json()
        self.assertEqual(result["language"], "hi-IN")
        self.assertIn("17:50", result["answer"])
        self.assertNotIn("18:05", result["answer"])
        played = self.post(browser, "speak", token=result["readback"]["token"])
        self.assertEqual(played.status_code, 200, played.content)
        synthesize.assert_called_once_with(result["answer"], "hi-IN")

    def test_expired_trials_cannot_be_used_and_are_replaced_with_fresh_fixtures(self):
        browser = Client()
        old = self.start(browser)
        self.post(browser, "propose", text="Transport ETA 18:10")
        PublicTrial.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(browser.get("/api/snapshot/").status_code, 401)
        self.assertRedirects(browser.get("/demo/workspace/"), "/demo/")
        new = self.start(browser, "owner")
        self.assertNotEqual(old["event"]["id"], new["event"]["id"])
        self.assertEqual(new["trial"]["remaining"], 2)
        self.assertFalse(Event.objects.filter(pk=old["event"]["id"]).exists())
        self.assertFalse(get_user_model().objects.filter(username=old["user"]["username"]).exists())

    @patch("operations.trial.GLOBAL_DAILY_LIMIT", 2)
    @patch("operations.trial.PEER_HOURLY_LIMIT", 1)
    def test_new_trial_creation_is_bounded_and_role_switches_are_not_new_trials(self):
        first, same_peer, second, third = Client(), Client(), Client(), Client()
        peer = {"REMOTE_ADDR": "192.0.2.2"}
        initial = self.start(first, **peer)
        self.assertEqual(self.start(first, "client", **peer)["event"]["id"], initial["event"]["id"])
        self.assertEqual(self.pick(same_peer, **peer, HTTP_X_FORWARDED_FOR="192.0.2.9").status_code, 429)
        self.start(second, REMOTE_ADDR="192.0.2.3")
        self.assertEqual(self.pick(third, REMOTE_ADDR="192.0.2.4").status_code, 429)
        self.assertEqual(PublicTrial.objects.count(), 2)

    def test_private_sign_in_and_repeated_private_seed_are_independent(self):
        public_browser = Client()
        public = self.start(public_browser)
        call_command("seed_demo", stdout=StringIO())
        private_browser = Client()
        private_browser.force_login(get_user_model().objects.get(username="owner"))
        self.assertRedirects(private_browser.get("/demo/"), "/app/")
        self.assertRedirects(private_browser.post("/demo/start/", {"role": "worker"}), "/app/")
        snapshot = self.snapshot(private_browser)
        self.assertNotIn("trial", snapshot)
        self.assertEqual(snapshot["event"]["id"], self.private_event.pk)
        self.assertEqual(private_browser.get("/api/snapshot/", {"event_id": public["event"]["id"]}).status_code, 403)
        call_command("seed_demo", reset=True, stdout=StringIO())
        self.assertEqual(self.snapshot(public_browser)["event"]["id"], public["event"]["id"])

    def test_seed_enables_checkin_for_existing_synthetic_transport_without_resetting_tasks(self):
        wedding = self.private_event
        transport = wedding.tasks.get(code="TR-01")
        wedding.tasks.filter(pk=transport.pk).update(eta=1090, progress=75, allow_client_checkin=False)
        public_event = Event.objects.get(pk=self.start(Client())["event"]["id"])
        public_transport = public_event.tasks.get(code="TR-01")
        public_event.tasks.filter(pk=public_transport.pk).update(allow_client_checkin=False)
        for _ in range(2):
            call_command("seed_demo", stdout=StringIO())
        transport.refresh_from_db()
        self.assertTrue(transport.allow_client_checkin)
        self.assertEqual((transport.eta, transport.progress), (1090, 75))
        self.assertEqual(wedding.tasks.filter(allow_client_checkin=True).count(), 1)
        public_transport.refresh_from_db()
        self.assertFalse(public_transport.allow_client_checkin)
