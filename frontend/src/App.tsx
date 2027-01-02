import { useEffect, useState } from "react";
import {
  fetchDemoUsers,
  fetchHealth,
  fetchMe,
  fetchMockHealth,
  signIn,
  signOut,
  type DemoUser,
  type Health,
  type MockHealth,
  type SessionUser,
} from "./api";
import ProfilePanel from "./ProfilePanel";
import JobsPanel from "./JobsPanel";
import ReviewPanel from "./ReviewPanel";

type Screen = "profile" | "jobs" | "review";

const SCREENS: { id: Screen; label: string; step: string }[] = [
  { id: "profile", label: "Profile", step: "Hour 1–2: resume upload, fact extraction & confirmation (FR-01–FR-03)" },
  { id: "jobs", label: "Jobs & matches", step: "poller import + rule-based matching explanations (FR-04–FR-08)" },
  { id: "review", label: "Resume review", step: "evidence-backed draft, claim validation, approval-locked PDF (FR-09–FR-15)" },
];

function StatusCard({
  title,
  ok,
  lines,
}: {
  title: string;
  ok: boolean | null;
  lines: string[];
}) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-center gap-2">
        <span
          className={
            ok === null
              ? "h-2.5 w-2.5 rounded-full bg-slate-300"
              : ok
                ? "h-2.5 w-2.5 rounded-full bg-emerald-500"
                : "h-2.5 w-2.5 rounded-full bg-red-500"
          }
        />
        <h3 className="font-semibold">{title}</h3>
      </div>
      <ul className="mt-2 space-y-1 text-sm text-slate-600">
        {lines.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </div>
  );
}

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [mockHealth, setMockHealth] = useState<MockHealth | null>(null);
  const [demoUsers, setDemoUsers] = useState<DemoUser[]>([]);
  const [me, setMe] = useState<SessionUser | null>(null);
  const [screen, setScreen] = useState<Screen>("profile");
  const [selectedDraftId, setSelectedDraftId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchHealth().then(setHealth).catch(() => setHealth(null));
    fetchMockHealth().then(setMockHealth).catch(() => setMockHealth(null));
    fetchDemoUsers().then(setDemoUsers).catch(() => setDemoUsers([]));
    fetchMe().then(setMe).catch(() => setMe(null));
  }, []);

  async function handleSignIn(email: string) {
    setError(null);
    try {
      setMe(await signIn(email));
    } catch {
      setError("Sign-in failed — is the backend running on port 8000?");
    }
  }

  async function handleSignOut() {
    await signOut();
    setMe(null);
  }

  async function refreshMe() {
    try {
      setMe(await fetchMe());
    } catch {
      setMe(null);
    }
  }


  return (
    <div className="mx-auto min-h-screen max-w-6xl px-4 py-6 sm:px-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">CareerPilot AI</h1>
          <p className="mt-1 max-w-2xl text-slate-600">
            It finds the job and prepares a resume where every claim can be traced.
            Upload → confirm facts → matched jobs → evidence-backed draft → approve → PDF.
          </p>
        </div>
        <span className="rounded-full bg-amber-100 px-3 py-1 text-sm font-medium text-amber-900">
          Hackathon MVP · full flow live
        </span>
      </header>

      <section className="mt-6 grid gap-4 sm:grid-cols-3">
        <StatusCard
          title="Backend API"
          ok={health !== null}
          lines={
            health
              ? [
                  `status: ${health.status}`,
                  `LLM provider: ${health.llm_provider} (mock — no key needed yet)`,
                  `database: ${health.database} · demo users: ${health.demo_users}`,
                ]
              : ["Not reachable yet — start uvicorn on port 8000."]
          }
        />
        <StatusCard
          title="Mock careers site"
          ok={mockHealth !== null}
          lines={
            mockHealth
              ? [
                  `status: ${mockHealth.status}`,
                  `${mockHealth.jobs} test job(s) published`,
                  "Labelled test data (NFR-07)",
                ]
              : ["Not reachable yet — start the mock app on port 8001."]
          }
        />
        <StatusCard
          title="Database (SQLite)"
          ok={health !== null}
          lines={
            health
              ? [
                  "All §8 tables created at startup",
                  "State survives backend restarts (NFR-05)",
                ]
              : ["Starts with the backend — no setup needed."]
          }
        />
      </section>

      <section className="mt-6 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="font-semibold">Demo sign-in</h2>
          {me ? (
            <div className="flex items-center gap-3 text-sm">
              <span>
                Signed in as <strong>{me.user.display_name}</strong> ({me.user.email}) ·
                profile v{me.profile_version} ·{" "}
                {me.confirmed ? "confirmed" : "not confirmed yet"}
              </span>
              <button
                onClick={handleSignOut}
                className="rounded-lg bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-700"
              >
                Sign out
              </button>
            </div>
          ) : (
            <div className="flex flex-wrap gap-2">
              {demoUsers.map((u) => (
                <button
                  key={u.email}
                  onClick={() => handleSignIn(u.email)}
                  className="rounded-lg bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-700"
                >
                  {u.display_name}
                </button>
              ))}
              {demoUsers.length === 0 && (
                <span className="text-sm text-slate-500">Waiting for backend…</span>
              )}
            </div>
          )}
        </div>
        {error && <p className="mt-2 text-sm text-red-600">{error}</p>}
        <p className="mt-2 text-sm text-slate-500">
          Two seeded demo accounts, no passwords (SRS §9). The second account exists to
          prove server-side ownership checks — try its flows and confirm the first
          account&apos;s drafts stay locked.
        </p>
      </section>

      <nav className="mt-6 flex gap-2 border-b border-slate-200">
        {SCREENS.map((s) => (
          <button
            key={s.id}
            onClick={() => setScreen(s.id)}
            className={
              screen === s.id
                ? "border-b-2 border-slate-900 px-3 py-2 font-semibold"
                : "px-3 py-2 text-slate-600 hover:text-slate-900"
            }
          >
            {s.label}
          </button>
        ))}
      </nav>

      {screen === "profile" ? (
        me ? (
          <div className="mt-4">
            <ProfilePanel
              userId={me.user.id}
              llmProvider={health?.llm_provider ?? null}
              onProfileChanged={refreshMe}
            />
          </div>
        ) : (
          <section className="mt-4 rounded-xl border border-dashed border-slate-300 bg-white p-6 text-slate-600">
            <h2 className="text-lg font-semibold text-slate-900">Profile</h2>
            <p className="mt-1">Sign in with a demo account above to upload your resume and confirm facts.</p>
          </section>
        )
      ) : screen === "jobs" ? (
        me ? (
          <div className="mt-4">
            <JobsPanel
              userId={me.user.id}
              profileConfirmed={me.confirmed}
              onOpenProfile={() => setScreen("profile")}
              onOpenReview={(draftId) => {
                setSelectedDraftId(draftId);
                setScreen("review");
              }}
            />
          </div>
        ) : (
          <section className="mt-4 rounded-xl border border-dashed border-slate-300 bg-white p-6 text-slate-600">
            <h2 className="text-lg font-semibold text-slate-900">Jobs &amp; matches</h2>
            <p className="mt-1">Sign in with a demo account above to see matched jobs.</p>
          </section>
        )
      ) : me ? (
        <div className="mt-4">
          <ReviewPanel
            userId={me.user.id}
            selectedDraftId={selectedDraftId}
            onGoToJobs={() => setScreen("jobs")}
          />
        </div>
      ) : (
        <section className="mt-4 rounded-xl border border-dashed border-slate-300 bg-white p-6 text-slate-600">
          <h2 className="text-lg font-semibold text-slate-900">Resume review</h2>
          <p className="mt-1">Sign in with a demo account above to review resume drafts.</p>
        </section>
      )}

      <footer className="mt-8 text-sm text-slate-500">
        Tech: React + Vite + Tailwind · Python FastAPI + Pydantic · SQLite · pdfplumber ·
        ReportLab · httpx · one LLM provider with structured JSON (mock for now).
      </footer>
    </div>
  );
}
