import React, { useState, useEffect, useRef } from "react";
import { api, write } from "../../app/api";
import VoiceDraftReview from "./VoiceDraftReview";
import { formatLabel } from "../../utils/formatLabel";

const MAX = 5 * 1024 * 1024;
const root = "interactions/voice-drafts";

export default function AudioPanel({ record, onSave, hcpId = record?.hcp_id, user, onBusyChange }) {
  const [consent, setConsent] = useState(false);
  const [whatsappConsent, setWhatsappConsent] = useState(false);
  const [draft, setDraft] = useState(null);
  const [recent, setRecent] = useState([]);
  const [file, set] = useState(null);
  const [url, preview] = useState("");
  const [msg, info] = useState("");
  const [error, fail] = useState("");
  const [busy, loading] = useState(false);
  const [active, recording] = useState(false);
  const recorder = useRef(null);
  const mounted = useRef(false);
  const microphoneRequest = useRef(false);
  const stopTimer = useRef(null);
  const requestId = useRef(null);
  const path = draft ? root + "/" + draft.id : null;
  const query = root + "?hcp_id=" + hcpId + (record ? "&interaction_id=" + record.id : "");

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
    const controller = new AbortController();
    api(query, { signal: controller.signal }).then(setRecent).catch((e) => {
      if (!controller.signal.aborted) fail(e.message);
    });
    return () => {
      mounted.current = false;
      controller.abort();
      clearTimeout(stopTimer.current);
      if (recorder.current) {
        recorder.current.onstop = null;
        recorder.current.stream.getTracks().forEach((track) => track.stop());
      }
    };
  }, [query]);

  useEffect(() => {
    onBusyChange?.(busy || active);
  }, [busy, active, onBusyChange]);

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
      }, 145000);
    } catch (e) {
      info(e.message);
    } finally {
      microphoneRequest.current = false;
    }
  }
  async function run(operation, message = "") {
    loading(true);
    info(message);
    fail("");
    try {
      await operation();
    } catch (e) {
      if (mounted.current) {
        fail(e.message);
        info("");
      }
    } finally {
      if (mounted.current) loading(false);
    }
  }

  async function register() {
    requestId.current ??= crypto.randomUUID();
    setDraft(await write(root, {
      request_id: requestId.current,
      hcp_id: hcpId,
      interaction_id: record?.id,
      consent_confirmed: true,
      whatsapp_followup_consent: whatsappConsent,
    }));
    info("Consent recorded. Record a meeting or choose a file.");
  }

  async function refresh(id = draft.id, clearFile = false) {
    const next = await api(root + "/" + id);
    setDraft(next);
    if (clearFile) set(null);
    return next;
  }

  async function process() {
    const body = new FormData();
    body.append("file", file);
    try {
      setDraft(await api(path + "/process", { method: "POST", body }));
      set(null);
      info("Draft ready for review.");
    } catch (error) {
      await refresh().catch(() => {});
      if (error.status === 503) throw new Error("The voice provider is unavailable. Check the backend configuration.");
      if (error.status === 502) throw new Error("The voice provider could not finish processing. Retry with the same audio.");
      throw error;
    }
  }

  async function closeDraft(withdraw) {
    await api(path + (withdraw ? "/consent" : "/reject"), {
      method: withdraw ? "DELETE" : "POST",
    });
    set(null);
    await refresh();
    info(withdraw ? "Consent withdrawn." : "Draft rejected.");
  }

  async function approve(location) {
    if (!window.confirm("Apply the reviewed interaction fields and selected follow-ups?")) return;
    await run(async () => {
      const result = await write(path + "/approve", { revision: draft.revision, ...location });
      setDraft({ ...draft, status: "approved", result, transcript: null, proposal: null, baseline: null, review: null });
      set(null);
      info("Reviewed changes saved.");
    }, "Applying approved changes…");
  }

  async function startAnother() {
    setDraft(null);
    set(null);
    setConsent(false);
    setWhatsappConsent(false);
    requestId.current = null;
    setRecent(await api(query));
  }

  const acceptingAudio = ["consented", "processing", "failed"].includes(draft?.status);
  const openDraft = acceptingAudio || draft?.status === "draft";
  return (
    <section className="voice-workflow">
      <h3>{record ? "Add audio to this interaction" : "Log an interaction from voice"}</h3>
      {!draft && (
        <>
          {recent.length > 0 && (
            <details open>
              <summary>Recent voice drafts</summary>
              <ul>
                {recent.map((item) => (
                  <li key={item.id}>
                    <button type="button" disabled={busy}
                      onClick={() => run(() => refresh(item.id, true))}>
                      Draft #{item.id} · {formatLabel(item.status)} · {new Date(item.consented_at).toLocaleString()}
                    </button>
                  </li>
                ))}
              </ul>
            </details>
          )}
          <label className="voice-check">
            <input type="checkbox" checked={consent} disabled={busy}
              onChange={(event) => setConsent(event.target.checked)} />
            The HCP agreed to being recorded and to having the audio sent for transcription.
          </label>
          <label className="voice-check">
            <input type="checkbox" checked={whatsappConsent} disabled={!consent || busy}
              onChange={(event) => {
                setWhatsappConsent(event.target.checked);
                requestId.current = null;
              }} />
            The HCP also authorizes use of this transcript for AI WhatsApp follow-up drafting within 24 hours.
          </label>
          <button type="button" disabled={!consent || busy} onClick={() => run(register, "Registering consent…")}>
            Confirm doctor consent
          </button>
        </>
      )}
      {draft && (
        <p>Draft #{draft.id} · {formatLabel(draft.status)} · Consent {new Date(draft.consented_at).toLocaleString()}</p>
      )}
      {acceptingAudio && (
        <>
          <label>
            Choose WAV or Ogg audio (5 MiB, 150 seconds maximum)
            <input type="file" accept=".ogg,.wav" disabled={active || busy} key={draft.id}
              onChange={(e) => set(e.target.files[0] || null)} />
          </label>
          <div className="actions">
            <button type="button" disabled={busy} onClick={mic}>
              {active ? "Stop recording" : "Record audio"}
            </button>
            <button type="button" disabled={!file || busy || active || !file.size || file.size > MAX}
              onClick={() => run(process, "Transcribing audio and preparing the draft…")}>
              {draft.status === "failed" || draft.status === "processing" ? "Retry processing" : "Process audio"}
            </button>
            <button type="button" disabled={busy || active} onClick={() => run(() => refresh())}>
              Refresh status
            </button>
          </div>
          {url && <audio controls src={url} />}
          {file && (!file.size || file.size > MAX) && <p>Choose a nonempty recording up to 5 MiB.</p>}
          {draft.status === "processing" && <p>After an interrupted request, refresh the draft before retrying with the same file.</p>}
        </>
      )}
      {draft?.status === "draft" && (
        <VoiceDraftReview
          key={draft.id + ":" + draft.revision} draft={draft} user={user} busy={busy}
          onReview={(review) => run(async () => {
            setDraft(await write(path, review, "PATCH"));
            info("Review saved. Approve to apply these changes.");
          }, "Saving review…")}
          onApprove={approve}
        />
      )}
      {draft?.status === "approved" && (
        <>
          <p>Saved interaction #{draft.result.interaction_id}.</p>
          {draft.result.followup_ids.length > 0 &&
            <p>Saved follow-ups: {draft.result.followup_ids.map((id) => "#" + id).join(", ")}.</p>}
          <button type="button" disabled={busy} onClick={() => run(() => onSave(draft.result))}>Open saved interaction</button>
        </>
      )}
      {draft && (
        <div className="actions">
          {openDraft && <button type="button" disabled={busy || active}
            onClick={() => window.confirm("Reject this draft and delete its transcript?") && run(() => closeDraft(false))}>
            Reject draft
          </button>}
          {!draft.withdrawn_at && <button type="button" disabled={busy || active}
            onClick={() => window.confirm("Withdraw consent and delete any remaining draft content?") && run(() => closeDraft(true))}>
            Withdraw consent
          </button>}
          <button type="button" disabled={busy || active} onClick={() => run(startAnother)}>
            {openDraft ? "Back to drafts" : "Start another draft"}
          </button>
        </div>
      )}
      {msg && <p role="status" aria-live="polite">{msg}</p>}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
