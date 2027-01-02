import { useEffect, useState } from "react";
import {
  approveResume,
  editClaim,
  fetchResume,
  fetchResumes,
  rejectResume,
  resumeDownloadUrl,
  type ResumeDetail,
} from "./api";

interface Props {
  userId: number;
  selectedDraftId: number | null;
  onGoToJobs: () => void;
}

const STATUS_LABEL: Record<string, string> = {
  GENERATING: "Generating",
  WAITING_APPROVAL: "Waiting for your approval",
  VALIDATION_FAILED: "Validation failed — too few supported bullets",
  FAILED: "Generation failed",
  FINALIZED: "Approved — download unlocked",
  REJECTED: "Rejected — download stays locked",
  STALE: "Stale — profile or job changed",
};

const STATUS_STYLE: Record<string, string> = {
  WAITING_APPROVAL: "bg-amber-100 text-amber-900",
  FINALIZED: "bg-emerald-100 text-emerald-900",
  REJECTED: "bg-red-100 text-red-900",
  STALE: "bg-slate-200 text-slate-700",
  VALIDATION_FAILED: "bg-red-100 text-red-900",
  FAILED: "bg-red-100 text-red-900",
  GENERATING: "bg-slate-100 text-slate-700",
};

interface ClaimEdit {
  text: string;
  factIds: number[];
}

