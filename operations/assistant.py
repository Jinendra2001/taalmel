"""Grounded, conversational replies and allowed workspace navigation."""

from . import insights, services, speech


Role = services.Role
STAFF = {Role.MANAGER, Role.OWNER}
TOPICS = {"overview", "arrival", "check_in", "bottleneck", "progress", "timetable", "waits", "scenario",
          "requests", "next_task"}
OVERVIEW = ("what's going on", "what is going on", "what's happening", "what is happening", "give me an update",
            "what's the update", "how are things going", "what's the status", "current status", "event update",
            "क्या हो रहा है", "क्या चल रहा है", "कैसा चल रहा है", "क्या अपडेट है", "अभी क्या हाल है",
            "kya ho raha hai", "kya chal raha hai", "kya update hai", "কী চলছে", "কী হচ্ছে")
DETAILS = ("show me the details", "show me details", "show me all the details", "show the details", "show details",
           "open the details", "open details",
           "show me more", "see the details", "show me analytics", "open analytics", "show analytics",
           "डिटेल्स दिखाओ", "डिटेल दिखाओ", "डिटेल्स दिखाइए", "पूरी जानकारी दिखाओ", "पूरी जानकारी दिखाइए",
           "details दिखाओ", "details दिखाइए", "details दिखा दो", "डिटेल दिखा दो",
           "details dikhao", "details dikha do", "details khol", "details kholo",
           "analytics दिखाओ", "analytics खोलो", "বিস্তারিত দেখাও", "বিস্তারিত দেখান")
REQUEST_SCREEN = ("show my requests", "show me my requests", "open requests", "show requests",
                  "मेरे अनुरोध दिखाओ", "मेरी requests दिखाओ", "requests dikhao")
FOLLOW_UP = ("and when", "how much longer", "and how long", "still waiting", "and then", "what about that",
             "when exactly", "और कब", "और कितना", "और कितनी देर", "और तब", "phir kab", "aur kitna",
             "और कितना time", "আর কতক্ষণ")
EXPLICIT_REQUEST = ("please change", "please move", "can you change", "can we change", "could you change",
                    "could we change", "can you move", "could you move", "बदल दीजिए")
REPORT_WORDS = {
    "scenario": ("what if", "go faster", "do it faster", "make it faster", "speed up", "save time",
                 "जल्दी", "jaldi", "अगर हम"),
    "bottleneck": ("bottleneck", "what is holding", "what's holding", "who is behind", "who's behind",
                   "what is blocked", "what's blocked", "lagging", "why the delay", "why is it late",
                   "अटका", "अटकी", "कौन पीछे", "देरी क्यों"),
    "timetable": ("timetable", "timeline", "schedule", "समय सारणी", "टाइमलाइन", "शेड्यूल"),
    "waits": ("handoff", "waiting", "effectiveness", "efficiency", "इंतज़ार", "इंतजार", "कितना इंतज़ार"),
    "progress": ("progress", "how much work", "what's left", "work is left", "प्रगति", "काम बाकी", "कितना काम"),
}


def conversation_settings(data, member):
    enabled = data.get("assistant")
    if enabled is not True and enabled != "1":
        return None
    role = data.get("assistant_role")
    if role and role != member.role:
        raise services.DomainError("Your role changed. Start the voice session again.", 409)
    context = data.get("assistant_context")
    return context if isinstance(context, str) and context in TOPICS else ""


