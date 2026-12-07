import base64
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from operations import speech


CONTEXT = {
    "role": "worker",
    "selected_task_id": 7,
    "tasks": [
        {"id": 7, "title": "Transport", "aliases": ["gaadi", "गाड़ी"]},
        {"id": 8, "title": "Portraits", "aliases": ["photo"]},
    ],
    "members": [{"username": "lead", "name": "Neha Singh"}],
    "language": "hi-IN",
}


class SpeechProviderTests(unittest.TestCase):
    @patch.dict("os.environ", {"SARVAM_API_KEY": "test-key"}, clear=True)
    @patch("operations.speech._post")
    def test_transcription_uses_saaras_with_browser_multipart(self, post):
        post.return_value = {"transcript": "गाड़ी late है।", "language_code": "hi-IN"}
        result = speech.transcribe(b"audio bytes", "audio/webm;codecs=opus")
        self.assertEqual(result, {"transcript": "गाड़ी late है।", "lang": "hi-IN"})
        url, body, headers = post.call_args.args
        self.assertEqual(url, "https://api.sarvam.ai/speech-to-text")
        self.assertIn(b'saaras:v4', body)
        self.assertIn(b'codemix', body)
        self.assertIn(b'name="language_code"\r\n\r\nunknown', body)
        self.assertIn(b'filename="clip.webm"', body)
        self.assertTrue(headers["Content-Type"].startswith("multipart/form-data; boundary="))

    @patch.dict("os.environ", {"SARVAM_API_KEY": "test-key"}, clear=True)
    @patch("operations.speech._post", return_value={"transcript": "Ready"})
    def test_transcription_accepts_safari_mp4_and_firefox_ogg(self, post):
        for mime, extension in (("audio/mp4;codecs=mp4a.40.2", "m4a"), ("audio/ogg;codecs=opus", "ogg")):
            with self.subTest(mime=mime):
                self.assertEqual(speech.transcribe(b"clip", mime)["transcript"], "Ready")
                self.assertIn(f'filename="clip.{extension}"'.encode(), post.call_args.args[1])

    @patch.dict("os.environ", {"SARVAM_API_KEY": "test-key"}, clear=True)
    @patch("operations.speech._post", return_value={"transcript": "...", "language_code": "hi-IN"})
    def test_silence_requires_retry(self, post):
        with self.assertRaisesRegex(speech.SpeechError, "couldn't hear"):
            speech.transcribe(b"audio bytes", "audio/webm")

    @patch.dict("os.environ", {"SARVAM_API_KEY": "test-key"}, clear=True)
    @patch("operations.speech._post")
    def test_tts_decodes_audio_and_uses_output_language(self, post):
        post.return_value = {"audios": [base64.b64encode(b"mp3 fixture").decode()]}
        self.assertEqual(speech.synthesize("কাজ শুরু হয়েছে।", "bn-IN"), (b"mp3 fixture", "audio/mpeg"))
        self.assertEqual(post.call_args.args[1]["language_code"], "bn-IN")
        self.assertEqual(post.call_args.args[1]["model"], "bulbul:v4-flash")
        self.assertEqual(post.call_args.args[1]["speaker"], "roopa_bn_conversational")
        self.assertTrue(post.call_args.args[1]["enable_preprocessing"])
        self.assertEqual(speech.synthesize("गाड़ी का expected time 17:50 बजे है।", "hi-en")[1], "audio/mpeg")
        self.assertEqual(post.call_args.args[1]["speaker"], "simran_enhi_customer")
        self.assertEqual(post.call_args.args[1]["language_code"], "hi-IN")

    @patch.dict("os.environ", {}, clear=True)
    def test_missing_credentials_keep_form_available(self):
        self.assertEqual(speech.provider_status(), {"stt": "none", "text": "rules", "tts": "none"})
        with self.assertRaisesRegex(speech.SpeechError, "use the form"):
            speech.transcribe(b"audio bytes", "audio/webm")

    @patch.dict("os.environ", {"STT_PROVIDER": "sarvam", "TEXT_PROVIDER": "openai",
                               "TTS_PROVIDER": "sarvam", "SARVAM_API_KEY": "   "}, clear=True)
    def test_named_provider_without_a_key_is_not_available(self):
        self.assertEqual(speech.provider_status(), {"stt": "none", "text": "rules", "tts": "none"})

    @patch.dict("os.environ", {}, clear=True)
    @patch("operations.speech._post")
    def test_matching_language_bypasses_cloud_translation(self, post):
        self.assertEqual(speech.localize("ETA is 18:10.", "en-IN"), "ETA is 18:10.")
        self.assertEqual(speech.localize("गाड़ी 18:10 तक पहुँचेगी।", "hi-IN"), "गाड़ी 18:10 तक पहुँचेगी।")
        with self.assertRaisesRegex(speech.SpeechError, "translated reply is unavailable"):
            speech.localize("ETA is 18:10.", "bn-IN")
        post.assert_not_called()

    @patch.dict("os.environ", {"SARVAM_API_KEY": "test-key"}, clear=True)
    @patch("operations.speech._post")
    def test_readback_translates_only_to_the_requested_language_with_exact_numerals(self, post):
        post.return_value = {"translated_text": "Portraits ১৮:১০-এ। বাজেট ₹২০,০০০।"}
        source = "Portraits at 18:10. Budget ₹20,000."
        self.assertEqual(speech.localize(source, "bn-IN"), post.return_value["translated_text"])
        url, payload, headers = post.call_args.args
        self.assertEqual(url, "https://api.sarvam.ai/translate")
        self.assertEqual(payload, {"input": source, "source_language_code": "en-IN", "target_language_code": "bn-IN",
                                   "model": "mayura:v1", "mode": "modern-colloquial", "numerals_format": "international"})
        self.assertEqual(headers["api-subscription-key"], "test-key")
        for unusable in ("Portraits at 18:10. Budget ₹20,000.", "Portraits 18:15 बजे।", "Portraits 18:15-এ। বাজেট ₹20,000।"):
            with self.subTest(unusable=unusable):
                post.return_value = {"translated_text": unusable}
                with self.assertRaises(speech.SpeechError):
                    speech.localize(source, "bn-IN")

    @patch.dict("os.environ", {"SARVAM_API_KEY": "test-key"}, clear=True)
    @patch("operations.speech.urlopen")
    def test_http_error_does_not_surface_provider_content_or_key(self, request):
        request.side_effect = HTTPError("https://example.test", 402, "quota for test-key", {}, None)
        with self.assertRaises(speech.SpeechError) as error:
            speech.transcribe(b"audio bytes", "audio/webm")
        self.assertIn("usage limit", error.exception.public_message)
        self.assertNotIn("test-key", str(error.exception))


