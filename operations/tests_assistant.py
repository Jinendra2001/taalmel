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

    def test_worker_progress_is_localized_and_scoped_to_assignments(self):
        browser = Client()
        self.sign_in(browser, "worker")
        for question, language, sentence in (
            ("What work do I have left?", "en-IN", "1 task left. You've completed 0 out of 1."),
            ("मेरे कितने काम बाकी हैं?", "hi-IN", "1 काम बाकी है। कुल 1 में से 0 पूरे हैं।"),
            ("Kitna kaam baaki hai?", "hi-en", "1 task बाकी है। कुल 1 में से 0 पूरे हैं।"),
        ):
            with self.subTest(question=question):
                result = self.ask(browser, question, "worker")
                self.assertEqual(result["assistant"], {"topic": "progress"})
                self.assertEqual(result["readback"], {"text": sentence, "language": language})
                self.assertNotIn("proposal", result)
        self.sign_in(browser, "photo")
        unassigned = self.ask(browser, "How many tasks are left?", "worker")
        self.assertEqual(unassigned["answer"], "There are no unfinished tasks in your current assignments.")

    def test_worker_next_action_then_completion_uses_review_and_localized_readback(self):
        browser = Client()
        self.sign_in(browser, "worker")
        next_action = self.ask(browser, "अब क्या करूँ?", "worker")
        self.assertEqual(next_action["assistant"], {"topic": "next_task"})
        self.assertIn("इसे जारी रखें", next_action["readback"]["text"])
        self.assertEqual(next_action["readback"]["language"], "hi-IN")

        transport = self.wedding.tasks.get(code="TR-01")
        progress = self.ask(browser, "My progress is 75%", "worker", task_id=transport.pk)
        self.assertEqual(progress["proposal"]["progress"], 75)
        draft = self.ask(browser, "Transport handover हो गया, अब क्या करूँ?", "worker")
        self.assertEqual(draft["proposal"]["action"], "done")
        self.assertEqual(self.wedding.tasks.get(pk=transport.pk).state, transport.State.IN_PROGRESS)
        result = browser.post("/api/confirm/", {"proposal_id": draft["proposal_id"]}, content_type="application/json")
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(result.json()["readback"], {
            "text": "आपके assigned tasks में कोई काम बाकी नहीं है।", "language": "hi-en",
        })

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

    def test_client_distinguishes_health_meaning_and_published_timing(self):
        browser = Client()
        self.sign_in(browser, "client")

        english = self.ask(browser, "Is everything going all right?", "client")
        self.assertEqual(english["assistant"]["topic"], "health")
        self.assertIn("hasn’t published an overall event status", english["answer"])
        self.assertIn("18:05", english["answer"])
        self.assertNotIn("insight", english)

        hinglish = self.ask(browser, "Sab theek hai?", "client")
        self.assertEqual(hinglish["language"], "hi-en")
        self.assertEqual(hinglish["assistant"]["topic"], "health")
        self.assertIn("status अभी share नहीं", hinglish["answer"])

        meaning = self.ask(browser, "What does that mean?", "client", assistant_context="check_in")
        self.assertIn("expects to share the next update", meaning["answer"])

        timetable = self.ask(browser, "Show my published timetable", "client")
        self.assertEqual(timetable["assistant"]["display"], "report")
        self.assertEqual([row["task"] for row in timetable["insight"]["rows"]], ["Grand entrance", "Next check-in"])

        budget = self.ask(browser, "How much did the staff spend?", "client")
        self.assertIn("don’t have an approved answer", budget["answer"])
        self.assertNotIn("insight", budget)
        location = self.ask(browser, "Where will guests wait?", "client")
        self.assertIn("don’t have an approved answer", location["answer"])
        self.assertNotEqual(location["answer"], english["answer"])

    def test_manager_read_tools_choose_a_scope_specific_timetable_and_budget(self):
        browser = Client()
        self.sign_in(browser, "manager")
        transport = self.wedding.tasks.get(code="TR-01")
        response = browser.post("/api/action/", {"action": "update", "task_id": transport.pk, "eta": "18:10"},
                                content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)

        delay = self.ask(browser, "Where are we losing time?", "manager")
        self.assertIn("18:25", delay["answer"])
        self.assertEqual(delay["assistant"]["display"], "report")
        self.assertEqual(delay["insight"]["view"], "timetable")
        self.assertEqual([row["task"] for row in delay["insight"]["rows"]], [
            "Transport handover", "Couple portraits", "Stage cue", "Grand entrance",
        ])

        start = self.ask(browser, "When does stage cue start?", "manager")
        self.assertIn("start at 18:20", start["answer"])
        self.assertEqual([row["task"] for row in start["insight"]["rows"]], ["Stage cue"])
        self.assertEqual(start["insight"]["rows"][0]["forecast_start"], "18:20")

        budget = self.ask(browser, "How much money is left in the budget?", "manager")
        self.assertEqual(budget["assistant"], {"topic": "budget", "display": "report"})
        self.assertEqual(budget["insight"]["facts"][-1], {"label": "Remaining", "value": "₹34,000"})
        self.assertEqual(budget["insight"]["budget_split"], {
            "approved": 120000, "committed": 86000, "paid": 62000, "committed_unpaid": 24000, "uncommitted": 34000,
        })

        scenario = self.ask(browser, "What if portraits take 5 minutes?", "manager")
        self.assertEqual(scenario["insight"]["scenario"]["forecast"], "18:20")
        follow_up = self.ask(browser, "How could we finish faster?", "manager")
        self.assertEqual(follow_up["insight"]["scenario"]["recovery_minutes"], 5)
        self.assertEqual(follow_up["insight"]["scenario"]["forecast"], "18:20")
        self.assertEqual(self.wedding.tasks.get(code="PH-01").duration, 10)

        transport.blocker = "Road closed"
        transport.save(update_fields=["blocker"])
        unresolved = self.ask(browser, "What if portraits take 5 minutes?", "manager")
        self.assertEqual(unresolved["assistant"]["display"], "speech")
        self.assertNotIn("scenario", unresolved["insight"])

    def test_over_budget_report_keeps_totals_and_leaves_out_composition_bar(self):
        browser = Client()
        self.sign_in(browser, "manager")
        Event.objects.filter(pk=self.wedding.pk).update(budget_total=80000)

        budget = self.ask(browser, "How much is committed in the budget?", "manager")
        self.assertIn("₹6,000 over", budget["answer"])
        self.assertNotIn("budget_split", budget["insight"])

    @patch("operations.insights._model_route", return_value="progress")
    @patch("operations.speech.provider_status", return_value={"text": "sarvam"})
    def test_optional_text_router_selects_scoped_operations_without_supplying_chart_data(self, provider, route):
        browser = Client()
        self.sign_in(browser, "manager")
        question = "Could you visualize the field execution?"
        report = self.ask(browser, question, "manager")
        self.assertEqual(report["insight"]["mode"], "ai")
        self.assertEqual(report["insight"]["view"], "bar")
        self.assertEqual(sum(row["completed"] for row in report["insight"]["series"]), 1)
        self.assertEqual(sum(row["remaining"] for row in report["insight"]["series"]), 3)

        self.sign_in(browser, "client")
        report = self.ask(browser, question, "client")
        self.assertIn("don’t have an approved answer", report["answer"])
        self.assertNotIn("insight", report)
        route.assert_called_once()
