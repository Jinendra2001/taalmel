import json
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from .models import AuditEntry, Event, Proposal


class OperationsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())
        cls.wedding = Event.objects.get(name="Mehta Sangeet")
        cls.transport = cls.wedding.tasks.get(code="TR-01")
        cls.portraits = cls.wedding.tasks.get(code="PH-01")

    def sign_in(self, role):
        self.client.force_login(get_user_model().objects.get(username=role))

    def get_snapshot(self):
        response = self.client.get("/api/snapshot/")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def post(self, endpoint, **data):
        return self.client.post(f"/api/{endpoint}/", json.dumps(data), content_type="application/json")

    def eta_proposal(self, eta="18:10"):
        self.sign_in("worker")
        response = self.post("propose", text=f"Transport ETA {eta}", task_id=self.transport.pk)
        self.assertEqual(response.status_code, 200, response.content)
        proposal_id = response.json().get("proposal_id")
        self.assertIsNotNone(proposal_id, response.content)
        return proposal_id

    def test_confirm_preview_and_publish(self):
        proposal_id = self.eta_proposal()
        self.sign_in("manager")
        self.assertEqual(self.get_snapshot()["event"]["forecast"], "18:05")
        self.sign_in("worker")
        saved = self.post("confirm", proposal_id=proposal_id)
        self.assertEqual(saved.status_code, 200, saved.content)
        self.sign_in("manager")
        state = self.get_snapshot()
        self.assertEqual(state["event"]["forecast"], "18:25")
        self.assertEqual(state["event"]["slip"], 20)
        self.assertEqual(state["forecast"]["chain"], ["Transport handover", "Couple portraits", "Stage cue", "Grand entrance"])
        preview = self.post("action", action="preview", task_id=self.portraits.pk, duration=5)
        self.assertEqual(preview.status_code, 200, preview.content)
        self.assertEqual(preview.json()["preview"]["forecast"], "18:20")
        self.assertEqual(self.get_snapshot()["event"]["forecast"], "18:25")
        applied = self.post("action", action="apply_preview", task_id=self.portraits.pk, duration=5, revision=state["revision"])
        self.assertEqual(applied.status_code, 200, applied.content)
        self.assertEqual(applied.json()["snapshot"]["event"]["baseline"], "18:05")
        self.sign_in("client")
        self.assertEqual(self.get_snapshot()["client_release"]["time"], "18:05")
        self.sign_in("manager")
        released = self.post("action", action="publish", revision=applied.json()["snapshot"]["revision"],
                             note="The entrance is expected at 18:20.")
        self.assertEqual(released.status_code, 200, released.content)
        self.sign_in("client")
        self.assertEqual(self.get_snapshot()["client_release"]["time"], "18:20")

    def test_scope_across_events_actions_and_proposals(self):
        proposal_id = self.eta_proposal()
        self.assertEqual([row["id"] for row in self.get_snapshot()["tasks"]], [self.transport.pk])
        self.assertEqual(self.client.get("/api/snapshot/", {"event_id": Event.objects.get(name="Bharat Design Expo").pk}).status_code, 403)
        self.assertEqual(self.post("action", action="start", task_id=self.portraits.pk).status_code, 403)
        self.sign_in("lead")
        self.assertEqual(self.post("confirm", proposal_id=proposal_id).status_code, 403)
        self.sign_in("owner")
        portfolio = self.get_snapshot()["events"]
        expo = Event.objects.get(name="Bharat Design Expo")
        self.assertEqual([(row["id"], row["name"]) for row in portfolio],
                         [(self.wedding.pk, self.wedding.name), (expo.pk, expo.name)])
        self.assertEqual(self.client.get("/api/snapshot/", {"event_id": portfolio[1]["id"]}).status_code, 200)
        self.assertEqual(self.post("action", action="publish").status_code, 403)
        self.sign_in("client")
        current = self.get_snapshot()
        self.assertNotIn("forecast", current)
        self.assertNotIn("revision", current["event"])
        self.assertEqual(current["tasks"], [])
        self.assertEqual(current["audit"], [])
        self.assertIsNone(current["budget"])

    def test_repeated_confirm_and_changed_arguments(self):
        proposal_id = self.eta_proposal()
        initial = AuditEntry.objects.count()
        self.assertEqual(self.post("confirm", proposal_id=proposal_id).status_code, 200)
        self.assertEqual(self.post("confirm", proposal_id=proposal_id).status_code, 200)
        self.assertEqual(self.post("confirm", proposal_id=proposal_id, eta="18:40").status_code, 409)
        self.assertEqual(AuditEntry.objects.count(), initial + 1)

    @patch("operations.views.speech.transcribe")
    def test_audio_requires_confirmation(self, transcribe):
        self.sign_in("worker")
        transcribe.return_value = {"transcript": "Gaadi late hai. Couple shaam 6:10 tak lobby pahunch jayega.", "lang": "hi-IN"}
        upload = SimpleUploadedFile("short.webm", b"synthetic audio fixture", content_type="audio/webm")
        response = self.client.post("/api/voice/", {"audio": upload, "task_id": self.transport.pk})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["proposal"]["eta"], "18:10")
        self.transport.refresh_from_db()
        self.assertIsNone(self.transport.eta)
        confirmed = self.post("confirm", proposal_id=response.json()["proposal_id"])
        self.assertEqual(confirmed.status_code, 200, confirmed.content)
        self.transport.refresh_from_db()
        self.assertEqual(self.transport.eta, 1090)
        self.assertEqual(response.json()["language"], "hi-en")
        self.assertEqual(response.json()["input_language"], "hi-IN")
        capture = confirmed.json()["snapshot"]["audit"][0]["capture"]
        self.assertEqual(capture["source"], "voice")
        self.assertEqual(capture["language"], "hi-IN")
        self.assertEqual(capture["transcript"], transcribe.return_value["transcript"])
        self.assertTrue(capture["english"])

    @patch("operations.views.speech.synthesize", return_value=(b"demo audio", "audio/wav"))
    @patch("operations.views.speech.localize", return_value="प्रवेश 18:25 बजे अपेक्षित है।")
    def test_readback_uses_localized_text(self, localize, synthesize):
        self.sign_in("worker")
        response = self.post("speak", text="Entrance is expected at 18:25.", language="hi-IN")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response["Content-Type"], "audio/wav")
        localize.assert_called_once_with("Entrance is expected at 18:25.", "hi-IN")
        synthesize.assert_called_once_with(localize.return_value, "hi-IN")

    def test_client_answer_uses_only_the_last_release(self):
        proposal = self.eta_proposal()
        self.assertEqual(self.post("confirm", proposal_id=proposal).status_code, 200)
        self.sign_in("client")
        answer = self.post("propose", text="When is the entrance?").json()["answer"]
        self.assertIn("18:05", answer)
        self.assertNotIn("18:25", answer)

    def test_spoken_partial_progress_updates_without_completing(self):
        self.sign_in("worker")
        draft = self.post("propose", text="Transport is 75% done", task_id=self.transport.pk)
        self.assertEqual(draft.status_code, 200, draft.content)
        self.assertEqual(draft.json()["proposal"]["intent"], "progress")
        self.assertEqual(draft.json()["proposal"]["progress"], 75)
        self.transport.refresh_from_db()
        self.assertEqual(self.transport.progress, 65)
        update = self.post("confirm", proposal_id=draft.json()["proposal_id"], progress=80)
        self.assertEqual(update.status_code, 200, update.content)
        self.transport.refresh_from_db()
        self.assertEqual(self.transport.progress, 80)
        self.assertEqual(self.transport.state, "in_progress")

    def test_completion_and_next_question_answers_after_confirmation(self):
        self.sign_in("worker")
        draft = self.post("propose", text="Ye kaam ho gaya hai, agla kya hai?",
                          task_id=self.transport.pk, language="hi-IN")
        self.assertEqual(draft.status_code, 200, draft.content)
        self.assertEqual(draft.json()["proposal"]["intent"], "complete")
        self.assertNotIn("answer", draft.json())
        update = self.post("confirm", proposal_id=draft.json()["proposal_id"])
        self.assertEqual(update.status_code, 200, update.content)
        self.assertEqual(update.json()["answer"], "There are no unfinished tasks in your current assignments.")
        self.assertEqual(update.json()["language"], "hi-IN")
        self.transport.refresh_from_db()
        self.assertEqual(self.transport.state, "done")

    def test_stale_proposal_and_ambiguous_time(self):
        proposal = self.eta_proposal()
        self.sign_in("manager")
        self.assertEqual(self.post("action", action="advance_clock", minutes=1).status_code, 200)
        self.sign_in("worker")
        self.assertEqual(self.post("confirm", proposal_id=proposal).status_code, 409)
        count = Proposal.objects.count()
        response = self.post("propose", text="Transport ETA 6:10", task_id=self.transport.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json().get("clarification"))
        self.assertEqual(Proposal.objects.count(), count)

    def test_prerequisite_requires_actual_completion(self):
        self.sign_in("lead")
        self.assertEqual(self.post("action", action="ack", task_id=self.portraits.pk).status_code, 200)
        self.assertEqual(self.post("action", action="start", task_id=self.portraits.pk).status_code, 409)
        self.sign_in("manager")
        self.assertEqual(self.post("action", action="advance_clock", minutes=7).status_code, 200)
        self.sign_in("worker")
        self.assertEqual(self.post("action", action="done", task_id=self.transport.pk).status_code, 200)
        self.sign_in("lead")
        self.assertEqual(self.post("action", action="start", task_id=self.portraits.pk).status_code, 200)

    def test_asset_and_safe_budget(self):
        self.sign_in("lead")
        asset = self.get_snapshot()["assets"][0]
        draft = self.post("propose", text="Returned the camera tripod kit")
        self.assertEqual(draft.status_code, 200, draft.content)
        self.assertEqual(draft.json()["proposal"]["asset_id"], asset["id"])
        self.assertEqual(self.get_snapshot()["assets"][0]["status"], "CHECKED_OUT")
        self.assertEqual(self.post("confirm", proposal_id=draft.json()["proposal_id"]).status_code, 200)
        self.assertEqual(self.get_snapshot()["assets"][0]["status"], "RETURNED")
        self.assertEqual(self.post("action", action="budget_add", label="Extra cable", amount=500).status_code, 403)
        self.sign_in("manager")
        initial = self.get_snapshot()
        stage = next(asset for asset in initial["assets"] if asset["name"] == "Modular stage")
        self.assertGreater(stage["due_date"], initial["event"]["date"])
        self.assertEqual(initial["budget"]["paid"], 62000)
        self.assertEqual(self.post("action", action="budget_add", label="Extra cable", amount=500).status_code, 200)
        budget = self.get_snapshot()["budget"]
        self.assertEqual(budget["remaining"], 33500)
        extra = next(entry for entry in budget["entries"] if entry["label"] == "Extra cable")
        paid = self.post("action", action="budget_pay", entry_id=extra["id"])
        self.assertEqual(paid.status_code, 200, paid.content)
        self.assertEqual(paid.json()["snapshot"]["budget"]["paid"], 62500)
        self.assertEqual(paid.json()["snapshot"]["budget"]["remaining"], 33500)
        self.assertEqual(self.post("action", action="budget_pay", entry_id=extra["id"]).status_code, 409)
        self.assertEqual(self.post("action", action="budget_add", label="Overrun", amount=35000).status_code, 409)

    def test_progress_does_not_make_a_stale_eta_fresh(self):
        proposal = self.eta_proposal()
        self.assertEqual(self.post("confirm", proposal_id=proposal).status_code, 200)
        self.sign_in("manager")
        self.assertEqual(self.post("action", action="advance_clock", minutes=16).status_code, 200)
        self.assertEqual(self.post("action", action="update", task_id=self.transport.pk, progress=85).status_code, 200)
        state = self.get_snapshot()
        self.assertIsNone(state["event"]["forecast"])
        self.assertEqual(state["tasks"][0]["eta_updated_at"], "17:43")
        self.assertEqual(state["tasks"][0]["updated_at"], "17:59")
        self.assertIsNone(state["analytics"]["projected_wait_minutes"])
        self.assertGreater(state["analytics"]["unknown_wait_count"], 0)

    def test_analytics_distinguish_elapsed_and_projected_handoff_wait(self):
        proposal = self.eta_proposal()
        self.assertEqual(self.post("confirm", proposal_id=proposal).status_code, 200)
        self.sign_in("manager")
        self.assertEqual(self.post("action", action="advance_clock", minutes=10).status_code, 200)
        analytics = self.get_snapshot()["analytics"]
        self.assertEqual(analytics["completed"], 1)
        self.assertEqual(analytics["ack_median_minutes"], 5)
        team = next(team for team in analytics["by_team"] if team["team"] == "Photography")
        self.assertEqual(team["observed_wait_minutes"], 3)
        self.assertEqual(team["projected_wait_minutes"], 20)

    def test_stale_publication_keeps_last_approved_value(self):
        self.sign_in("manager")
        revision = self.get_snapshot()["revision"]
        proposal = self.eta_proposal()
        self.assertEqual(self.post("confirm", proposal_id=proposal).status_code, 200)
        self.sign_in("manager")
        self.assertEqual(self.post("action", action="publish", revision=revision).status_code, 409)
        self.sign_in("client")
        self.assertEqual(self.get_snapshot()["client_release"]["time"], "18:05")

    def test_manager_correction_keeps_previous_and_new_estimates_in_audit(self):
        proposal = self.eta_proposal()
        self.assertEqual(self.post("confirm", proposal_id=proposal).status_code, 200)
        self.sign_in("manager")
        corrected = self.post("action", action="correct_eta", task_id=self.transport.pk, eta="18:00", note="Verified with transport")
        self.assertEqual(corrected.status_code, 200, corrected.content)
        state = corrected.json()["snapshot"]
        self.assertEqual(state["event"]["forecast"], "18:15")
        self.assertEqual(state["audit"][0]["note"], "ETA corrected from 18:10 to 18:00. Verified with transport")

    def test_client_request_and_manager_reply(self):
        self.sign_in("client")
        created = self.post("action", action="request", note="Where should guests wait?")
        self.assertEqual(created.status_code, 200, created.content)
        request_id = created.json()["snapshot"]["requests"][0]["id"]
        self.sign_in("manager")
        resolved = self.post("action", action="request_resolve", request_id=request_id, note="Please wait near the courtyard.")
        self.assertEqual(resolved.status_code, 200, resolved.content)
        self.sign_in("client")
        self.assertEqual(self.get_snapshot()["requests"][0]["reply"], "Please wait near the courtyard.")

    def test_missing_estimate_propagates_and_cycles_are_rejected(self):
        self.sign_in("manager")
        self.assertEqual(self.post("action", action="advance_clock", minutes=16).status_code, 200)
        self.assertIsNone(self.get_snapshot()["event"]["forecast"])
        self.transport.predecessors.add(self.portraits)
        self.assertEqual(self.client.get("/api/snapshot/").status_code, 409)
