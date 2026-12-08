"""Grounded, conversational replies and allowed workspace navigation."""

from . import driver_checkins, insights, services, speech


Role = services.Role
STAFF = {Role.MANAGER, Role.OWNER}
TOPICS = {"overview", "arrival", "check_in", "bottleneck", "progress", "timetable", "waits", "scenario",
          "requests", "next_task", "budget", "milestone", "health", "driver_checkin"}
OVERVIEW = ("what's going on", "what is going on", "what's happening", "what is happening", "give me an update",
            "what's the update", "how are things going", "what's the status", "current status", "event update",
            "क्या हो रहा है", "क्या चल रहा है", "कैसा चल रहा है", "क्या अपडेट है", "अभी क्या हाल है",
            "how is the event going", "how is everything going", "how's the event going",
            "kya ho raha hai", "kya chal raha hai", "kaisa chal raha hai", "kya update hai", "কী চলছে", "কী হচ্ছে")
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
MEANING = ("what does that mean", "what does this mean", "what does it mean", "what's that mean", "what is a check in",
           "iska kya matlab", "iska matlab", "इसका क्या मतलब", "मतलब क्या", "এর মানে কী")
CLIENT_HEALTH = (
    "going well", "doing well", "going fine", "going all right", "going alright",
    "everything all right", "everything alright", "everything okay", "everything ok", "all okay", "all good",
    "proceeding smoothly", "any delays", "is it late",
    "running late", "behind schedule", "on schedule", "on track", "on time", "why the delay",
    "what is holding", "what's holding", "what is slowing", "holding things up", "still delayed", "still late",
    "event health", "not going well", "problems at the event",
    "sab theek", "sab thik", "sab kuch theek", "sab sahi", "koi dikkat", "kuch problem", "time pe", "koi delay",
    "सब ठीक", "सब सही", "कोई दिक्कत", "समय पर", "देर क्यों", "সব ঠিক", "দেরি কেন",
)
BUDGET_WORDS = ("budget", "spent", "spending", "what did we pay", "money left", "cost breakdown",
                "total cost", "बजट", "खर्च", "kitna kharch", "বাজেট")