@patch.dict("os.environ", {"TEXT_PROVIDER": "rules"}, clear=True)
class RuleIntentTests(unittest.TestCase):
    def test_automatic_input_and_reply_locales_are_distinct(self):
        for text, supplied, detected, reply in (
            ("कितना time लगेगा गाड़ी आने में?", "hi-in", "hi-IN", "hi-en"),
            ("गाड़ी आने में कितनी देर है?", "hi-IN", "hi-IN", "hi-IN"),
            ("Gaadi kab aayegi?", "", "hi-IN", "hi-en"),
            ("গাড়ি কখন আসবে?", "bn-IN", "bn-IN", "bn-IN"),
            ("When will the car arrive?", "en-IN", "en-IN", "en-IN"),
        ):
            with self.subTest(text=text):
                self.assertEqual(speech.input_language(text, supplied), detected)
                self.assertEqual(speech.reply_language("auto", text, detected), reply)
        self.assertEqual(speech.reply_language("en-IN", "गाड़ी कब आएगी?", "hi-IN"), "en-IN")

    def test_arrival_question_with_or_without_punctuation_is_read_only_and_scoped(self):
        for text in ("कितना time लगेगा गाड़ी आने में", "Gaadi kab aayegi?", "When will the car arrive?"):
            with self.subTest(text=text):
                self.assertEqual(speech.interpret(text, CONTEXT)["intent"], "ask")
                self.assertEqual(speech.arrival_task(text, CONTEXT["tasks"]), 7)
                self.assertIsNone(speech.arrival_task(text, CONTEXT["tasks"][1:]))
        self.assertIsNone(speech.arrival_task("When will portraits arrive?", CONTEXT["tasks"]))

    def test_mixed_language_eta_uses_selected_task_and_24_hour_time(self):
        result = speech.interpret("गाड़ी 6:10 PM तक पहुँच जाएगी।", CONTEXT)
        self.assertEqual((result["intent"], result["task_id"], result["eta"]), ("eta", 7, "18:10"))
        self.assertEqual(result["note"], "गाड़ी 6:10 PM तक पहुँच जाएगी।")

    def test_unqualified_or_conflicting_eta_remains_a_clarification(self):
        for text in ("Arrival ETA 6:10", "ETA 18:10 or 18:50", "ETA at 1810 or by 1850",
                     "ETA at 1810 or 1850", "Arrival ETA 1810.50", "Arrival ETA 1265"):
            with self.subTest(text=text):
                result = speech.interpret(text, CONTEXT)
                self.assertEqual(result["intent"], "clarify")
                self.assertEqual(result["eta"], "")

    def test_provider_rendered_compact_clock_is_normalized(self):
        heard = "Transport handover expected at 1810. Transport hand"
        result = speech.interpret(heard, CONTEXT)
        self.assertEqual((result["intent"], result["task_id"], result["eta"]), ("eta", 7, "18:10"))
        self.assertEqual(result["note"], heard)

    def test_bhojpuri_evening_word_resolves_code_mixed_eta(self):
        heard = "गाड़ी थोड़ी late बा। दूल्हा-दुल्हिन सांझ के 6:10 तक lobby में पहुँच जेहें।"
        result = speech.interpret(heard, CONTEXT)
        self.assertEqual((result["intent"], result["task_id"], result["eta"]), ("eta", 7, "18:10"))
        self.assertEqual(result["note"], heard)

    def test_questions_and_negation_do_not_mark_completion(self):
        self.assertEqual(speech.interpret("Why are portraits blocked?", CONTEXT)["intent"], "ask")
        self.assertEqual(speech.interpret("Transport is not done", CONTEXT)["intent"], "clarify")
        self.assertEqual(speech.interpret("Transport is done", CONTEXT)["intent"], "complete")
        self.assertEqual(speech.interpret("Transport ho gaya kya", CONTEXT)["intent"], "ask")

    def test_partial_and_predicted_completion_do_not_mark_done(self):
        report = speech.interpret("Transport is 60% done", CONTEXT)
        self.assertEqual((report["intent"], report["progress"]), ("progress", 60))
        eta = speech.interpret("Transport done by 18:10", CONTEXT)
        self.assertEqual((eta["intent"], eta["eta"]), ("eta", "18:10"))
        self.assertEqual(speech.interpret("Transport 100%", CONTEXT)["intent"], "clarify")
        self.assertEqual(speech.interpret("Transport is 100% done", CONTEXT)["intent"], "complete")
        self.assertEqual(speech.interpret("Transport is -10% done", CONTEXT)["intent"], "clarify")

    def test_completion_plus_next_question_waits_for_confirmation(self):
        for text in ("Ye kaam ho gaya, agla kya hai?", "Transport completed. What's next?"):
            with self.subTest(text=text):
                result = speech.interpret(text, CONTEXT)
                self.assertEqual((result["intent"], result["task_id"], result["question"]),
                                 ("complete", 7, "What is next?"))
        for text in ("Transport not done, what's next?", "If transport is done, what's next?"):
            with self.subTest(text=text):
                result = speech.interpret(text, CONTEXT)
                self.assertEqual(result["intent"], "ask")

    def test_assignment_resolves_task_and_assignee_from_scope(self):
        result = speech.interpret("Assign portraits to Neha Singh by 6:00 PM", {**CONTEXT, "role": "manager"})
        self.assertEqual((result["intent"], result["task_id"], result["assignee"], result["eta"]),
                         ("assign", 8, "lead", "18:00"))

    def test_recovery_and_client_request_are_distinct_intents(self):
        result = speech.interpret("What if portraits take 5 minutes?", {**CONTEXT, "role": "manager"})
        self.assertEqual((result["intent"], result["task_id"], result["duration_minutes"]), ("what_if", 8, 5))
        result = speech.interpret("Please share the latest estimate", {**CONTEXT, "role": "client"})
        self.assertEqual(result["intent"], "client_request")
        result = speech.interpret("Could you change the flowers?", {**CONTEXT, "role": "client"})
        self.assertEqual(result["intent"], "client_request")
        result = speech.interpret("When did the flowers change?", {**CONTEXT, "role": "client"})
        self.assertEqual(result["intent"], "ask")

    def test_task_ambiguity_is_not_resolved_using_selected_task(self):
        result = speech.interpret("Report transport and portraits as blocked", CONTEXT)
        self.assertEqual(result["intent"], "clarify")
        self.assertIsNone(result["task_id"])

    def test_returns_resolve_a_unique_visible_asset(self):
        context = {**CONTEXT, "assets": [{"id": 3, "name": "Camera tripod"}]}
        for line in ("Return the camera tripod", "returned tripod"):
            with self.subTest(line=line):
                result = speech.interpret(line, context)
                self.assertEqual((result["intent"], result["asset_id"]), ("asset_return", 3))
                self.assertIsNone(result["task_id"])
        result = speech.interpret("Return the camera tripod", CONTEXT)
        self.assertEqual(result["intent"], "clarify")
        self.assertIsNone(result["asset_id"])

    def test_asset_ambiguity_negation_and_budget_queries_make_no_return_proposal(self):
        context = {**CONTEXT, "assets": [{"id": 3, "name": "Camera tripod"},
                                        {"id": 4, "name": "Lighting tripod"}]}
        for line in ("Return tripod", "I haven't returned the camera tripod"):
            with self.subTest(line=line):
                self.assertEqual(speech.interpret(line, context)["intent"], "clarify")
        self.assertEqual(speech.interpret("Show the budget", context)["intent"], "ask")