export default function ReviewPanel({ userId, selectedDraftId, onGoToJobs }: Props) {
  const [drafts, setDrafts] = useState<ResumeDetail[]>([]);
  const [draft, setDraft] = useState<ResumeDetail | null>(null);
  const [edits, setEdits] = useState<Record<number, ClaimEdit>>({});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchResumes()
      .then((list) => {
        setDrafts(list);
        const wanted = selectedDraftId ?? list[0]?.id ?? null;
        if (wanted) {
          return fetchResume(wanted);
        }
        return null;
      })
      .then((detail) => {
        if (detail) setDraft(detail);
      })
      .catch(() => setError("Could not load your resume drafts — is the backend running?"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [userId, selectedDraftId]);

  useEffect(() => {
    if (!draft) return;
    const next: Record<number, ClaimEdit> = {};
    for (const claim of draft.claims) {
      next[claim.id] = { text: claim.claim_text, factIds: [...claim.source_fact_ids] };
    }
    setEdits(next);
  }, [draft]);

  async function applyDetail(detail: ResumeDetail, note?: string) {
    setDraft(detail);
    setDrafts((prev) => {
      const rest = prev.filter((d) => d.id !== detail.id);
      return [detail, ...rest];
    });
    setError(null);
    if (note) setMessage(note);
  }

  async function handleSaveClaim(claimId: number) {
    if (!draft) return;
    const edit = edits[claimId];
    if (!edit || !edit.text.trim()) {
      setError("Bullet text can't be empty.");
      return;
    }
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const saved = await editClaim(draft.id, claimId, {
        claim_text: edit.text,
        source_fact_ids: edit.factIds,
      });
      const claim = saved.claims.find((c) => c.id === claimId);
      await applyDetail(
        saved,
        claim?.validation_status === "supported"
          ? "Bullet revalidated: supported by its cited facts. The PDF draft was rebuilt."
          : `Bullet blocked: ${claim?.reason ?? "unsupported"}. ${saved.status === "VALIDATION_FAILED" ? "Too few supported bullets remain — fix or restore a bullet." : "It was removed from the PDF."}`,
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save the bullet");
    } finally {
      setBusy(false);
    }
  }

  async function handleApprove() {
    if (!draft?.pdf_hash) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const saved = await approveResume(draft.id, draft.pdf_hash);
      await applyDetail(saved, "Approved this exact PDF. Your download is now unlocked.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Approval failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleReject() {
    if (!draft) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const saved = await rejectResume(draft.id);
      await applyDetail(saved, "Draft rejected. Its download stays locked forever.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Rejection failed");
    } finally {
      setBusy(false);
    }
  }

  if (!draft) {
    return (
      <section className="rounded-xl border border-dashed border-slate-300 bg-white p-6 text-slate-600">
        <h2 className="text-lg font-semibold text-slate-900">Resume review</h2>
        <p className="mt-1">
          {error ?? "No drafts yet. Confirm your profile, find a matched job on the Jobs tab, and generate an evidence-backed resume to review its bullets here."}
        </p>
        <button onClick={onGoToJobs} className="mt-3 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700">
          Go to Jobs &amp; matches
        </button>
      </section>
    );
  }

  const editable = !["FINALIZED", "REJECTED", "STALE"].includes(draft.status);

  return (
    <div className="space-y-4">
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">
              {draft.job_title} <span className="font-normal text-slate-500">· {draft.job_company}</span>
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              profile v{draft.profile_version} · job hash <code className="text-xs">{draft.job_content_hash.slice(0, 12)}…</code>
              {draft.pdf_hash && (
                <>
                  {" "}· pdf hash <code className="text-xs">{draft.pdf_hash.slice(0, 12)}…</code>
                </>
              )}
              {draft.eligibility && <> · match: {draft.eligibility.replaceAll("_", " ")}</>}
            </p>
          </div>
          <span className={`rounded-full px-3 py-1 text-sm font-semibold ${STATUS_STYLE[draft.status] ?? "bg-slate-100"}`}>
            {STATUS_LABEL[draft.status] ?? draft.status}
          </span>
        </div>

        {drafts.length > 1 && (
          <label className="mt-3 flex items-center gap-2 text-sm">
            Draft:
            <select
              value={draft.id}
              onChange={async (e) => {
                const id = Number(e.target.value);
                setError(null);
                try {
                  setDraft(await fetchResume(id));
                } catch {
                  setError("Could not load that draft.");
                }
              }}
              className="rounded-md border border-slate-300 px-2 py-1"
            >
              {drafts.map((d) => (
                <option key={d.id} value={d.id}>
                  #{d.id} {d.job_title} ({d.status.replaceAll("_", " ")})
                </option>
              ))}
            </select>
          </label>
        )}

        {message && <p className="mt-3 rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-900">{message}</p>}
        {error && <p className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}

        {draft.text_preview && (
          <details className="mt-4">
            <summary className="cursor-pointer text-sm font-medium text-slate-700">
              Resume text (exactly what goes into the PDF)
            </summary>
            <pre className="mt-2 whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-sm text-slate-800">{draft.text_preview}</pre>
          </details>
        )}

        <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-slate-100 pt-4">
          {draft.status === "WAITING_APPROVAL" && (
            <>
              <button onClick={handleApprove} disabled={busy || !draft.pdf_hash} className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-40">
                Approve this exact PDF
              </button>
              <button onClick={handleReject} disabled={busy} className="rounded-lg bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-40">
                Reject draft
              </button>
              <span className="text-sm text-slate-500">🔒 Download stays locked until you approve this exact file (hash above).</span>
            </>
          )}
          {draft.status === "FINALIZED" && (
            <a
              href={resumeDownloadUrl(draft.id)}
              className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700"
            >
              Download approved PDF
            </a>
          )}
          {draft.status === "STALE" && (
            <span className="text-sm text-slate-600">
              This draft went stale because the profile or job changed. Generate a fresh draft from the Jobs tab.
            </span>
          )}
          {draft.status === "VALIDATION_FAILED" && (
            <span className="text-sm text-slate-600">
              Fix or restore bullets below (each must trace to confirmed facts), or regenerate from the Jobs tab.
            </span>
          )}
          {draft.status === "FAILED" && (
            <span className="text-sm text-slate-600">Generation failed — please try again from the Jobs tab.</span>
          )}
        </div>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h3 className="font-semibold">Bullets &amp; their evidence</h3>
        <p className="mt-1 text-sm text-slate-600">
          Click a bullet to check it: edit the wording or its cited facts and revalidate.
          Try adding “led” or a number your facts don&apos;t support — code validation blocks it
          with a reason, and blocked bullets never enter the PDF.
        </p>
        <ul className="mt-4 space-y-3">
          {draft.claims.map((claim) => {
            const edit = edits[claim.id] ?? { text: claim.claim_text, factIds: claim.source_fact_ids };
            return (
              <li key={claim.id} className="rounded-lg border border-slate-200 p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className={
                      claim.validation_status === "supported"
                        ? "rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-900"
                        : "rounded-full bg-red-100 px-2.5 py-0.5 text-xs font-semibold text-red-900"
                    }
                  >
                    {claim.validation_status}
                  </span>
                  <span className="text-xs text-slate-400">claim #{claim.id} · cites fact #{claim.source_fact_ids.join(", #") || "none"}</span>
                </div>
                <textarea
                  value={edit.text}
                  disabled={!editable || busy}
                  onChange={(e) => setEdits((prev) => ({ ...prev, [claim.id]: { ...edit, text: e.target.value } }))}
                  rows={2}
                  className="mt-2 w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm disabled:bg-slate-50"
                />
                {claim.cited_facts.length > 0 && (
                  <ul className="mt-2 space-y-1 text-sm text-slate-600">
                    {claim.cited_facts.map((fact) => (
                      <li key={fact.id}>
                        ↳ <span className="font-medium">[{fact.fact_type}]</span> {fact.content}
                      </li>
                    ))}
                  </ul>
                )}
                {claim.reason && <p className="mt-2 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">Blocked: {claim.reason}</p>}
                {editable && (
                  <div className="mt-3">
                    <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">Cited confirmed facts</span>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      {draft.available_facts.map((fact) => {
                        const active = edit.factIds.includes(fact.id);
                        return (
                          <button
                            key={fact.id}
                            disabled={busy}
                            onClick={() =>
                              setEdits((prev) => ({
                                ...prev,
                                [claim.id]: {
                                  ...edit,
                                  factIds: active
                                    ? edit.factIds.filter((id) => id !== fact.id)
                                    : [...edit.factIds, fact.id],
                                },
                              }))
                            }
                            className={
                              active
                                ? "rounded-full bg-slate-900 px-2.5 py-1 text-xs font-medium text-white"
                                : "rounded-full border border-slate-300 px-2.5 py-1 text-xs hover:bg-slate-50"
                            }
                            title={fact.content}
                          >
                            #{fact.id} [{fact.fact_type}] {fact.content.slice(0, 42)}{fact.content.length > 42 ? "…" : ""}
                          </button>
                        );
                      })}
                    </div>
                    <button
                      onClick={() => handleSaveClaim(claim.id)}
                      disabled={busy}
                      className="mt-3 rounded-lg bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-40"
                    >
                      Save &amp; revalidate bullet
                    </button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
        {draft.claims.length === 0 && <p className="mt-3 text-sm text-slate-500">This draft has no bullets.</p>}
      </section>
    </div>
  );
}
