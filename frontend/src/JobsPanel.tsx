import { useEffect, useState } from "react";
import {
  fetchMatches,
  generateResume,
  publishMockJob,
  refreshJobs,
  type Match,
} from "./api";

interface Props {
  userId: number;
  profileConfirmed: boolean;
  onOpenProfile: () => void;
  onOpenReview: (draftId: number) => void;
}

const ELIGIBILITY_LABEL: Record<string, string> = {
  likely_eligible: "Likely eligible",
  not_eligible: "Not eligible",
  uncertain: "Uncertain",
};

const ELIGIBILITY_STYLE: Record<string, string> = {
  likely_eligible: "bg-emerald-100 text-emerald-900",
  not_eligible: "bg-red-100 text-red-900",
  uncertain: "bg-amber-100 text-amber-900",
};

function Chips({ label, items, className }: { label: string; items: string[]; className: string }) {
  if (items.length === 0) return null;
  return (
    <div>
      <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</span>
      <div className="mt-1 flex flex-wrap gap-1.5">
        {items.map((item) => (
          <span key={item} className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${className}`}>
            {item}
          </span>
        ))}
      </div>
    </div>
  );
}

export default function JobsPanel({ userId, profileConfirmed, onOpenProfile, onOpenReview }: Props) {
  const [matches, setMatches] = useState<Match[] | null>(null);
  const [busyMatchId, setBusyMatchId] = useState<number | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [pubTitle, setPubTitle] = useState("");
  const [pubCompany, setPubCompany] = useState("Example Demo Company");
  const [pubLocation, setPubLocation] = useState("Chennai, India");
  const [pubDescription, setPubDescription] = useState("");
  const [pubRequired, setPubRequired] = useState("Python, SQL");
  const [pubPreferred, setPubPreferred] = useState("");
  const [publishing, setPublishing] = useState(false);

  async function load() {
    try {
      const data = await fetchMatches();
      setMatches(data);
      setError(null);
    } catch {
      setError("Could not load jobs/matches — is the backend running?");
    }
  }

  useEffect(() => {
    load();
    // The backend poller imports new jobs in the background; re-check
    // quietly so a freshly published test job appears without a reload.
    const timer = setInterval(load, 15000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [userId]);

  async function handleRefresh() {
    setRefreshing(true);
    setError(null);
    setMessage(null);
    try {
      const summaries = await refreshJobs();
      const imported = summaries.reduce((n, s) => n + s.imported + s.changed, 0);
      const matched = summaries.reduce((n, s) => n + s.matched, 0);
      setMessage(
        imported > 0
          ? `Poll complete: ${imported} new/changed job(s), matched for ${matched} user-profile(s).`
          : "Poll complete: no new jobs (duplicates skipped).",
      );
      await load();
    } catch {
      setError("Refresh failed — is the backend (port 8000) running?");
    } finally {
      setRefreshing(false);
    }
  }

  async function handlePublish(e: React.FormEvent) {
    e.preventDefault();
    setPublishing(true);
    setError(null);
    setMessage(null);
    try {
      await publishMockJob({
        title: pubTitle.trim(),
        company: pubCompany.trim(),
        location: pubLocation.trim(),
        description: pubDescription.trim(),
        required_skills: pubRequired.split(",").map((s) => s.trim()).filter(Boolean),
        preferred_skills: pubPreferred.split(",").map((s) => s.trim()).filter(Boolean),
      });
      setMessage("Test job published on the mock careers page. Polling now…");
      const summaries = await refreshJobs();
      const imported = summaries.reduce((n, s) => n + s.imported, 0);
      setMessage(
        imported > 0
          ? "Test job published, imported by the poller, and matched automatically below."
          : "Test job published; it will appear matched on the next poll (≤15s).",
      );
      await load();
    } catch {
      setError("Could not publish the test job — is the mock careers app (port 8001) running?");
    } finally {
      setPublishing(false);
    }
  }

  async function handleGenerate(match: Match) {
    setBusyMatchId(match.id);
    setError(null);
    setMessage(null);
    try {
      const draft = await generateResume(match.id);
      onOpenReview(draft.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not generate the resume draft");
      setBusyMatchId(null);
    }
  }

  return (
    <div className="space-y-4">
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">Jobs &amp; matches</h2>
            <p className="mt-1 text-sm text-slate-600">
              The poller checks the mock careers page about every 15 seconds and matches new
              jobs against your confirmed facts automatically. Coverage is a skill count —
              never a promise of being hired.
            </p>
          </div>
          <button
            onClick={handleRefresh}
            disabled={refreshing}
            className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-40"
          >
            {refreshing ? "Polling…" : "Poll for jobs now"}
          </button>
        </div>
        {!profileConfirmed && (
          <p className="mt-3 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
            Your profile isn&apos;t confirmed yet, so matches below are provisional (marked
            uncertain).{" "}
            <button onClick={onOpenProfile} className="font-semibold underline">
              Confirm your facts on the Profile tab
            </button>{" "}
            to lock reliable matching.
          </p>
        )}
        {message && <p className="mt-3 rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-900">{message}</p>}
        {error && <p className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}

        <details className="mt-4">
          <summary className="cursor-pointer text-sm font-medium text-slate-700">
            Publish a test job (demo judge view — mock careers page)
          </summary>
          <form onSubmit={handlePublish} className="mt-3 grid gap-3 sm:grid-cols-2">
            <input value={pubTitle} onChange={(e) => setPubTitle(e.target.value)} required placeholder="Job title *" className="rounded-md border border-slate-300 px-3 py-2 text-sm" />
            <input value={pubCompany} onChange={(e) => setPubCompany(e.target.value)} placeholder="Company" className="rounded-md border border-slate-300 px-3 py-2 text-sm" />
            <input value={pubLocation} onChange={(e) => setPubLocation(e.target.value)} placeholder="Location" className="rounded-md border border-slate-300 px-3 py-2 text-sm" />
            <input value={pubRequired} onChange={(e) => setPubRequired(e.target.value)} placeholder="Required skills (comma-separated)" className="rounded-md border border-slate-300 px-3 py-2 text-sm" />
            <input value={pubPreferred} onChange={(e) => setPubPreferred(e.target.value)} placeholder="Preferred skills (optional)" className="rounded-md border border-slate-300 px-3 py-2 text-sm" />
            <textarea value={pubDescription} onChange={(e) => setPubDescription(e.target.value)} placeholder="Description" rows={2} className="rounded-md border border-slate-300 px-3 py-2 text-sm sm:col-span-2" />
            <button type="submit" disabled={publishing || !pubTitle.trim()} className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-40 sm:col-span-2">
              {publishing ? "Publishing…" : "Publish test job & poll"}
            </button>
          </form>
        </details>
      </section>

      {matches === null ? (
        <p className="text-sm text-slate-500">Loading matches…</p>
      ) : matches.length === 0 ? (
        <section className="rounded-xl border border-dashed border-slate-300 bg-white p-6 text-slate-600">
          No jobs imported yet. Use “Poll for jobs now”, or publish a test job above — the
          poller imports it and matches it automatically (check back within ~15 seconds).
        </section>
      ) : (
        matches.map((match) => {
          const job = match.job;
          const matchedLower = new Set(match.matched.map((s) => s.toLowerCase()));
          const requiredCovered = job.required_skills.filter((s) => matchedLower.has(s.toLowerCase())).length;
          return (
            <article key={match.id} className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h3 className="text-lg font-semibold">{job.title}</h3>
                  <p className="text-sm text-slate-600">
                    {job.company} · {job.location}
                  </p>
                  <p className="mt-1 flex flex-wrap gap-1.5">
                    {job.is_mock && (
                      <span className="rounded-full bg-purple-100 px-2.5 py-0.5 text-xs font-semibold text-purple-900">
                        TEST DATA · mock careers page
                      </span>
                    )}
                    <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs text-slate-700">
                      source: {job.source}
                    </span>
                    {job.experience && (
                      <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs text-slate-700">
                        experience: {job.experience}
                      </span>
                    )}
                  </p>
                </div>
                <span className={`rounded-full px-3 py-1 text-sm font-semibold ${ELIGIBILITY_STYLE[match.eligibility] ?? "bg-slate-100"}`}>
                  {ELIGIBILITY_LABEL[match.eligibility] ?? match.eligibility}
                </span>
              </div>

              <p className="mt-3 text-sm text-slate-700">{match.explanation}</p>
              <p className="mt-1 text-sm font-medium">
                Skill coverage: {requiredCovered} of {job.required_skills.length} required
                {job.required_skills.length > 0 && (
                  <span className="font-normal text-slate-500"> ({job.required_skills.join(", ")})</span>
                )}
              </p>

              <div className="mt-3 grid gap-3 sm:grid-cols-3">
                <Chips label="Matched" items={match.matched} className="bg-emerald-100 text-emerald-900" />
                <Chips label="Missing" items={match.missing} className="bg-red-100 text-red-900" />
                <Chips label="Uncertain" items={match.uncertain} className="bg-amber-100 text-amber-900" />
              </div>

              <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-slate-100 pt-4">
                <button
                  onClick={() => handleGenerate(match)}
                  disabled={!profileConfirmed || busyMatchId === match.id}
                  title={profileConfirmed ? "" : "Confirm your profile first"}
                  className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  {busyMatchId === match.id
                    ? "Generating…"
                    : match.latest_draft
                      ? `Open resume draft (${match.latest_draft.status.replaceAll("_", " ")})`
                      : "Generate evidence-backed resume"}
                </button>
                {job.application_url && (
                  <a href={job.application_url} target="_blank" rel="noreferrer" className="text-sm font-medium text-slate-700 underline">
                    View application page (always public)
                  </a>
                )}
                <span className="text-xs text-slate-400">matched against profile v{match.profile_version}</span>
              </div>
            </article>
          );
        })
      )}
    </div>
  );
}
