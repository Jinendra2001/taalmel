const MIME_CANDIDATES = [
    "audio/webm;codecs=opus",
    "audio/mp4;codecs=mp4a.40.2",
    "audio/mp4",
    "audio/ogg;codecs=opus",
    "audio/webm",
    "audio/ogg",
];
const AUDIO_EXTENSIONS = new Map([
    ["audio/webm", "webm"], ["video/webm", "webm"],
    ["audio/mp4", "m4a"], ["video/mp4", "mp4"], ["audio/m4a", "m4a"], ["audio/x-m4a", "m4a"],
    ["audio/ogg", "ogg"], ["application/ogg", "ogg"],
    ["audio/wav", "wav"], ["audio/wave", "wav"], ["audio/x-wav", "wav"],
    ["audio/aac", "aac"], ["audio/flac", "flac"], ["audio/mpeg", "mp3"],
]);

function fileExtension(mime) {
    return AUDIO_EXTENSIONS.get(mime?.split(";", 1)[0].trim().toLowerCase());
}

export function microphoneAvailability() {
    if (!window.isSecureContext) {
        return "Microphone access needs HTTPS or localhost. You can type below.";
    }
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
        return "Recording is unavailable in this browser. You can type below.";
    }
    return "";
}

export function microphoneError(error) {
    switch (error?.name) {
        case "NotAllowedError":
        case "PermissionDeniedError":
        case "SecurityError":
            return "Microphone access was blocked. Allow it in this site’s browser settings, then try again. You can also type below.";
        case "NotFoundError":
        case "DevicesNotFoundError":
            return "No microphone was found. Connect one or type your update below.";
        case "NotReadableError":
        case "TrackStartError":
        case "AbortError":
            return "The microphone is busy or unavailable. Close the other app using it, then retry or type below.";
        default:
            return "The browser couldn’t record this clip. Try again or type below.";
    }
}

function startRecorder(stream) {
    // A browser can advertise encoders that are unavailable on a particular device.
    for (const mimeType of MIME_CANDIDATES) {
        if (!MediaRecorder.isTypeSupported?.(mimeType)) continue;
        try {
            const recorder = new MediaRecorder(stream, { mimeType });
            recorder.start();
            return recorder;
        } catch (error) {
            if (error?.name !== "NotSupportedError") throw error;
        }
    }
    const recorder = new MediaRecorder(stream);
    recorder.start();
    return recorder;
}

export class BrowserRecorder {
    constructor({ onState, onClip, onError }) {
        this.onState = onState;
        this.onClip = onClip;
        this.onError = onError;
        this.current = null;
    }

    get state() {
        return this.current?.state ?? "idle";
    }

    async start({ silenceMs = 0, onSpeech, onNoSpeech, onManual } = {}) {
        if (this.current) return;
        const unavailable = microphoneAvailability();
        if (unavailable) {
            this.onError(unavailable);
            return;
        }
        const run = { state: "starting", chunks: [], cancelled: false };
        this.current = run;
        this.onState(run.state);
        try {
            run.stream = await navigator.mediaDevices.getUserMedia({
                audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
                video: false,
            });
            if (run.cancelled) {
                this.cleanup(run);
                return;
            }
            run.recorder = startRecorder(run.stream);
            run.recorder.addEventListener("dataavailable", event => {
                if (this.current === run && !run.cancelled && event.data.size > 0) run.chunks.push(event.data);
            });
            run.recorder.addEventListener("stop", () => this.finish(run), { once: true });
            run.recorder.addEventListener("error", event => {
                if (this.current !== run) return;
                this.cancel();
                this.onError(microphoneError(event.error));
            }, { once: true });
            run.state = "recording";
            this.onState(run.state);
            if (silenceMs) this.watchSilence(run, { silenceMs, onSpeech, onNoSpeech, onManual });
            run.timeout = window.setTimeout(() => {
                if (silenceMs && !run.heardSpeech) {
                    this.cancel();
                    onNoSpeech?.();
                } else this.stop();
            }, 20_000);
        } catch (error) {
            const wasCancelled = run.cancelled;
            this.cleanup(run);
            if (!wasCancelled) this.onError(microphoneError(error));
        }
    }

