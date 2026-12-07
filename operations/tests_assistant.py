from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase

from .models import Event, InputJournalEntry, PublicTrial


class AssistantTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())
        cls.wedding = Event.objects.get(name="Mehta Sangeet")

    def start(self, browser, role):
        self.assertEqual(browser.get("/demo/").status_code, 200)
        self.assertEqual(browser.post("/demo/start/", {"role": role}).status_code, 302)

    def sign_in(self, browser, role):
        browser.force_login(get_user_model().objects.get(username=role))

    def ask(self, browser, text, role, **extra):
        response = browser.post("/api/propose/", {
            "assistant": "1", "assistant_role": role, "text": text, "language": "auto", **extra,
        }, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def test_client_conversation_uses_published_scope_and_opens_details(self):
        staff = Client()
        self.sign_in(staff, "manager")
        transport = self.wedding.tasks.get(code="TR-01")
        response = staff.post("/api/action/", {"action": "update", "task_id": transport.pk, "eta": "18:10"},
                              content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        browser = Client()
        self.sign_in(browser, "client")
        first = self.ask(browser, "Tell me what's going on", "client")
        self.assertIn("18:05", first["answer"])
        self.assertNotIn("18:25", first["answer"])
        self.assertEqual(first["assistant"], {"topic": "overview"})
        details = self.ask(browser, "Show me the details", "client", assistant_context="overview")
        self.assertEqual(details["assistant"], {"topic": "overview", "view": "analytics", "ask": False})
        self.assertIn("planner", details["readback"]["text"])
        later = self.ask(browser, "And when?", "client", assistant_context=details["assistant"]["topic"])
        self.assertEqual(later["assistant"]["topic"], "check_in")
        self.assertIn("17:50", later["answer"])
        self.assertNotIn("18:25", later["answer"])

    @patch("operations.speech.transcribe", return_value={"transcript": "बताओ अभी क्या चल रहा है", "lang": "hi-IN"})
    def test_public_voice_hindi_client_has_two_shared_turns_and_readback(self, transcribe):
        browser = Client()
        self.start(browser, "client")
        audio = SimpleUploadedFile("sample.webm", b"fake audio", content_type="audio/webm")
        response = browser.post("/api/voice/", {
            "audio": audio, "assistant": "1", "assistant_role": "client", "language": "auto",
        })
        self.assertEqual(response.status_code, 200, response.content)
        first = response.json()
        self.assertEqual(first["language"], "hi-IN")
        self.assertEqual(first["input_language"], "hi-IN")
        self.assertEqual(first["trial"]["remaining"], 1)
        self.assertIn("18:05", first["answer"])
        self.assertTrue(first["readback"]["token"])
        recorded = InputJournalEntry.objects.get(event_id=PublicTrial.objects.get().event_id)
        self.assertEqual(recorded.transcript, "बताओ अभी क्या चल रहा है")
        details = self.ask(browser, "details dikha do", "client", assistant_context=first["assistant"]["topic"])
        self.assertEqual(details["assistant"], {"topic": "overview", "view": "analytics", "ask": False})
        self.assertEqual(details["language"], "hi-en")
        self.assertEqual(details["trial"]["remaining"], 0)
        too_many = browser.post("/api/propose/", {"assistant": "1", "text": "Another question"},
                                content_type="application/json")
        self.assertEqual(too_many.status_code, 429)

    def test_worker_arrival_follow_up_and_mutation_keep_same_scope(self):
        browser = Client()
        self.sign_in(browser, "worker")
        first = self.ask(browser, "कितना time लगेगा गाड़ी आने में?", "worker")
        self.assertEqual(first["assistant"]["topic"], "arrival")
        self.assertIn("7 मिनट", first["answer"])
        details = self.ask(browser, "show me the details", "worker", assistant_context="arrival")
        self.assertEqual(details["assistant"], {"topic": "arrival", "view": "overview", "ask": False})
        again = self.ask(browser, "और कितना time?", "worker", assistant_context=details["assistant"]["topic"])
        self.assertIn("17:50", again["answer"])
        draft = self.ask(browser, "The car will arrive at 18:10", "worker", assistant_context="arrival")
        self.assertEqual(draft["proposal"]["eta"], "18:10")
        self.assertIsNone(self.wedding.tasks.get(code="TR-01").eta)

    def test_owner_analysis_reports_supported_values_without_a_write(self):
        browser = Client()
        self.sign_in(browser, "owner")
        overview = self.ask(browser, "Can you tell me what's happening?", "owner")
        self.assertIn("1 of 4", overview["answer"])
        bottleneck = self.ask(browser, "What is holding up the entrance?", "owner", assistant_context="overview")
        self.assertEqual(bottleneck["assistant"]["topic"], "bottleneck")
        self.assertIn("Transport handover", bottleneck["answer"])
        details = self.ask(browser, "Open the details", "owner", assistant_context="bottleneck")
        self.assertEqual(details["assistant"], {"topic": "bottleneck", "view": "analytics", "ask": False})

    def test_stale_public_role_never_charges_or_reads_in_another_role(self):
        browser = Client()
        self.start(browser, "worker")
        self.start(browser, "client")
        response = browser.post("/api/propose/", {
            "assistant": "1", "assistant_role": "worker", "text": "How long until the car arrives?",
        }, content_type="application/json")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["trial"]["remaining"], 2)
        self.assertFalse(InputJournalEntry.objects.filter(event_id=PublicTrial.objects.get().event_id).exists())
