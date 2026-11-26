import React, { useState, useEffect, useRef } from "react";
import { api, write } from "../../app/api";
const MAX = 5 * 1024 * 1024;
export default function AudioPanel({ record, onSave, hcpId, onPreview }) {
  const [consent, setConsent] = useState(false);
  const [file, set] = useState(null),
    [url, preview] = useState(""),
    [msg, info] = useState(""),
    [busy, loading] = useState(false),
    [active, recording] = useState(false),
    [words, text] = useState("");
  const recorder = useRef(null);
  const mounted = useRef(false);
  const microphoneRequest = useRef(false);
  const stopTimer = useRef(null);
  useEffect(() => {
    if (!file) {
      preview("");
      return;
    }
    const u = URL.createObjectURL(file);
    preview(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      clearTimeout(stopTimer.current);
      if (recorder.current) {
        recorder.current.onstop = null;
        recorder.current.stream.getTracks().forEach((t) => t.stop());
      }
    };
  }, []);
  async function mic() {
    try {
      if (active) {
        if (recorder.current.state === "recording") recorder.current.stop();
        return;
      }
      if (microphoneRequest.current) return;
      if (
        !navigator.mediaDevices?.getUserMedia ||
        typeof MediaRecorder === "undefined"
      ) {
        info(
          "Microphone recording requires a supported browser on localhost or HTTPS. You can choose an audio file.",
        );
        return;
      }
      microphoneRequest.current = true;
      info("");
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mounted.current) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      let r;
      try {
        r = new MediaRecorder(stream);
      } catch (e) {
        stream.getTracks().forEach((t) => t.stop());
        throw e;
      }
      const chunks = [];
      recorder.current = r;
      r.ondataavailable = (e) => chunks.push(e.data);
      r.onstop = async () => {
        clearTimeout(stopTimer.current);
        stream.getTracks().forEach((t) => t.stop());
        let ctx;
        try {
          ctx = new AudioContext({ sampleRate: 16000 });
          const data = await ctx.decodeAudioData(
            await new Blob(chunks, { type: r.mimeType }).arrayBuffer(),
          );
          const samples = data.getChannelData(0);
          if (samples.length * 2 + 44 > MAX)
            throw Error("Recording exceeds 5 MiB. Record a shorter clip.");
          const b = new ArrayBuffer(44 + samples.length * 2),
            v = new DataView(b);
          const tag = (at, s) =>
            [...s].forEach((c, i) => v.setUint8(at + i, c.charCodeAt(0)));
          tag(0, "RIFF");
          v.setUint32(4, b.byteLength - 8, true);
          tag(8, "WAVE");
          tag(12, "fmt ");
          v.setUint32(16, 16, true);
          v.setUint16(20, 1, true);
          v.setUint16(22, 1, true);
          v.setUint32(24, data.sampleRate, true);
          v.setUint32(28, data.sampleRate * 2, true);
          v.setUint16(32, 2, true);
          v.setUint16(34, 16, true);
          tag(36, "data");
          v.setUint32(40, samples.length * 2, true);
          samples.forEach((n, i) =>
            v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, n)) * 32767, true),
          );
          if (mounted.current)
            set(new File([b], "recording.wav", { type: "audio/wav" }));
        } catch (e) {
          info(e.message);
        } finally {
          if (mounted.current) recording(false);
          await ctx?.close();
        }
      };
      try {
        r.start();
      } catch (error) {
        stream.getTracks().forEach((track) => track.stop());
        throw error;
      }
      set(null);
      recording(true);
      stopTimer.current = setTimeout(() => {
        if (r.state === "recording") r.stop();
      }, 150000);
    } catch (e) {
      info(e.message);
    } finally {
      microphoneRequest.current = false;
    }
  }
  async function run(fn) {
    loading(true);
    info("");
    try {
      await fn();
    } catch (e) {
      info(e.message);
    } finally {
      loading(false);
    }
  }
  const path = record && "interactions/" + record.id;
  return (
    <section>
      <h3>Voice notes</h3>
      {onPreview && !hcpId && <p>Select an HCP to record or upload audio.</p>}
      {onPreview && (
        <label>
          <input
            type="checkbox"
            checked={consent}
            disabled={busy || active}
            onChange={(e) => setConsent(e.target.checked)}
          />
          Consent obtained to record and send audio for transcription and
          summarization.
        </label>
      )}
      <input
        aria-label="Choose audio"
        type="file"
        accept=".ogg,.wav"
        disabled={active || busy || (onPreview && !hcpId)}
        onChange={(e) => set(e.target.files[0])}
      />
      <div className="actions">
        <button
          type="button"
          disabled={busy || (onPreview && (!hcpId || !consent) && !active)}
          onClick={mic}
        >
          {active ? "Stop recording" : "Record audio"}
        </button>
        {onPreview && (
          <button
            disabled={
              !hcpId || !consent || !file || busy || active || file.size > MAX
            }
            onClick={() =>
              run(async () => {
                const body = new FormData();
                body.append("hcp_id", hcpId);
                body.append("consent", "true");
                body.append("file", file);
                const draft = await api("interactions/voice-preview", {
                  method: "POST",
                  body,
                });
                if (!mounted.current) return;
                onPreview(draft, file);
                info(
                  draft.summary_generated === false
                    ? "Summary unavailable. Review the transcript and save it as notes."
                    : "Review the transcript and summary before saving.",
                );
              })
            }
          >
            {busy ? "Processing…" : "Summarize voice note"}
          </button>
        )}
        {record && file && (
          <button
            disabled={busy || file.size > MAX}
            onClick={() =>
              confirm("Save this recording and replace any existing audio?") &&
              run(async () => {
                const body = new FormData();
                body.append("file", file);
                await api(path + "/audio", { method: "PUT", body });
                info("Recording saved.");
              })
            }
          >
            Upload
          </button>
        )}
        {record && (
          <button
            disabled={busy}
            onClick={() =>
              confirm("Send the saved recording to Groq for transcription?") &&
              run(async () =>
                text(
                  (await api(path + "/transcription", { method: "POST" })).text,
                ),
              )
            }
          >
            Transcribe saved audio
          </button>
        )}
      </div>
      {url && <audio controls src={url} />}{" "}
      {file?.size > MAX && <p>Maximum recording size is 5 MiB.</p>}
      {words && (
        <>
          <label>
            Review transcript
            <textarea value={words} onChange={(e) => text(e.target.value)} />
          </label>
          <button
            disabled={busy}
            onClick={() =>
              run(async () => {
                onSave(
                  await write(
                    path,
                    {
                      notes: [record.notes, words].filter(Boolean).join("\n"),
                      expected_updated_at: record.updated_at,
                    },
                    "PATCH",
                  ),
                );
                text("");
                info("Notes updated.");
              })
            }
          >
            Append to notes
          </button>
        </>
      )}
      {msg && <p role="status">{msg}</p>}
    </section>
  );
}
