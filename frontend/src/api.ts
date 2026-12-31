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
