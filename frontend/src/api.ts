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
