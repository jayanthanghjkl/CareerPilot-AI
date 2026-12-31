import { useEffect, useState } from "react";
import {
  confirmProfile,
  deleteProfile,
  fetchProfile,
  uploadProfile,
  type Fact,
  type FactInput,
  type FactType,
  type Profile,
} from "./api";

const FACT_TYPES: FactType[] = ["education", "skill", "project", "experience", "achievement"];

type DraftFact = FactInput;

interface Props {
  userId: number;
  llmProvider: string | null;
  onProfileChanged: () => void;
}

export default function ProfilePanel({ userId, llmProvider, onProfileChanged }: Props) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [draft, setDraft] = useState<DraftFact[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchProfile()
      .then((p) => {
        if (cancelled) return;
        setProfile(p);
        setDraft(p.facts.map((f) => ({ ...f })));
      })
      .catch(() => {
        if (!cancelled) setError("Could not load your profile — is the backend running?");
      });
    return () => {
      cancelled = true;
    };
  }, [userId]);

  function applyProfile(p: Profile, note?: string) {
    setProfile(p);
    setDraft(p.facts.map((f) => ({ ...f })));
    setError(null);
    if (note) setMessage(note);
    onProfileChanged();
  }

  async function handleUpload() {
    if (!file || !consent) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const uploaded = await uploadProfile(file, consent);
      applyProfile(
        uploaded,
        `Extracted ${uploaded.extracted_count} unconfirmed fact(s) from ${uploaded.filename}. Correct them below, then confirm.`,
      );
      setFile(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleSave(confirm: boolean) {
    if (!profile) return;
    if (draft.some((f) => !f.content.trim())) {
      setError("Every fact needs content — fill it in or delete the row.");
      return;
    }
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const draftIds = new Set(draft.map((f) => f.id).filter((id): id is number => id !== null));
      const deleted_fact_ids = profile.facts.map((f) => f.id).filter((id) => !draftIds.has(id));
      const saved = await confirmProfile({ facts: draft, deleted_fact_ids, confirmed: confirm });
      applyProfile(
        saved,
        confirm
          ? `Profile confirmed (version ${saved.profile_version}). Jobs can now be matched against these facts.`
          : `Saved without confirming (version ${saved.profile_version}).`,
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete() {
    if (!window.confirm("Delete your profile facts and uploaded resume file? Your demo account stays, but its profile data is removed.")) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await deleteProfile();
      const fresh = await fetchProfile();
      applyProfile(fresh, `Profile data deleted (${res.deleted_files} file(s) removed). Upload a resume to start again.`);
      setConsent(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Delete failed");
    } finally {
      setBusy(false);
    }
  }

  function editFact(index: number, patch: Partial<DraftFact>) {
    setDraft((prev) => prev.map((f, i) => (i === index ? { ...f, ...patch } : f)));
  }

  const allConfirmed = draft.length > 0 && draft.every((f) => f.confirmed);

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">1 · Upload your resume (PDF)</h2>
          {profile && (
            <span className="rounded-full bg-slate-100 px-3 py-1 text-sm">
              profile v{profile.profile_version} · {profile.confirmed ? "confirmed" : "not confirmed"}
            </span>
          )}
        </div>
        <p className="mt-1 text-sm text-slate-600">
          Text-based PDFs only (scanned images aren&apos;t supported). Facts are extracted as{" "}
          <strong>unconfirmed</strong> — you correct and confirm them before anything uses them.
        </p>
        <p className="mt-1 text-sm text-slate-500">
          Privacy:{" "}
          {llmProvider === "mock"
            ? "in skeleton mode your resume is processed locally by the mock extractor — no external LLM call is made."
            : "your resume text is sent to the configured LLM provider for extraction and is never logged by this app."}{" "}
          Files are stored privately, never at a public URL.
        </p>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <input
            type="file"
            accept="application/pdf,.pdf"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="text-sm"
          />
          <button
            onClick={handleUpload}
            disabled={!file || !consent || busy}
            className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {busy ? "Working…" : "Upload & extract"}
          </button>
          <a href="/sample-resume.pdf" download className="text-sm font-medium text-slate-700 underline">
            Download sample resume (PDF)
          </a>
        </div>
        <label className="mt-3 flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
            className="mt-0.5"
          />
          <span>
            I consent to CareerPilot AI processing this resume to extract my profile facts
            (required before upload, FR-01).
          </span>
        </label>
        {message && <p className="mt-3 rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-900">{message}</p>}
        {error && <p className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="text-lg font-semibold">2 · Correct &amp; confirm your facts</h2>
        <p className="mt-1 text-sm text-slate-600">
          Edit the type or wording, untick anything wrong, delete rows, or add facts the
          extractor missed. Confirming locks this version (v{profile?.profile_version ?? "—"}):
          later edits raise the version and make older resume drafts stale.
        </p>

        {draft.length === 0 ? (
          <p className="mt-4 text-sm text-slate-500">
            No facts yet — upload a resume above, or add one manually below.
          </p>
        ) : (
          <ul className="mt-4 space-y-3">
            {draft.map((fact, index) => (
              <li key={fact.id ?? `new-${index}`} className="rounded-lg border border-slate-200 p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    value={fact.fact_type}
                    onChange={(e) => editFact(index, { fact_type: e.target.value as FactType })}
                    className="rounded-md border border-slate-300 px-2 py-1 text-sm"
                  >
                    {FACT_TYPES.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                  <label className="flex items-center gap-1 text-sm">
                    <input
                      type="checkbox"
                      checked={fact.confirmed}
                      onChange={(e) => editFact(index, { confirmed: e.target.checked })}
                    />
                    confirmed
                  </label>
                  <span className="text-xs text-slate-400">
                    {fact.id === null ? "new" : `fact #${fact.id}`}
                  </span>
                  <button
                    onClick={() => setDraft((prev) => prev.filter((_, i) => i !== index))}
                    className="ml-auto text-sm font-medium text-red-600 hover:text-red-800"
                  >
                    Delete
                  </button>
                </div>
                <textarea
                  value={fact.content}
                  onChange={(e) => editFact(index, { content: e.target.value })}
                  rows={2}
                  className="mt-2 w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm"
                />
              </li>
            ))}
          </ul>
        )}

        <div className="mt-4 flex flex-wrap gap-2">
          <button
            onClick={() =>
              setDraft((prev) => [
                ...prev,
                { id: null, fact_type: "skill", content: "", confirmed: true },
              ])
            }
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm font-medium hover:bg-slate-50"
          >
            + Add a fact
          </button>
          <button
            onClick={() => handleSave(false)}
            disabled={busy || draft.length === 0}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm font-medium hover:bg-slate-50 disabled:opacity-40"
          >
            Save corrections (don&apos;t confirm)
          </button>
          <button
            onClick={() => handleSave(true)}
            disabled={busy || !allConfirmed}
            title={allConfirmed ? "" : "Confirm every fact first (tick all boxes) — or save without confirming"}
            className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-40"
          >
            Confirm profile
          </button>
          {!allConfirmed && draft.length > 0 && (
            <span className="self-center text-sm text-slate-500">
              Tick “confirmed” on every fact to enable Confirm profile.
            </span>
          )}
        </div>
      </section>

      <section className="rounded-xl border border-red-200 bg-white p-5 shadow-sm">
        <h2 className="font-semibold text-red-900">Delete profile data</h2>
        <p className="mt-1 text-sm text-slate-600">
          Removes your facts and uploaded resume file. Your demo account itself stays so you
          can start again.
        </p>
        <button
          onClick={handleDelete}
          disabled={busy || !profile || (profile.facts.length === 0 && !consent)}
          className="mt-3 rounded-lg bg-red-600 px-3 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-40"
        >
          Delete my profile &amp; files
        </button>
      </section>
    </div>
  );
}

// Re-export for App.tsx convenience typing.
export type { Fact };
