import type { Patient } from "../types/clinica";

const API_BASE = (import.meta.env.VITE_API_URL || "/api/v1").replace(/\/$/, "");
const REFRESH_KEY = "gc.refresh_token";

export type AuthUser = {
  id: number;
  hospital_id: number;
  name: string;
  email: string;
  role: string;
  active: boolean;
};

export type AuthSession = { accessToken: string; user: AuthUser };

type TokenResponse = {
  access_token: string;
  refresh_token: string;
  expires_in: number;
  user: AuthUser;
};

let accessToken: string | null = null;
let refreshInFlight: Promise<boolean> | null = null;
let onAuthExpired: (() => void) | null = null;

export function setOnAuthExpired(callback: (() => void) | null) {
  onAuthExpired = callback;
}

function persistTokens(response: TokenResponse): AuthSession {
  accessToken = response.access_token;
  // Refresh tokens are scoped to this browser tab and cleared on tab close.
  // Access tokens remain in memory and are never written to web storage.
  sessionStorage.setItem(REFRESH_KEY, response.refresh_token);
  return { accessToken: response.access_token, user: response.user };
}

function clearTokens() {
  accessToken = null;
  sessionStorage.removeItem(REFRESH_KEY);
}

async function rawRequest<T>(path: string, init: RequestInit = {}, token?: string | null): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const message = body?.message || `Falha na API (${response.status})`;
    const error = new Error(message) as Error & { status?: number; code?: string };
    error.status = response.status;
    error.code = body?.code;
    throw error;
  }
  return body as T;
}

async function refreshSessionInternal(): Promise<boolean> {
  const refreshToken = sessionStorage.getItem(REFRESH_KEY);
  if (!refreshToken) return false;
  try {
    const response = await rawRequest<TokenResponse>("/auth/refresh", {
      method: "POST",
      body: JSON.stringify({ refresh_token: refreshToken }),
    });
    persistTokens(response);
    return true;
  } catch {
    clearTokens();
    onAuthExpired?.();
    return false;
  }
}

export async function refreshSession(): Promise<AuthSession | null> {
  const ok = await refreshSessionInternal();
  if (!ok || !accessToken) return null;
  try {
    const user = await rawRequest<AuthUser>("/auth/me", {}, accessToken);
    return { accessToken, user };
  } catch {
    clearTokens();
    return null;
  }
}

export async function login(email: string, password: string): Promise<AuthSession> {
  const response = await rawRequest<TokenResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  return persistTokens(response);
}

export async function logout(): Promise<void> {
  const refreshToken = sessionStorage.getItem(REFRESH_KEY);
  try {
    if (refreshToken) {
      await rawRequest("/auth/logout", {
        method: "POST",
        body: JSON.stringify({ refresh_token: refreshToken }),
      }, accessToken);
    }
  } catch {
    // Local logout must complete even if the network is unavailable.
  } finally {
    clearTokens();
  }
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  try {
    return await rawRequest<T>(path, init, accessToken);
  } catch (error) {
    const status = (error as Error & { status?: number }).status;
    if (status !== 401) throw error;
    if (!refreshInFlight) {
      refreshInFlight = refreshSessionInternal().finally(() => { refreshInFlight = null; });
    }
    const refreshed = await refreshInFlight;
    if (!refreshed || !accessToken) throw error;
    return rawRequest<T>(path, init, accessToken);
  }
}

function toPatient(row: any): Patient {
  const extra = row.clinical_data || {};
  return {
    ...extra,
    id: String(row.id),
    recordId: String(row.id),
    name: row.name,
    cpf: row.cpf || "",
    birth: row.birth_date || "",
    sex: row.sex || "",
    phone: row.phone || "",
    email: row.email || "",
    address: row.address || "",
    insurance: row.insurance || "",
    card: row.insurance_card || "",
    guardianName: row.guardian_name || "",
    guardianRelation: extra.guardianRelation || "",
    guardianPhone: row.guardian_phone || "",
    notes: extra.notes || "",
    profile: extra.profile || "Paciente",
    complexity: extra.complexity || "Baixa",
    allergies: extra.allergies || [],
    comorbidities: extra.comorbidities || [],
    meds: extra.meds || [],
    history: extra.history || [],
    documents: extra.documents || [],
    family: extra.family || [],
    timeline: extra.timeline || [],
  } as Patient;
}

function patientPayload(patient: Patient) {
  const {
    id, name, cpf, birth, sex, phone, email, address, insurance, card,
    guardianName, guardianPhone, recordId, ...clinicalData
  } = patient;
  return {
    name,
    cpf: cpf || null,
    birth_date: birth || null,
    sex: sex || null,
    phone: phone || null,
    email: email || null,
    address: address || null,
    insurance: insurance || null,
    insurance_card: card || null,
    guardian_name: guardianName || null,
    guardian_phone: guardianPhone || null,
    clinical_data: clinicalData,
  };
}

export const patientsApi = {
  async list(): Promise<Patient[]> {
    const rows = await apiRequest<any[]>("/patients");
    return rows.map(toPatient);
  },
  async create(patient: Patient): Promise<Patient> {
    const row = await apiRequest<any>("/patients", { method: "POST", body: JSON.stringify(patientPayload(patient)) });
    return toPatient(row);
  },
  async update(patient: Patient): Promise<Patient> {
    const id = Number(patient.id);
    if (!Number.isInteger(id) || id <= 0) throw new Error("Identificador de paciente inválido.");
    const row = await apiRequest<any>(`/patients/${id}`, { method: "PUT", body: JSON.stringify(patientPayload(patient)) });
    return toPatient(row);
  },
};

export type AlertStatus = "read" | "snoozed" | "open" | "ignored" | "resolved" | "done";
export const alertsApi = {
  list: () => apiRequest<Array<{ alert_id: string; status: AlertStatus }>>("/alerts/states"),
  set: (alertId: string, status: AlertStatus) => apiRequest(`/alerts/states/${encodeURIComponent(alertId)}`, { method: "PUT", body: JSON.stringify({ status }) }),
};

export const preferencesApi = {
  get: (key: string) => apiRequest<{ key: string; value: Record<string, unknown> }>(`/me/preferences/${encodeURIComponent(key)}`),
  set: (key: string, value: Record<string, unknown>) => apiRequest(`/me/preferences/${encodeURIComponent(key)}`, { method: "PUT", body: JSON.stringify({ value }) }),
};

export type WorkforceRecord = { id: number; kind: string; external_id: string; payload: Record<string, unknown> };
export const workforceApi = {
  list: (kind?: string) => apiRequest<WorkforceRecord[]>(`/workforce/records${kind ? `?kind=${encodeURIComponent(kind)}` : ""}`),
  upsert: (kind: string, externalId: string, payload: Record<string, unknown>) =>
    apiRequest<WorkforceRecord>("/workforce/records", { method: "POST", body: JSON.stringify({ kind, external_id: externalId, payload }) }),
};
