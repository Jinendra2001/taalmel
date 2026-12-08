from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase

from . import driver_checkins
from .models import DriverCheckIn, Event, InputJournalEntry, Membership


class DriverCheckInTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())
        cls.event = Event.objects.get(name="Mehta Sangeet")
        cls.transport = cls.event.tasks.get(code="TR-01")

    def browser(self, role):
        browser = Client()
        browser.force_login(get_user_model().objects.get(username=role))
        return browser

    def post(self, browser, endpoint, **body):
        return browser.post(f"/api/{endpoint}/", body, content_type="application/json")

    def ask(self, browser, text, role, **extra):
        return self.post(browser, "propose", text=text, assistant="1", assistant_role=role, language="auto", **extra)

    def snapshot(self, browser):
        response = browser.get("/api/snapshot/")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def draft_request(self, client):
        result = self.ask(client, "Could you please check with the driver?", "client")
        self.assertEqual(result.status_code, 200, result.content)
        proposal = result.json()["proposal"]
        self.assertEqual(proposal["action"], driver_checkins.REQUEST)
        self.assertNotIn("task_id", proposal)
        return proposal["id"]

    def confirm(self, browser, proposal, **data):
        response = self.post(browser, "confirm", proposal_id=proposal, **data)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    @patch("operations.speech.transcribe", return_value={"transcript": "Car ETA is 18:10. Internal crew note.", "lang": "en-IN"})
    def test_reviewed_voice_callback_sends_only_edited_estimate_to_the_requester(self, transcribe):
        client, worker = self.browser("client"), self.browser("worker")
        initial = self.ask(client, "When will the car arrive?", "client").json()
        self.assertIn("don't have", initial["answer"])
        self.assertNotIn("proposal", initial)
        self.assertFalse(DriverCheckIn.objects.exists())

        draft = self.draft_request(client)
        self.assertFalse(DriverCheckIn.objects.exists())
        self.assertEqual(self.snapshot(worker)["driver_checkins"], [])
        requested = self.confirm(client, draft)
        row = requested["snapshot"]["driver_checkins"][0]
        self.assertEqual(row["status"], "pending")
        self.assertNotIn("task_id", row)
        self.assertEqual(self.snapshot(worker)["driver_checkins"][0]["task_id"], self.transport.pk)
        self.assertEqual(self.snapshot(self.browser("photo"))["driver_checkins"], [])

        audio = SimpleUploadedFile("clip.webm", b"synthetic audio", content_type="audio/webm")
        response = worker.post("/api/voice/", {"audio": audio, "checkin_id": row["id"], "assistant": "1"})
        self.assertEqual(response.status_code, 200, response.content)
        prepared = response.json()["proposal"]
        self.assertEqual(prepared["action"], driver_checkins.REPLY)
        self.assertEqual(prepared["eta"], "18:10")
        self.transport.refresh_from_db()
        self.assertIsNone(self.transport.eta)
        self.assertEqual(self.snapshot(client)["driver_checkins"][0]["status"], "pending")

        self.confirm(worker, prepared["id"], eta="18:12")
        self.transport.refresh_from_db()
        self.assertEqual(self.transport.eta, 1092)
        callback = DriverCheckIn.objects.get()
        self.assertEqual(callback.reply_proposal_id, prepared["id"])
        self.assertEqual(callback.estimated_arrival, 1092)
        receipt = InputJournalEntry.objects.get(proposal_id=prepared["id"])
        self.assertIn("Internal crew note", receipt.transcript)
        self.assertEqual(receipt.status, "confirmed")
        self.assertEqual(self.event.release.time, 1085)
        self.assertEqual(self.snapshot(worker)["driver_checkins"], [])
        result = self.ask(client, "Has the driver replied?", "client").json()
        self.assertIn("18:12", result["answer"])
        self.assertNotIn("Internal crew note", repr(result))
        self.assertNotIn("18:10", result["answer"])
        self.assertEqual(result["driver_checkin"]["answer_source"], "assigned_worker")

    def test_pending_requests_are_deduplicated_including_overlapping_drafts(self):
        client = self.browser("client")
        first = self.draft_request(client)
        second = self.draft_request(client)
        self.confirm(client, first)
        self.confirm(client, second)
        self.assertEqual(DriverCheckIn.objects.count(), 1)
        pending = self.ask(client, "Ask the driver for an ETA.", "client").json()
        self.assertIn("pending", pending["answer"])
        self.assertNotIn("proposal", pending)
        self.assertEqual(len(self.snapshot(self.browser("worker"))["driver_checkins"]), 1)

    def test_callback_permissions_aggregate_no_unrelated_recipients(self):
        client = self.browser("client")
        self.confirm(client, self.draft_request(client))
        checkin = DriverCheckIn.objects.get()
        other = get_user_model().objects.create_user("other-client")
        Membership.objects.create(user=other, event=self.event, role=Membership.Role.CLIENT)
        other_client = self.browser("other-client")
        self.assertEqual(self.snapshot(other_client)["driver_checkins"], [])
        forbidden = self.ask(self.browser("photo"), "ETA is 18:10", "worker", checkin_id=checkin.id)
        self.assertEqual(forbidden.status_code, 403)
        forbidden = self.ask(client, "ETA is 18:10", "client", checkin_id=checkin.id)
        self.assertEqual(forbidden.status_code, 403)
        bypass = self.post(client, "action", action=driver_checkins.REQUEST)
        self.assertEqual(bypass.status_code, 403)
        bypass_reply = self.post(self.browser("worker"), "action", action=driver_checkins.REPLY,
                                 checkin_id=checkin.id, eta="18:15")
        self.assertEqual(bypass_reply.status_code, 403)
        reply = self.ask(self.browser("worker"), "18:10", "worker", checkin_id=checkin.id).json()["proposal"]["id"]
        self.assertEqual(self.post(self.browser("photo"), "confirm", proposal_id=reply).status_code, 403)
        self.confirm(self.browser("worker"), reply)
        self.assertEqual(self.snapshot(other_client)["driver_checkins"], [])
        result = self.ask(other_client, "When will the car arrive?", "client").json()
        self.assertNotIn("18:10", result["answer"])

    def test_plain_eta_and_ambiguous_utterance_do_not_share_a_callback(self):
        client, worker = self.browser("client"), self.browser("worker")
        self.confirm(client, self.draft_request(client))
        checkin = DriverCheckIn.objects.get()
        normal = self.ask(worker, "Transport ETA 18:15", "worker").json()
        self.assertEqual(normal["proposal"]["action"], "update")
        self.confirm(worker, normal["proposal"]["id"])
        self.assertIsNone(DriverCheckIn.objects.get().estimated_arrival)
        uncertain = self.ask(worker, "Will the car arrive at 18:10?", "worker", checkin_id=checkin.id).json()
        self.assertIn("clarification", uncertain)
        self.assertNotIn("proposal", uncertain)
        self.assertFalse(driver_checkins.is_client_request("Don't ask the driver"))
        self.assertFalse(driver_checkins.is_client_request("Did you ask the driver?"))
        self.assertFalse(driver_checkins.is_client_request("I might ask the driver myself."))
        self.assertTrue(driver_checkins.is_client_request("क्या आप ड्राइवर से पूछ सकते हैं?"))

    @patch("operations.speech.transcribe")
    def test_relative_worker_voice_uses_the_captured_event_clock_and_review(self, transcribe):
        client, worker = self.browser("client"), self.browser("worker")
        self.confirm(client, self.draft_request(client))
        checkin = DriverCheckIn.objects.get()
        utterance = "I’ll be there in 10 minutes. I’m stuck in traffic."

        def hear(*args):
            Event.objects.filter(pk=self.event.pk).update(clock=1064)
            return {"transcript": utterance, "lang": "en-IN"}

        transcribe.side_effect = hear
        audio = SimpleUploadedFile("clip.webm", b"synthetic clip", content_type="audio/webm")
        response = worker.post("/api/voice/", {"audio": audio, "checkin_id": checkin.id})
        self.assertEqual(response.status_code, 200, response.content)
        proposal = response.json()["proposal"]
        self.assertEqual(proposal["eta"], "17:53")
        self.assertEqual(InputJournalEntry.objects.get(proposal_id=proposal["id"]).transcript, utterance)
        self.assertIsNone(DriverCheckIn.objects.get().estimated_arrival)
        for text in ("Will I be there in 10 minutes", "Sound check will finish in 10 minutes",
                     "I'll be there in 10 or 15 minutes", "I'll be there in 10 minutes at 18:10"):
            with self.subTest(text=text):
                result = self.ask(worker, text, "worker", checkin_id=checkin.id).json()
                self.assertIn("clarification", result)
        hindi = self.ask(worker, "10 मिनट में पहुँचूँगा", "worker", checkin_id=checkin.id)
        self.assertEqual(hindi.json()["proposal"]["eta"], "17:54")
        self.confirm(worker, proposal["id"])
        closure = self.snapshot(client)["driver_checkins"][0]
        self.assertEqual(closure["estimated_arrival"], "17:53")
        self.assertNotIn("traffic", repr(closure))

        context = {"role": "worker", "tasks": []}
        self.assertIsNone(driver_checkins.extract_worker_eta("I'll be there in 10 minutes", context,
                                                            self.transport, 1435))