    watchSilence(run, { silenceMs, onSpeech, onNoSpeech, onManual }) {
        const AudioContext = window.AudioContext ?? window.webkitAudioContext;
        if (!AudioContext) {
            onManual?.();
            return;
        }
        try {
            const context = new AudioContext();
            run.analysis = context;
            const source = context.createMediaStreamSource(run.stream);
            const analyser = context.createAnalyser();
            analyser.fftSize = 1024;
            source.connect(analyser);
            const samples = new Uint8Array(analyser.fftSize);
            const started = performance.now();
            let noise = 0.004;
            let speechFrames = 0;
            let lastSpeech = started;
            const manual = () => {
                clearInterval(run.silenceMonitor);
                if (this.current === run && !run.cancelled) onManual?.();
            };
            run.silenceMonitor = window.setInterval(() => {
                if (this.current !== run || run.state !== "recording") return;
                const now = performance.now();
                if (context.state !== "running") {
                    if (now - started > 1000) manual();
                    return;
                }
                analyser.getByteTimeDomainData(samples);
                let energy = 0;
                for (const sample of samples) energy += ((sample - 128) / 128) ** 2;
                const volume = Math.sqrt(energy / samples.length);
                const threshold = Math.max(0.013, noise * 3);
                if (volume >= threshold) {
                    lastSpeech = now;
                    speechFrames += 1;
                    if (speechFrames >= 3 && !run.heardSpeech) {
                        run.heardSpeech = true;
                        onSpeech?.();
                    }
                } else {
                    speechFrames = 0;
                    noise = (noise * 0.96) + (volume * 0.04);
                }
                if (run.heardSpeech && now - lastSpeech >= silenceMs) this.stop();
                if (!run.heardSpeech && now - started >= 9000) {
                    this.cancel();
                    onNoSpeech?.();
                }
            }, 55);
            void context.resume().catch(manual);
        } catch {
            onManual?.();
        }
    }

    stop() {
        const run = this.current;
        if (!run || run.state !== "recording") return;
        run.state = "stopping";
        this.onState(run.state);
        clearTimeout(run.timeout);
        try {
            run.recorder.stop();
        } catch (error) {
            this.cleanup(run);
            this.onError(microphoneError(error));
        }
    }

    cancel() {
        const run = this.current;
        if (!run) return;
        run.cancelled = true;
        if (run.recorder?.state === "recording") {
            try { run.recorder.stop(); } catch { /* Tracks are stopped below. */ }
        }
        this.cleanup(run);
    }

    finish(run) {
        if (this.current !== run || run.cancelled) return;
        const wasStopped = run.state === "stopping";
        this.cleanup(run);
        if (!wasStopped) {
            this.onError("The microphone stopped during recording. Try again or type below.");
            return;
        }
        const mimeType = run.chunks[0]?.type || run.recorder.mimeType;
        if (run.chunks.length && !fileExtension(mimeType)) {
            this.onError("This browser recorded an unsupported audio format. You can type below.");
            return;
        }
        const blob = new Blob(run.chunks, { type: mimeType });
        if (blob.size < 400) {
            this.onError("The clip didn’t contain enough audio. Try a short sentence or type below.");
            return;
        }
        this.onClip(blob);
    }

    cleanup(run) {
        clearTimeout(run.timeout);
        clearInterval(run.silenceMonitor);
        if (run.analysis) void run.analysis.close().catch(() => {});
        run.stream?.getTracks().forEach(track => track.stop());
        if (this.current === run) {
            this.current = null;
            this.onState("idle");
        }
    }
}

export function clipFilename(blob) {
    const extension = fileExtension(blob.type) ?? "bin";
    return `update.${extension}`;
}
