import json
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from . import insights, services, speech
from .models import AuditEntry, ClientRequest, Event, Membership, Task


class InsightsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())
        cls.wedding = Event.objects.get(name="Mehta Sangeet")
        cls.expo = Event.objects.get(name="Bharat Design Expo")
        cls.owner = get_user_model().objects.get(username="owner")
        cls.manager = get_user_model().objects.get(username="manager")
        cls.client_user = get_user_model().objects.get(username="client")
        cls.transport = cls.wedding.tasks.get(code="TR-01")

    def setUp(self):
        provider_status = patch("operations.insights.speech.provider_status", return_value={"text": "rules"})
        self.provider = provider_status.start()
        self.addCleanup(provider_status.stop)

    def answer(self, text, actor=None):
        return insights.answer_insights(actor or self.owner, self.wedding.pk, text)

    def delay_transport(self):
        self.transport.eta = 1090
        self.transport.eta_at = self.wedding.clock
        self.transport.save(update_fields=["eta", "eta_at"])

    def test_live_dashboard_uses_confirmed_counts_and_separate_milestone(self):
        data = insights.dashboard(self.owner, self.wedding.pk)

        self.assertEqual(data["scope"], "operations")
        self.assertEqual(data["metrics"]["total"], 4)
        self.assertEqual(data["metrics"]["completed"], 1)
        self.assertEqual(data["metrics"]["remaining"], 3)
        self.assertEqual(data["metrics"]["completion_percent"], 25)
        self.assertEqual(len(data["timetable"]), 5)
        self.assertEqual(data["milestone"]["forecast"], "18:05")
        self.assertEqual(data["milestone"]["status"], "ON_TRACK")
        self.assertEqual(sum(row["total"] for row in data["teams"]), 4)
        self.assertEqual(insights.dashboard(self.manager, self.wedding.pk), data)
        self.assertEqual(insights.dashboard(self.owner, self.expo.pk)["metrics"]["completion_percent"], 100)

    def test_current_bottleneck_tracks_confirmed_eta_and_dependency_chain(self):
        worker = get_user_model().objects.get(username="worker")
        services.perform_action(worker, {
            "event_id": self.wedding.pk, "task_id": self.transport.pk, "action": "update",
            "eta": "18:10", "note": "Traffic at the venue gate",
        })
        data = insights.dashboard(self.owner, self.wedding.pk)

        self.assertEqual(data["milestone"]["forecast"], "18:25")
        self.assertEqual(data["milestone"]["delay_minutes"], 20)
        self.assertEqual(data["bottleneck"]["reason"], "Confirmed ETA")
        self.assertEqual(data["bottleneck"]["forecast_finish"], "18:10")
        self.assertEqual(data["bottleneck"]["source"]["note"], "Traffic at the venue gate")
        self.assertEqual(data["bottleneck"]["source"]["actor"], "Aman Shah")
        self.assertEqual(data["bottleneck"]["immediate_dependents"], ["Couple portraits"])
        self.assertEqual(data["bottleneck"]["chain"], ["Transport handover", "Couple portraits", "Stage cue", "Grand entrance"])
        self.assertIn("18:25", self.answer("What is the bottleneck?")["answer"])

    def test_binding_dependency_uses_finish_times_with_duplicate_task_titles(self):
        early = self.expo.tasks.get(code="EX-01")
        delayed = self.expo.tasks.create(
            code="EX-03", title=early.title, team="Logistics",
            release=1085, planned_finish=1090, duration=5, state=Task.State.ASSIGNED,
        )
        opening = self.expo.tasks.get(code="EX-02")
        opening.predecessors.add(delayed)
        data = insights.dashboard(self.owner, self.expo.pk)
        self.assertEqual(data["milestone"]["forecast"], "18:10")
        self.assertEqual(data["bottleneck"]["task_id"], delayed.pk)

        opening.release = 1095
        opening.save(update_fields=["release"])
        data = insights.dashboard(self.owner, self.expo.pk)
        self.assertEqual(data["milestone"]["forecast"], "18:15")
        self.assertIsNone(data["bottleneck"])

    def test_reports_cover_charts_timetable_and_unsupported_questions(self):
        data = self.answer("Graph progress for Production")["insight"]
        self.assertEqual(data["view"], "bar")
        self.assertEqual(data["mode"], "rules")
        self.assertEqual(data["event_clock"], "17:43")
        self.assertEqual(data["event_revision"], self.wedding.revision)
        self.assertEqual(data["series"], [{"label": "Production", "completed": 1, "remaining": 1}])
        self.assertEqual(self.answer("Show handoff waits")["insight"]["metric"], "wait")
        self.assertEqual(len(self.answer("Show timetable")["insight"]["rows"]), 5)
        self.assertEqual(self.answer("Write me a poem")["insight"]["title"], "What you can ask")

    def test_what_if_compares_finish_without_writing(self):
        self.delay_transport()
        audit_count = AuditEntry.objects.count()
        answer = self.answer("What if couple portraits take 5 minutes?")
        scenario = answer["insight"]["scenario"]

        self.assertEqual(scenario["task"], "Couple portraits")
        self.assertEqual(scenario["baseline"], "18:25")
        self.assertEqual(scenario["forecast"], "18:20")
        self.assertEqual(scenario["recovery_minutes"], 5)
        self.assertEqual(self.answer("How could we finish faster?")["insight"]["scenario"], scenario)
        self.assertEqual(insights.dashboard(self.owner, self.wedding.pk)["milestone"]["forecast"], "18:25")
        self.assertEqual(self.wedding.tasks.get(code="PH-01").duration, 10)
        self.assertEqual(AuditEntry.objects.count(), audit_count)

    def test_confirmed_blocker_removes_forecast_and_prevents_speculative_gain(self):
        self.transport.blocker = "Couple still en route"
        self.transport.save(update_fields=["blocker"])
        data = insights.dashboard(self.owner, self.wedding.pk)

        self.assertIsNone(data["milestone"]["forecast"])
        self.assertEqual(data["bottleneck"]["reason"], "Couple still en route")
        self.assertIsNone(data["metrics"]["projected_wait_minutes"])
        reply = self.answer("Could we finish faster?")
        self.assertNotIn("scenario", reply["insight"])
        self.assertIn("Verify that input", reply["answer"])

    def test_client_is_limited_to_published_data_and_own_requests(self):
        self.delay_transport()
        other = get_user_model().objects.create(username="other_client")
        Membership.objects.create(user=other, event=self.wedding, role=Membership.Role.CLIENT)
        ClientRequest.objects.create(event=self.wedding, author=other, note="Other request", submitted_at=1063)
        own = ClientRequest.objects.create(event=self.wedding, author=self.client_user, note="When can we enter?", submitted_at=1063)

        data = insights.dashboard(self.client_user, self.wedding.pk)
        self.assertEqual(data["scope"], "published")
        self.assertNotIn("clock", data["event"])
        self.assertNotIn("revision", data["event"])
        self.assertIsNone(data["metrics"])
        self.assertIsNone(data["bottleneck"])
        self.assertEqual(data["teams"], [])
        self.assertEqual(data["milestone"]["forecast"], "18:05")
        self.assertEqual(data["milestone"]["next_check_in"], "17:50")
        self.assertEqual(len(data["timetable"]), 2)
        self.assertEqual([row["id"] for row in data["requests"]], [own.pk])
        timetable = self.answer("Show my published timetable", self.client_user)
        self.assertIn("18:05", timetable["answer"])
        self.assertNotIn("event_revision", timetable["insight"])
        self.assertNotIn("Transport", self.answer("What is lagging?", self.client_user)["answer"])
        self.assertEqual(self.answer("What is the status of my requests?", self.client_user)["insight"]["requests"][0]["id"], own.pk)

    @patch("operations.insights._model_route")
    def test_permission_checks_and_provider_response_validation(self, route):
        self.provider.return_value = {"text": "sarvam"}
        for username in ["worker", "lead"]:
            with self.assertRaises(services.DomainError) as denied:
                self.answer("Show me everything", get_user_model().objects.get(username=username))
            self.assertEqual(denied.exception.status, 403)
        with self.assertRaises(services.DomainError) as denied:
            insights.answer_insights(self.client_user, self.expo.pk, "Show me the timetable")
        self.assertEqual(denied.exception.status, 403)
        route.assert_not_called()

        route.return_value = "progress"
        result = self.answer("Give me a breakdown of crew output")
        self.assertEqual(result["insight"]["mode"], "ai")
        self.assertIn("1 of 4", result["answer"])
        self.assertEqual(self.answer("Show my timetable", self.client_user)["insight"]["mode"], "rules")
        route.side_effect = speech.SpeechError("Service unavailable")
        self.assertEqual(self.answer("Graph progress by team")["insight"]["mode"], "rules")

    @patch("operations.views.speech.transcribe")
    def test_dashboard_typed_and_voice_endpoints_return_grounded_reports(self, transcribe):
        self.client.force_login(self.owner)
        dashboard = self.client.get("/api/insights/", {"event_id": self.wedding.pk})
        self.assertEqual(dashboard.status_code, 200, dashboard.content)
        self.assertEqual(dashboard.json()["metrics"]["total"], 4)

        text = "Graph progress by team"
        fields = {"mode": "insights", "event_id": self.wedding.pk}
        typed = self.client.post("/api/propose/", json.dumps({"text": text, **fields}), content_type="application/json")
        transcribe.return_value = {"transcript": text, "lang": "en-IN"}
        audio = SimpleUploadedFile("question.webm", b"synthetic audio fixture", content_type="audio/webm")
        spoken = self.client.post("/api/voice/", {"audio": audio, **fields})
        self.assertEqual(typed.status_code, 200, typed.content)
        self.assertEqual(spoken.status_code, 200, spoken.content)
        self.assertEqual(typed.json()["insight"], spoken.json()["insight"])
        self.assertEqual(sum(row["completed"] for row in spoken.json()["insight"]["series"]), 1)
