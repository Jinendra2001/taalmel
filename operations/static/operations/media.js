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

    async start() {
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
            run.timeout = window.setTimeout(() => this.stop(), 20_000);
        } catch (error) {
            const wasCancelled = run.cancelled;
            this.cleanup(run);
            if (!wasCancelled) this.onError(microphoneError(error));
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