ASSIGNED_PROGRESS = (
    "how much work do i have left", "how many tasks do i have left", "what work do i have left", "what do i have left",
    "what tasks do i have left", "how much work is left", "how many tasks are left", "what work is left",
    "show my progress", "how am i doing", "how much have i finished",
    "कितना काम बाकी", "कितने काम बाकी", "मेरे कितने काम बाकी", "मेरा कितना काम बाकी", "अभी कितना काम बाकी",
    "मेरे कितने काम पूरे", "मेरी प्रगति", "kitna kaam baaki", "kitna kaam baki", "kitne kaam baaki",
    "kitne kaam baki", "কত কাজ বাকি", "আমার অগ্রগতি",
)
NEXT_TASK_WORDS = (
    "what should i do next", "what do i do next", "what is next", "what's next", "show my next task",
    "अगला काम क्या", "अब क्या करूं", "अब क्या करूँ", "अगला क्या", "आगे क्या है",
    "ab kya karu", "ab kya karoon", "agla kya", "aage kya hai", "আমার পরের কাজ", "এরপর কী",
)
REPORT_WORDS = {
    "scenario": ("what if", "go faster", "do it faster", "make it faster", "speed up", "save time",
                 "finish faster", "finish earlier", "recover time", "if portraits", "if we cut", "जल्दी", "jaldi", "अगर हम"),
    "bottleneck": ("bottleneck", "what is holding", "what's holding", "who is behind", "who's behind",
                   "what is blocked", "what's blocked", "lagging", "why the delay", "why is it late",
                   "what is slowing", "what's slowing", "where is the delay", "where are we losing time",
                   "where we're losing time", "where is time being lost", "running behind",
                   "behind schedule", "अटका", "अटकी", "कौन पीछे", "देरी क्यों", "delay kahan"),
    "timetable": ("timetable", "timeline", "schedule", "when will", "when does", "what time", "are we on time",
                  "समय सारणी", "टाइमलाइन", "शेड्यूल"),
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


def _published_overview(release, language, *, include_check_in=True):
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
    check_in = release["next_check_in"] if include_check_in else None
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
    return services.next_task_answer(current, language)


def _assigned_progress(current, language):
    tasks = [task for task in current["tasks"] if not (task["is_milestone"] and task["duration"] == 0)]
    if not tasks:
        return services.next_task_answer(current, language)
    count = len(tasks)
    done = sum(task["status"] == "DONE" for task in tasks)
    left = count - done
    unit = "task" if left == 1 else "tasks"
    verb = "है" if left == 1 else "हैं"
    return {
        "en-IN": f"{left} {unit} left. You've completed {done} out of {count}.",
        "hi-IN": f"{left} काम बाकी {verb}। कुल {count} में से {done} पूरे हैं।",
        "hi-en": f"{left} {unit} बाकी {verb}। कुल {count} में से {done} पूरे हैं।",
        "bn-IN": f"দেওয়া {count}টি কাজের মধ্যে {done}টি শেষ হয়েছে। বাকি {left}টি।",
    }[language]


def _result(answer, topic, *, view=None, task_id=None, report=None):
    metadata = {"topic": topic}
    if view:
        metadata.update(view=view, ask=False)
    result = {"answer": answer, "assistant": metadata}
    if task_id:
        result["_task_id"] = task_id
    if report:
        has_visual_data = any(report.get(key) for key in ("rows", "series", "facts", "requests", "scenario"))
        metadata["display"] = "report" if has_visual_data else "speech"
        result["insight"] = report
    return result


def _client_answer(user, current, text, normal, language, remembered, follow_up, local_only):
    release = current["client_release"]
    if driver_checkins.is_client_request(text) or speech._contains(normal, *EXPLICIT_REQUEST):
        return None
    driver_question = text
    if remembered == "driver_checkin" and (follow_up or speech._contains(
        normal, "did they get back", "did they reply", "heard back", "jawab aaya", "जवाब आया",
    )):
        driver_question = "Driver check-in status"
    if driver_answer := driver_checkins.client_answer(current, driver_question, language):
        return driver_answer
    if speech._contains(normal, *MEANING):
        if remembered == "check_in" or speech.check_in_question(text):
            meaning = {
                "en-IN": "A check-in is when your planner expects to share the next update.",
                "hi-IN": "चेक-इन वह समय है जब आपके प्लानर अगली जानकारी देने की उम्मीद करते हैं।",
                "hi-en": "Check-in वह समय है जब आपके planner अगला update देने की उम्मीद करते हैं।",
                "bn-IN": "চেক-ইন হলো পরের খবর জানানোর জন্য আপনার পরিকল্পকের বলা সময়।",
            }
            return _result(meaning[language], "check_in")
        if remembered in {"milestone", "overview", "timetable", "health"} and release and release["time"]:
            meaning = {
                "en-IN": "That is the time your planner shared for the next milestone. You can use it to plan your arrival.",
                "hi-IN": "यह अगले मुख्य पड़ाव के लिए आपके प्लानर की बताई हुई जानकारी है।",
                "hi-en": "यह अगले milestone के लिए आपके planner का shared update है।",
                "bn-IN": "এটি পরের গুরুত্বপূর্ণ মুহূর্তের জন্য আপনার পরিকল্পকের দেওয়া খবর।",
            }
            return _result(meaning[language], "milestone")
    if speech.check_in_question(text) or (follow_up and remembered in {"check_in", "overview", "health"}):
        return _result(speech.check_in_reply((release or {}).get("next_check_in"), language), "check_in")
    if speech._contains(normal, *CLIENT_HEALTH):
        status = {
            "en-IN": "Your planner hasn’t published an overall event status yet.",
            "hi-IN": "आपके प्लानर ने पूरे इवेंट की स्थिति अभी साझा नहीं की है।",
            "hi-en": "आपके planner ने पूरे event का status अभी share नहीं किया है।",
            "bn-IN": "আপনার পরিকল্পক এখনও পুরো অনুষ্ঠানের অবস্থা জানাননি।",
        }
        latest = f" {_published_overview(release, language)}" if release else ""
        return _result(status[language] + latest, "health")
    if speech._contains(normal, "my requests", "request status", "my request", "मेरे अनुरोध", "আমার অনুরোধ"):
        report = insights.answer_insights(user, current["event"]["id"], text, local_only=local_only, report_hint="requests")
        return _result(report["answer"], "requests", report=report["insight"])
    if speech._contains(normal, "timetable", "timeline", "published schedule", "समय सारणी", "टाइमलाइन", "সময়সূচি"):
        report = insights.answer_insights(user, current["event"]["id"], text, local_only=local_only, report_hint="timetable")
        return _result(report["answer"], "timetable", report=report["insight"])
    if speech._contains(normal, *OVERVIEW, "latest update", "latest approved update", "published update", "event status"):
        answer = _published_overview(release, language)
        if release and release["note"] and speech._contains(normal, "latest approved update", "published update"):
            answer += f" {release['note']}"
        return _result(answer, "overview")
    milestone = (release or {}).get("title", "")
    if (speech._contains(normal, "milestone", "when is the entrance", "what time is the entrance", "entrance kab")
            or (milestone and speech._contains(normal, milestone) and _read_query(text, normal))
            or (follow_up and remembered == "milestone")):
        return _result(_published_overview(release, language, include_check_in=False), "milestone")
    unavailable = {
        "en-IN": "I don’t have an approved answer to that. I can share the latest planner update, the next check-in, or your requests.",
        "hi-IN": "इस सवाल की पुष्टि वाली जानकारी मेरे पास नहीं है। मैं प्लानर का ताज़ा अपडेट, अगली जानकारी का समय या आपके अनुरोध बता सकता हूँ।",
        "hi-en": "इस सवाल का approved जवाब मेरे पास नहीं है। मैं latest planner update, अगला check-in या आपके requests बता सकता हूँ।",
        "bn-IN": "এই প্রশ্নের অনুমোদিত উত্তর আমার কাছে নেই। আমি পরিকল্পকের শেষ খবর, পরের চেক-ইন বা আপনার অনুরোধ জানাতে পারি।",
    }
    return _result(unavailable[language], remembered or "overview")


def _budget(current):
    budget = current["budget"]
    approved, committed, paid, remaining = (
        budget[key] for key in ("approved_total", "committed", "paid", "remaining")
    )
    if remaining < 0:
        available = f"Commitments are ₹{-remaining:,} over the approved budget."
    else:
        available = f"That leaves ₹{remaining:,} of the approved ₹{approved:,} budget."
    answer = f"₹{committed:,} is committed, including ₹{paid:,} marked paid. {available}"
    facts = [
        {"label": label, "value": f"₹{amount:,}"}
        for label, amount in (
            ("Approved budget", approved), ("Committed", committed), ("Paid", paid), ("Remaining", remaining),
        )
    ]
    event = current["event"]
    report = {
        "view": "summary", "title": "Recorded budget", "mode": "rules", "facts": facts,
        "event_clock": event["clock"], "event_revision": event["revision"],
    }
    if 0 <= paid <= committed <= approved:
        report["budget_split"] = {
            "approved": approved, "committed": committed, "paid": paid,
            "committed_unpaid": committed - paid, "uncommitted": remaining,
        }
    return _result(answer, "budget", report=report)


def _read_query(text, normal):
    return (
        text.endswith("?") or normal in REPORT_WORDS or normal.split(" ", 1)[0] in {
            "what", "when", "where", "who", "how", "why", "which", "show", "tell", "give", "is", "are", "can", "could",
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
        return _client_answer(user, current, text, normal, language, remembered, follow_up, local_only)

    arrival_text = "When will the car arrive?" if follow_up and remembered == "arrival" else text
    if task_id := speech.arrival_task(arrival_text, current["tasks"]):
        task = next(task for task in current["tasks"] if task["id"] == task_id)
        return _result(speech.arrival_reply(task, language, services.remaining_minutes(current, task)),
                       "arrival", task_id=task_id)

    if role in STAFF and (_read_query(text, normal) or follow_up):
        if speech._contains(normal, *BUDGET_WORDS) or (follow_up and remembered == "budget"):
            return _budget(current)
        # Read-only report hints select an approved report and retain task/team names from the utterance.
        report_topic = next((name for name, phrases in REPORT_WORDS.items() if speech._contains(normal, *phrases)), None)
        if not report_topic and follow_up and remembered in REPORT_WORDS:
            report_topic = remembered
        if report_topic:
            report = insights.answer_insights(user, current["event"]["id"], text,
                                              local_only=local_only, report_hint=report_topic)
            return _result(report["answer"], report_topic, report=report["insight"])
        if not local_only and not speech._contains(normal, *OVERVIEW, "asset", "rental", "rentals", "margin", "profit"):
            if speech.provider_status()["text"] != "rules":
                report = insights.answer_insights(user, current["event"]["id"], text)
                if report["insight"]["report"] in REPORT_WORDS:
                    return _result(report["answer"], report["insight"]["report"], report=report["insight"])

    if role in {Role.WORKER, Role.LEAD} and (
        normal in {"my progress", "team progress"} or speech._contains(normal, *ASSIGNED_PROGRESS)
    ):
        return _result(_assigned_progress(current, language), "progress")
    if speech._contains(normal, *OVERVIEW) or (follow_up and remembered == "overview"):
        return _result(_overview(current, language), "overview")
    if role in {Role.WORKER, Role.LEAD} and speech._contains(normal, *NEXT_TASK_WORDS):
        if not speech._completion_next(text, {"role": role}):
            return _result(services.next_task_answer(current, language), "next_task")
    return None
