from datetime import datetime, timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from . import services, speech
from .models import AuditEntry, Event, InputJournalEntry


class InputJournalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())
        cls.wedding = Event.objects.get(name="Mehta Sangeet")
        cls.expo = Event.objects.get(name="Bharat Design Expo")
        cls.transport = cls.wedding.tasks.get(code="TR-01")

    def setUp(self):
        cache.clear()

    def sign_in(self, username):
        user = get_user_model().objects.get(username=username)
        self.client.force_login(user)
        return user

    def activity(self, **query):
        response = self.client.get("/api/activity/", query)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response["Cache-Control"], "no-store")
        return response.json()

    def submit_voice(self, **data):
        upload = SimpleUploadedFile("short.webm", b"synthetic audio", content_type="audio/webm")
        return self.client.post("/api/voice/", {"audio": upload, **data})

    def submit_text(self, text, **data):
        return self.client.post("/api/propose/", {"text": text, **data}, content_type="application/json")

    @patch("operations.views.speech.transcribe")
    def test_input_exists_during_transcription_and_confirms_idempotently(self, transcribe):
        self.sign_in("worker")
        utterance = "Gaadi late hai. Couple shaam 6:10 tak lobby pahunch jayega."

        def recognize(*args):
            receipt = InputJournalEntry.objects.get()
            self.assertEqual(receipt.status, "received")
            self.assertEqual(receipt.transcript, "")
            self.assertLessEqual(receipt.received_at, timezone.now())
            Event.objects.filter(pk=self.wedding.pk).update(clock=1065)
            return {"transcript": utterance, "lang": "hi-IN"}

        transcribe.side_effect = recognize
        draft = self.submit_voice(task_id=self.transport.pk)
        self.assertEqual(draft.status_code, 200, draft.content)
        proposal_id = draft.json()["proposal_id"]
        self.sign_in("owner")
        row = self.activity(event_id=self.wedding.pk)["entries"][0]
        self.assertEqual(row["actor"], "Aman Shah")
        self.assertEqual(row["role"], "worker")
        self.assertEqual(row["source"], "voice")
        self.assertEqual(row["status"], "draft")
        self.assertEqual(row["transcript"], utterance)
        self.assertEqual(row["language"], "hi-IN")
        self.assertEqual(row["task"], "Transport handover")
        self.assertEqual(row["event_time"], "17:43")
        self.assertEqual(row["proposal_id"], proposal_id)
        self.assertIsNone(row["confirmed_at"])
        self.assertEqual(datetime.fromisoformat(row["received_at"]).utcoffset(), timedelta())

        self.sign_in("worker")
        audit_count = AuditEntry.objects.count()
        for _ in range(2):
            result = self.client.post("/api/confirm/", {"proposal_id": proposal_id}, content_type="application/json")
            self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(AuditEntry.objects.count(), audit_count + 1)
        self.sign_in("manager")
        confirmed = self.activity(event_id=self.wedding.pk)["entries"][0]
        self.assertEqual(confirmed["id"], row["id"])
        self.assertEqual(confirmed["event_time"], "17:43")
        self.assertEqual(confirmed["received_at"], row["received_at"])
        self.assertGreater(datetime.fromisoformat(confirmed["confirmed_at"]), datetime.fromisoformat(row["received_at"]))
        self.assertEqual(confirmed["status"], "confirmed")

    @patch("operations.views.speech._text_provider", return_value="rules")
    def test_questions_and_clarification_keep_raw_typed_inputs(self, provider):
        self.sign_in("worker")
        ask = self.submit_text("  What should I do next?  ")
        self.assertEqual(ask.status_code, 200, ask.content)
        self.assertIn("answer", ask.json())
        clarify = self.submit_text("Transport ETA 6:10", task_id=self.transport.pk)
        self.assertEqual(clarify.status_code, 200, clarify.content)
        self.assertIn("clarification", clarify.json())

        self.sign_in("owner")
        clarification, answer = self.activity()["entries"]
        self.assertEqual(clarification["status"], "clarification")
        self.assertEqual(clarification["task"], "Transport handover")
        self.assertEqual(answer["status"], "answered")
        self.assertEqual(answer["source"], "typed")
        self.assertEqual(answer["transcript"], "  What should I do next?  ")
        self.assertIsNone(answer["confirmed_at"])

    @patch("operations.views.speech.transcribe", side_effect=speech.SpeechError("Could not hear the clip."))
    def test_provider_failure_is_logged_without_converting_audio_into_a_transcript(self, transcribe):
        self.sign_in("worker")
        response = self.submit_voice()
        self.assertEqual(response.status_code, 503, response.content)
        self.assertEqual(response.json()["fallback"], "typed")

        self.sign_in("owner")
        entry = self.activity()["entries"][0]
        self.assertEqual(entry["source"], "voice")
        self.assertEqual(entry["status"], "failed")
        self.assertEqual(entry["transcript"], "")
        self.assertEqual(entry["summary"], "Could not hear the clip.")

    @patch("operations.views.speech.interpret", side_effect=services.DomainError("Could not prepare this update."))
    @patch("operations.views.speech.transcribe", return_value={"transcript": "No transport available.", "lang": "en-IN"})
    def test_processing_failure_preserves_available_transcript(self, transcribe, interpret):
        self.sign_in("worker")
        response = self.submit_voice()
        self.assertEqual(response.status_code, 400, response.content)
        self.sign_in("owner")
        entry = self.activity()["entries"][0]
        self.assertEqual(entry["status"], "failed")
        self.assertEqual(entry["transcript"], "No transport available.")
        self.assertEqual(entry["summary"], "Could not prepare this update.")

    @patch("operations.views.speech.transcribe", return_value={"transcript": "Graph progress by team", "lang": "en-IN"})
    @patch("operations.insights.answer_insights", return_value={"answer": "Team progress", "insight": {"view": "chart"}})
    def test_typed_and_voice_analytics_share_the_logged_envelope(self, answer_insights, transcribe):
        owner = self.sign_in("owner")
        typed = self.submit_text("Graph progress by team", mode="insights", event_id=self.expo.pk)
        voice = self.submit_voice(mode="insights", event_id=self.expo.pk)
        for response in (typed, voice):
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json()["insight"]["view"], "chart")
            self.assertEqual(response.json()["answer"], "Team progress")
        self.assertEqual(answer_insights.call_count, 2)
        answer_insights.assert_called_with(owner, self.expo.pk, "Graph progress by team")
        rows = self.activity(event_id=self.expo.pk)["entries"]
        self.assertEqual([row["source"] for row in rows], ["voice", "typed"])
        self.assertTrue(all(row["mode"] == "insights" and row["status"] == "answered" for row in rows))
        self.assertEqual(self.activity(event_id=self.wedding.pk)["entries"], [])

    @patch("operations.views.speech.transcribe")
    def test_unavailable_voice_insights_do_not_reach_the_speech_provider(self, transcribe):
        self.sign_in("worker")
        self.assertEqual(self.submit_voice(mode="insights").status_code, 403)
        transcribe.assert_not_called()
        self.assertFalse(InputJournalEntry.objects.exists())

    def test_activity_uses_event_scope_and_stable_receipt_order(self):
        owner = self.sign_in("owner")
        now = timezone.now()
        for index in range(31):
            InputJournalEntry.objects.create(
                event=self.wedding, actor=owner, actor_role="owner", source="typed", mode="operations",
                received_at=now, event_time=self.wedding.clock, transcript=f"Update {index}",
            )
        oldest = InputJournalEntry.objects.create(
            event=self.wedding, actor=owner, actor_role="owner", source="typed", mode="operations",
            received_at=now - timedelta(seconds=1), event_time=self.wedding.clock, transcript="Earlier receipt",
        )
        other = InputJournalEntry.objects.create(
            event=self.expo, actor=owner, actor_role="owner", source="typed", mode="operations",
            received_at=now, event_time=self.expo.clock, transcript="Other event update",
        )
        voice = InputJournalEntry.objects.create(
            event=self.wedding, actor=owner, actor_role="owner", source="voice", mode="operations",
            received_at=now, event_time=self.wedding.clock, transcript="Voice update",
        )
        first = self.activity(event_id=self.wedding.pk)
        second = self.activity(event_id=self.wedding.pk, before=first["next_before"])
        self.assertEqual(len(first["entries"]), 30)
        self.assertEqual(first["entries"][0]["id"], voice.pk)
        self.assertEqual(second["entries"][-1]["id"], oldest.pk)
        self.assertEqual(len(second["entries"]), 3)
        self.assertIsNone(second["next_before"])
        typed = self.activity(event_id=self.wedding.pk, source="typed")
        self.assertEqual(len(typed["entries"]), 30)
        self.assertEqual(typed["entries"][0]["transcript"], "Update 30")
        self.assertEqual(self.activity(event_id=self.wedding.pk, source="voice")["entries"][0]["id"], voice.pk)
        mismatched = self.client.get("/api/activity/", {"event_id": self.wedding.pk, "before": voice.pk, "source": "typed"})
        self.assertEqual(mismatched.status_code, 400)
        response = self.client.get("/api/activity/", {"event_id": self.wedding.pk, "before": other.pk})
        self.assertEqual(response.status_code, 400)
        for username in ("worker", "lead", "client"):
            self.sign_in(username)
            self.assertEqual(self.client.get("/api/activity/", {"event_id": self.wedding.pk}).status_code, 403)
        self.sign_in("manager")
        outsider_event = Event.objects.create(name="Another wedding", event_date=timezone.localdate())
        self.assertEqual(self.client.get("/api/activity/", {"event_id": outsider_event.pk}).status_code, 403)
