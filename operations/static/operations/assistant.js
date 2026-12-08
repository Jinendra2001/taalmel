export class VoiceAssistant {
    constructor({ panel, greeting, play, stopAudio, listen, cancelMic, sendNow, availability, onChange }) {
        this.panel = panel;
        this.state = panel.querySelector("#assistant-state");
        this.transcript = panel.querySelector("#assistant-transcript");
        this.microphone = panel.querySelector("#assistant-mic");
        this.sound = panel.querySelector("#assistant-sound");
        this.done = panel.querySelector("#assistant-done");
        this.wait = panel.querySelector("#assistant-silence");
        this.greeting = greeting;
        this.play = play;
        this.stopAudio = stopAudio;
        this.listen = listen;
        this.cancelMic = cancelMic;
        this.availability = availability;
        this.onChange = onChange;
        this.current = null;

        panel.querySelector("#assistant-stop").addEventListener("click", () => this.stop());
        this.microphone.addEventListener("click", () => this.toggleMicrophone());
        this.sound.addEventListener("click", () => this.toggleSound());
        this.done.addEventListener("click", sendNow);
    }

    isCurrent(session) {
        return Boolean(session && this.current === session);
    }

    start(greeting = this.greeting, { textMode = false } = {}) {
        if (this.current) return this.panel.querySelector("h2").focus();
        const session = { topic: "", stage: "greeting", micMuted: textMode, soundMuted: false, speechVersion: 0 };
        this.current = session;
        this.transcript.replaceChildren();
        this.panel.hidden = false;
        this.addMessage("Assistant", greeting.text);
        if (textMode) {
            this.setState("ready", this.availability() || "Type your message, or tap Listen now to talk.");
            this.onChange();
            return;
        }
        this.setState("greeting", "Playing the greeting…");
        this.onChange();
        this.panel.querySelector("h2").focus();
        // Keep the first play() in the button's activation when possible.
        void this.say(session, greeting);
    }

    stop() {
        if (!this.current) return;
        this.current = null;
        this.cancelMic();
        this.stopAudio();
        this.transcript.replaceChildren();
        this.panel.hidden = true;
        this.onChange();
    }

    setState(stage, message) {
        if (!this.current) return;
        this.current.stage = stage;
        this.state.dataset.state = stage;
        this.state.textContent = message;
        this.microphone.textContent = this.current.micMuted || stage === "ready" ? "Listen now" : "Mute mic";
        this.sound.textContent = this.current.soundMuted ? "Unmute audio" : "Mute audio";
        this.done.hidden = stage !== "listening";
    }

    addMessage(speaker, text) {
        if (!text) return;
        const row = document.createElement("li");
        const label = document.createElement("span");
        const message = document.createElement("p");
        row.dataset.speaker = speaker === "You" ? "you" : "assistant";
        label.textContent = speaker;
        message.textContent = text;
        row.append(label, message);
        this.transcript.append(row);
        while (this.transcript.children.length > 10) this.transcript.firstElementChild.remove();
        this.transcript.scrollTop = this.transcript.scrollHeight;
    }

    pauseMicrophone(message = "Microphone muted. Type below or turn it back on.") {
        if (!this.current) return;
        this.current.micMuted = true;
        this.cancelMic();
        if (["listening", "ready"].includes(this.current.stage)) this.setState("ready", message);
        else this.microphone.textContent = "Listen now";
    }

    toggleMicrophone() {
        const session = this.current;
        if (!session) return;
        if (session.micMuted || session.stage === "ready") {
            session.micMuted = false;
            if (session.stage === "ready") this.next(session);
            else this.microphone.textContent = "Mute mic";
        } else this.pauseMicrophone();
    }

    toggleSound() {
        const session = this.current;
        if (!session) return;
        session.soundMuted = !session.soundMuted;
        this.sound.textContent = session.soundMuted ? "Unmute audio" : "Mute audio";
        if (session.soundMuted) this.stopAudio();
    }

    next(session) {
        if (!this.isCurrent(session)) return;
        const unavailable = this.availability();
        if (unavailable || session.micMuted) {
            this.setState("ready", unavailable || "Microphone muted. Type below or turn it back on.");
            return;
        }
        this.setState("listening", "Listening. Speak, then pause.");
        this.listen(session, Number(this.wait.value));
    }

    async say(session, reply, { review = false, player } = {}) {
        const greeting = this.current?.stage === "greeting";
        if (!this.isCurrent(session)) return;
        const version = ++session.speechVersion;
        if (!greeting) {
            this.setState(review ? "review" : "speaking", review ? "Review the draft before saving." : "Speaking…");
        }
        if (reply?.text && !session.soundMuted) {
            await this.play(reply, player, {
                onBlocked: () => {
                    if (!this.isCurrent(session) || review) return;
                    this.setState("speaking", "Press Play below to hear this, then the microphone will listen.");
                },
            });
        }
        if (!this.isCurrent(session) || version !== session.speechVersion || review) return;
        this.next(session);
    }

    processing(session) {
        if (!this.isCurrent(session)) return;
        session.speechVersion += 1;
        this.setState("processing", "Thinking…");
    }

    delivered(session, { heard, topic, reply, review, player }) {
        if (!this.isCurrent(session)) return;
        if (topic) session.topic = topic;
        this.addMessage("You", heard);
        this.addMessage("Assistant", reply?.text);
        void this.say(session, reply, { review, player });
    }

    confirmed(session, reply) {
        if (!this.isCurrent(session)) return;
        this.addMessage("Assistant", reply?.text);
        void this.say(session, reply);
    }

    reviewClosed() {
        if (this.current?.stage === "review") this.next(this.current);
    }

    captureError(session, message) {
        if (!this.isCurrent(session)) return;
        this.setState("ready", message);
    }
}