def _navigation(role, normal):
    if role in {Role.CLIENT, Role.MANAGER} and speech._contains(normal, *REQUEST_SCREEN):
        return "requests", {
            "en-IN": "I opened Requests. You can see the messages and replies there.",
            "hi-IN": "मैंने अनुरोध खोल दिए हैं। यहाँ संदेश और जवाब देख सकते हैं।",
            "hi-en": "Requests खोल दी हैं। यहाँ messages और replies देख सकते हैं।",
            "bn-IN": "অনুরোধগুলি খুলে দিয়েছি। এখানে বার্তা ও উত্তর দেখতে পাবেন।",
        }
    if not speech._contains(normal, *DETAILS):
        return None
    if role == Role.CLIENT:
        return "analytics", {
            "en-IN": "I opened Event insights. You can see the latest update your planner shared.",
            "hi-IN": "मैंने इवेंट की जानकारी खोल दी है। यहाँ प्लानर का प्रकाशित अपडेट दिखेगा।",
            "hi-en": "Event insights खोल दिए हैं। यहाँ आपके planner का latest update मिलेगा।",
            "bn-IN": "ইভেন্টের তথ্য খুলে দিয়েছি। এখানে আপনার পরিকল্পকের প্রকাশিত খবর পাবেন।",
        }
    if role in STAFF:
        return "analytics", {
            "en-IN": "I opened Analytics. You can see progress, the timetable, and what's holding up the event.",
            "hi-IN": "मैंने विश्लेषण खोल दिया है। यहाँ प्रगति, समय-सारणी और अटका हुआ काम देख सकते हैं।",
            "hi-en": "Analytics खोल दिया है। यहाँ progress, timetable और bottleneck देख सकते हैं।",
            "bn-IN": "বিশ্লেষণ খুলে দিয়েছি। এখানে অগ্রগতি, সময়সূচি ও আটকে থাকা কাজ দেখা যাবে।",
        }
    return "overview", {
        "en-IN": "I opened your task board. Your assignments and their status are here.",
        "hi-IN": "मैंने आपका काम का बोर्ड खोल दिया है। यहाँ अपने काम और उनकी स्थिति देख सकते हैं।",
        "hi-en": "आपका task board खोल दिया है। यहाँ आपके काम और उनका status है।",
        "bn-IN": "আপনার কাজের বোর্ড খুলে দিয়েছি। এখানে কাজ ও তার অবস্থা দেখা যাবে।",
    }


def _published_overview(release, language):
    if release is None:
        return {
            "en-IN": "Your planner hasn't shared an event update yet.",
            "hi-IN": "आपके प्लानर ने अभी तक इवेंट का कोई अपडेट साझा नहीं किया है।",
            "hi-en": "आपके planner ने अभी तक कोई event update शेयर नहीं किया है।",
            "bn-IN": "আপনার পরিকল্পক এখনও ইভেন্টের কোনও খবর প্রকাশ করেননি।",
        }[language]
    title, when = release["title"], release["time"]
    if when:
        first = {
            "en-IN": f"Your planner's latest update puts {title} at {when} IST.",
            "hi-IN": f"आपके प्लानर की ताज़ा जानकारी के मुताबिक, {title} का समय {when} बजे है।",
            "hi-en": f"आपके planner के latest update के मुताबिक, {title} {when} बजे है।",
            "bn-IN": f"আপনার পরিকল্পকের সর্বশেষ খবর অনুযায়ী, {title} হবে {when} টায়।",
        }[language]
    else:
        first = {
            "en-IN": f"Your planner shared an update for {title}, and hasn't published a time yet.",
            "hi-IN": f"आपके प्लानर ने {title} का अपडेट दिया है। समय अभी साझा नहीं किया है।",
            "hi-en": f"आपके planner ने {title} का update शेयर किया है। अभी time तय करके शेयर नहीं हुआ है।",
            "bn-IN": f"আপনার পরিকল্পক {title} নিয়ে খবর দিয়েছেন। সময় এখনও প্রকাশিত হয়নি।",
        }[language]
    check_in = release["next_check_in"]
    return f"{first} {speech.check_in_reply(check_in, language)}" if check_in else first


def _overview(current, language):
    role = current["role"]
    if role == Role.CLIENT:
        return _published_overview(current["client_release"], language)
    if role in STAFF:
        tasks = [task for task in current["tasks"] if not (task["is_milestone"] and task["duration"] == 0)]
        done = sum(task["status"] == "DONE" for task in tasks)
        forecast = current["forecast"]
        finish = forecast["forecast"]
        if language in {"hi-IN", "hi-en"}:
            timing = (f"{forecast['title']} का मौजूदा अनुमान {finish} बजे है।" if finish else
                      "अगले मुख्य पड़ाव का भरोसेमंद समय अभी नहीं है।")
            return f"{len(tasks)} में से {done} काम पूरे हैं। {timing}"
        timing = (f"{forecast['title']} is currently expected at {finish} IST." if finish else
                  "I don't have a reliable forecast for the next milestone yet.")
        return f"{done} of {len(tasks)} work tasks are complete. {timing}"
    tasks = [task for task in current["tasks"] if task["status"] != "DONE"]
    active = next((task for task in tasks if task["status"] == "IN_PROGRESS"), None)
    if active:
        title, finish = active["title"], active["forecast_finish"]
        if language in {"hi-IN", "hi-en"}:
            timing = f"पूरा होने का अनुमान {finish} बजे है।" if finish else "पूरा होने का समय अभी नहीं है।"
            return f"{title} पर काम चल रहा है। {timing}"
        timing = f"It's currently expected to finish at {finish} IST." if finish else "There's no reliable finish time yet."
        return f"{title} is in progress. {timing}"
    return services.next_task_answer(current)


