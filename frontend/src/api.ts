// Relative URLs only — Vite proxies /api and /mock-careers to the
// backend servers, so browser code never calls localhost directly.

export interface Health {
  status: string;
  service: string;
  environment: string;
  llm_provider: string;
  database: string;
  demo_users: number;
}

export interface MockHealth {
  status: string;
  service: string;
  jobs: number;
  is_mock_source: boolean;
}

export interface DemoUser {
  email: string;
  display_name: string;
}

export interface SessionUser {
  user: { id: number; email: string; display_name: string };
  profile_version: number;
  confirmed: boolean;
}

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(path, { credentials: "include" });
  if (!res.ok) throw new Error(`${path} -> ${res.status}`);
  return (await res.json()) as T;
}

export const fetchHealth = () => getJson<Health>("/api/health");
export const fetchMockHealth = () => getJson<MockHealth>("/mock-careers/health");
export const fetchDemoUsers = () => getJson<DemoUser[]>("/api/session/demo-users");
export const fetchMe = () => getJson<SessionUser>("/api/session/me");

export async function signIn(email: string): Promise<SessionUser> {
  const res = await fetch("/api/session", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email }),
  });
  if (!res.ok) throw new Error(`Sign-in failed (${res.status})`);
  return (await res.json()) as SessionUser;
}

export async function signOut(): Promise<void> {
  await fetch("/api/session/logout", { method: "POST", credentials: "include" });
}

// --- Candidate profile (FR-01–FR-03, FR-16) ---

export type FactType = "education" | "skill" | "project" | "experience" | "achievement";

export interface Fact {
  id: number;
  fact_type: FactType;
  content: string;
  confirmed: boolean;
  source: string;
}

export interface Profile {
  id: number;
  profile_version: number;
  confirmed: boolean;
  consent_at: string | null;
  facts: Fact[];
}

export interface UploadedProfile extends Profile {
  extracted_count: number;
  filename: string;
}

export interface FactInput {
  id: number | null;
  fact_type: FactType;
  content: string;
  confirmed: boolean;
}

async function jsonOrThrow<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      /* keep generic detail */
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export const fetchProfile = () => getJson<Profile>("/api/profile");

export async function uploadProfile(file: File, consent: boolean): Promise<UploadedProfile> {
  const form = new FormData();
  form.append("file", file);
  form.append("consent", String(consent));
  const res = await fetch("/api/profile/upload", {
    method: "POST",
    credentials: "include",
    body: form,
  });
  return jsonOrThrow<UploadedProfile>(res);
}

export async function confirmProfile(payload: {
  facts: FactInput[];
  deleted_fact_ids: number[];
  confirmed: boolean;
}): Promise<Profile> {
  const res = await fetch("/api/profile/confirm", {
    method: "PUT",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return jsonOrThrow<Profile>(res);
}

export async function deleteProfile(): Promise<{ ok: boolean; deleted_files: number }> {
  const res = await fetch("/api/profile", { method: "DELETE", credentials: "include" });
  return jsonOrThrow(res);
}

// --- Jobs & matches (FR-04–FR-08) ---

export interface Job {
  id: number;
  source: string;
  source_job_id: string;
  title: string;
  company: string;
  location: string;
  description: string;
  application_url: string;
  is_mock: boolean;
  required_skills: string[];
  preferred_skills: string[];
  experience: string | null;
  discovered_at: string | null;
}

export interface Match {
  id: number;
  job_id: number;
  profile_version: number;
  matched: string[];
  missing: string[];
  uncertain: string[];
  eligibility: "likely_eligible" | "not_eligible" | "uncertain" | string;
  explanation: string;
  job: Job;
  latest_draft: { id: number; status: string } | null;
}

export interface PollSummary {
  source: string;
  fetched: number;
  imported: number;
  duplicates: number;
  changed: number;
  matched: number;
  errors: string[];
}

export const fetchMatches = () => getJson<Match[]>("/api/matches");
export const fetchJobs = () => getJson<Job[]>("/api/jobs");

export async function refreshJobs(): Promise<PollSummary[]> {
  const res = await fetch("/api/jobs/refresh", { method: "POST", credentials: "include" });
  const body = await jsonOrThrow<{ summaries: PollSummary[] }>(res);
  return body.summaries;
}

export async function publishMockJob(payload: {
  title: string;
  company: string;
  location: string;
  description: string;
  required_skills: string[];
  preferred_skills: string[];
}): Promise<void> {
  const res = await fetch("/mock-careers/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(`Publishing the test job failed (${res.status})`);
}

// --- Resume drafts (FR-09–FR-15) ---

export interface Claim {
  id: number;
  claim_text: string;
  source_fact_ids: number[];
  validation_status: string;
  reason: string | null;
  cited_facts: Fact[];
}

export interface ResumeDetail {
  id: number;
  user_id: number;
  job_id: number;
  profile_version: number;
  job_content_hash: string;
  pdf_hash: string | null;
  status: string;
  created_at: string | null;
  updated_at: string | null;
  job_title: string;
  job_company: string;
  eligibility: string | null;
  text_preview: string;
  claims: Claim[];
  available_facts: Fact[];
}

export const fetchResumes = () => getJson<ResumeDetail[]>("/api/resumes");
export const fetchResume = (draftId: number) => getJson<ResumeDetail>(`/api/resumes/${draftId}`);

export async function generateResume(matchId: number): Promise<ResumeDetail> {
  const res = await fetch(`/api/matches/${matchId}/generate`, {
    method: "POST",
    credentials: "include",
  });
  return jsonOrThrow<ResumeDetail>(res);
}

export async function editClaim(
  draftId: number,
  claimId: number,
  payload: { claim_text: string; source_fact_ids: number[] },
): Promise<ResumeDetail> {
  const res = await fetch(`/api/resumes/${draftId}/claims/${claimId}`, {
    method: "PATCH",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return jsonOrThrow<ResumeDetail>(res);
}

export async function approveResume(draftId: number, pdfHash: string): Promise<ResumeDetail> {
  const res = await fetch(`/api/resumes/${draftId}/approve`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ pdf_hash: pdfHash }),
  });
  return jsonOrThrow<ResumeDetail>(res);
}

export async function rejectResume(draftId: number): Promise<ResumeDetail> {
  const res = await fetch(`/api/resumes/${draftId}/reject`, {
    method: "POST",
    credentials: "include",
  });
  return jsonOrThrow<ResumeDetail>(res);
}

export const resumeDownloadUrl = (draftId: number) => `/api/resumes/${draftId}/download`;
