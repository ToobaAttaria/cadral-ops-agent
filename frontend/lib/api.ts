export type PublicUser = {
  id: string;
  email: string;
  display_name: string;
  role: "admin" | "agent";
  is_active: boolean;
};

type LoginResponse = {
  access_token: string;
  token_type: "bearer";
  expires_at: string;
  user: PublicUser;
};

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/+$/, "") ??
  "http://localhost:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...init?.headers
    }
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as
      | { detail?: string }
      | null;
    throw new Error(body?.detail ?? `Request failed (${response.status}).`);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export async function login(
  email: string,
  password: string
): Promise<PublicUser> {
  const result = await request<LoginResponse>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password })
  });
  return result.user;
}

export function getCurrentUser(): Promise<PublicUser> {
  return request<PublicUser>("/api/v1/auth/me");
}

export function logout(): Promise<void> {
  return request<void>("/api/v1/auth/logout", { method: "POST" });
}