class ModelIntentTests(unittest.TestCase):
    @patch.dict("os.environ", {"TEXT_PROVIDER": "openai", "OPENAI_API_KEY": "test"}, clear=True)
    @patch("operations.speech._post")
    def test_model_outputs_are_validated_against_scope(self, post):
        post.return_value = {"choices": [{"message": {"content": json.dumps({
            "intent": "eta", "task_id": 100, "eta": "18:10",
        })}}]}
        result = speech.interpret("Transport ETA 18:10", CONTEXT)
        self.assertEqual(result["intent"], "clarify")
        self.assertIsNone(result["task_id"])
        format_spec = post.call_args.args[1]["response_format"]
        self.assertEqual(format_spec["type"], "json_schema")
        self.assertEqual(format_spec["json_schema"]["schema"]["properties"]["task_id"]["type"], ["integer", "null"])

    @patch.dict("os.environ", {"TEXT_PROVIDER": "gemini", "GEMINI_API_KEY": "test"}, clear=True)
    @patch("operations.speech._post")
    def test_model_result_cannot_confirm_estimated_completion(self, post):
        post.return_value = {"candidates": [{"content": {"parts": [{"text": json.dumps({
            "intent": "complete", "task_id": 7,
        })}]}}]}
        result = speech.interpret("Transport will finish by 18:10", CONTEXT)
        self.assertEqual((result["intent"], result["eta"]), ("eta", "18:10"))
        config = post.call_args.args[1]["generationConfig"]
        self.assertEqual(config["responseMimeType"], "application/json")
        self.assertIn("intent", config["responseJsonSchema"]["required"])

    @patch.dict("os.environ", {"SARVAM_API_KEY": "test"}, clear=True)
    @patch("operations.speech._post", side_effect=speech.SpeechError("Temporarily unavailable"))
    def test_text_model_failure_falls_back_to_rules(self, post):
        result = speech.interpret("Transport is in progress", CONTEXT)
        self.assertEqual((result["intent"], result["task_id"]), ("progress", 7))

    @patch.dict("os.environ", {"SARVAM_API_KEY": "test"}, clear=True)
    @patch("operations.speech._post")
    def test_client_note_is_kept_separate_from_model_english(self, post):
        post.return_value = {"choices": [{"message": {"content": json.dumps({
            "intent": "client_request", "note": "Swap the flowers", "english": "Swap the flowers.",
        })}}]}
        result = speech.interpret("फूल बदल दीजिए।", {**CONTEXT, "role": "client"})
        self.assertEqual((result["intent"], result["note"], result["english"]),
                         ("client_request", "फूल बदल दीजिए।", "Swap the flowers."))