def _result(answer, topic, *, view=None, task_id=None, report=None):
    metadata = {"topic": topic}
    if view:
        metadata.update(view=view, ask=False)
    result = {"answer": answer, "assistant": metadata}
    if task_id:
        result["_task_id"] = task_id
    if report:
        result["insight"] = report
    return result


def _read_query(text, normal):
    return (
        text.endswith("?") or normal in REPORT_WORDS or normal.split(" ", 1)[0] in {
            "what", "when", "who", "how", "why", "which", "show", "tell", "give", "is", "are", "can", "could",
            "kitna", "kitni", "kab", "kaun", "क्या", "कौन", "कितना", "कितनी", "कब", "क्यों", "अगर",
        } or speech._contains(normal, "show me", "tell me", "दिखाओ", "दिखाइए", "बताओ", "बताइए", "dikhao", "batao")
    )


def answer(user, current, text, language, remembered, *, local_only=False):
    """Answer only when recognized. Otherwise the usual review-before-write flow takes over."""
    role = current["role"]
    normal = speech._normalise(text)
    if nav := _navigation(role, normal):
        view, phrases = nav
        return _result(phrases[language], remembered or ("requests" if view == "requests" else "overview"), view=view)
    if normal in {"thank you", "thanks", "okay thanks", "thanks a lot", "धन्यवाद", "शुक्रिया", "shukriya", "धन्यबाद", "ধন্যবাদ"}:
        phrase = {"en-IN": "You're welcome.", "hi-IN": "ज़रूर।", "hi-en": "ज़रूर।", "bn-IN": "অবশ্যই।"}
        return _result(phrase[language], remembered or "overview")

    follow_up = speech._contains(normal, *FOLLOW_UP)
    if role == Role.CLIENT:
        release = current["client_release"]
        if speech.check_in_question(text) or (follow_up and remembered in {"check_in", "overview"}):
            return _result(speech.check_in_reply((release or {}).get("next_check_in"), language), "check_in")
        if speech._contains(normal, "my requests", "request status", "my request", "मेरे अनुरोध", "আমার অনুরোধ"):
            report = insights.answer_insights(user, current["event"]["id"], text, local_only=local_only, report_hint="requests")
            return _result(report["answer"], "requests")
        if speech._contains(normal, *EXPLICIT_REQUEST):
            return None
        return _result(_published_overview(release, language), "overview")

    arrival_text = "When will the car arrive?" if follow_up and remembered == "arrival" else text
    if task_id := speech.arrival_task(arrival_text, current["tasks"]):
        task = next(task for task in current["tasks"] if task["id"] == task_id)
        return _result(speech.arrival_reply(task, language, services.remaining_minutes(current, task)),
                       "arrival", task_id=task_id)

    if role in STAFF and (_read_query(text, normal) or follow_up):
        # Read-only report hints select an approved report and retain task/team names from the utterance.
        report_topic = next((name for name, phrases in REPORT_WORDS.items() if speech._contains(normal, *phrases)), None)
        if not report_topic and follow_up and remembered in REPORT_WORDS:
            report_topic = remembered
        if report_topic:
            report = insights.answer_insights(user, current["event"]["id"], text,
                                              local_only=local_only, report_hint=report_topic)
            return _result(report["answer"], report_topic, report=report["insight"])

    if speech._contains(normal, *OVERVIEW) or (follow_up and remembered == "overview"):
        return _result(_overview(current, language), "overview")
    if role in {Role.WORKER, Role.LEAD} and speech._contains(normal, "what should i do next", "what is next",
                                                            "what's next", "अगला काम क्या", "अब क्या करूं", "agla kya"):
        interpreted = speech.interpret(text, {"role": role, "tasks": current["tasks"], "language": language}, local_only=True)
        if interpreted["intent"] == "ask":
            return _result(services.next_task_answer(current), "next_task")
    return None
