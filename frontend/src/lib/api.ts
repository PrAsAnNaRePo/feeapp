import createClient from "openapi-fetch";
import type { components, paths } from "./api-schema";

export type Schemas = components["schemas"];

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

// ---- tokens --------------------------------------------------------------------
// shortcut: tokens live in localStorage (simple, XSS-exposed); move to httpOnly cookies via a Next route handler before launch.
const KEY = "feeapp.tokens";
type Tokens = { access_token: string; refresh_token: string };

export const tokens = {
  get(): Tokens | null {
    try {
      return JSON.parse(localStorage.getItem(KEY) ?? "null");
    } catch {
      return null;
    }
  },
  set(t: Tokens) {
    localStorage.setItem(KEY, JSON.stringify(t));
  },
  clear() {
    localStorage.removeItem(KEY);
  },
};

function storedToken(key: string) {
  return {
    get(): string | null {
      try {
        return localStorage.getItem(key);
      } catch {
        return null;
      }
    },
    set(t: string) {
      localStorage.setItem(key, t);
    },
    clear() {
      localStorage.removeItem(key);
    },
  };
}

// The platform owner's console (/platform) and the parents' page (/parent) each keep their own
// token, with no refresh: platform signs in daily, parents every 30 days.
export const platformToken = storedToken("feeapp.platform");
export const parentToken = storedToken("feeapp.parent");
const separate = [
  { path: "/api/v1/platform/", token: platformToken, login: "/platform/login" },
  { path: "/api/v1/parent/", token: parentToken, login: "/login" },
];
const separateFor = (url: string) => separate.find((s) => url.includes(s.path));

function expiresSoon(jwt: string): boolean {
  try {
    const { exp } = JSON.parse(atob(jwt.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return exp * 1000 - Date.now() < 60_000;
  } catch {
    return true;
  }
}

let refreshing: Promise<string | null> | null = null;

async function freshAccessToken(): Promise<string | null> {
  const t = tokens.get();
  if (!t) return null;
  if (!expiresSoon(t.access_token)) return t.access_token;
  refreshing ??= fetch(`${API_URL}/api/v1/auth/refresh`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ refresh_token: t.refresh_token }),
  })
    .then(async (r) => {
      if (!r.ok) return null;
      const next: Tokens = await r.json();
      tokens.set(next);
      return next.access_token;
    })
    .catch(() => null)
    .finally(() => (refreshing = null));
  return refreshing;
}

// ---- typed client --------------------------------------------------------------

export const api = createClient<paths>({ baseUrl: API_URL });

api.use({
  async onRequest({ request }) {
    const own = separateFor(request.url);
    if (own) {
      const t = own.token.get();
      if (t && !request.url.includes("/auth/")) request.headers.set("Authorization", `Bearer ${t}`);
      return request;
    }
    if (request.url.includes("/auth/") || request.url.includes("/public/")) return request;
    const access = await freshAccessToken();
    if (access) request.headers.set("Authorization", `Bearer ${access}`);
    return request;
  },
  async onResponse({ request, response }) {
    const own = separateFor(request.url);
    if (response.status === 401 && !request.url.includes("/auth/") && own) {
      own.token.clear();
      if (!location.pathname.startsWith(own.login)) location.href = own.login;
    } else if (response.status === 401 && !request.url.includes("/auth/")) {
      tokens.clear();
      if (!location.pathname.startsWith("/login")) location.href = "/login";
    }
    return response;
  },
});

export class ApiError extends Error {}

/** Turn FastAPI's error bodies into one readable sentence. */
export function errorMessage(error: unknown): string {
  const detail = (error as { detail?: unknown })?.detail;
  if (typeof detail === "string") return capitalise(detail);
  if (Array.isArray(detail)) {
    return detail
      .map((d: { loc?: (string | number)[]; msg?: string }) => {
        const field = d.loc?.filter((p) => p !== "body").join(" ") ?? "";
        const msg = (d.msg ?? "").replace(/^Value error, /, "");
        return field ? `${field.replace(/_/g, " ")}: ${msg}` : msg;
      })
      .join(". ");
  }
  return "Something went wrong. Please try again.";
}

function capitalise(s: string) {
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** Unwrap an openapi-fetch result: return data or throw a readable ApiError. */
export async function call<T>(p: Promise<{ data?: T; error?: unknown }>): Promise<T> {
  const { data, error } = await p;
  if (error !== undefined) throw new ApiError(errorMessage(error));
  return data as T;
}

/** Authenticated file download (Excel, PDF, ZIP). */
export async function download(path: string, query: Record<string, string | string[] | undefined> = {}) {
  const url = new URL(`${API_URL}/api/v1${path}`);
  Object.entries(query).forEach(([k, v]) => [v ?? []].flat().forEach((x) => x && url.searchParams.append(k, x)));
  const access = await freshAccessToken();
  const res = await fetch(url, { headers: access ? { Authorization: `Bearer ${access}` } : {} });
  if (!res.ok) throw new ApiError(errorMessage(await res.json().catch(() => null)));
  const name = /filename="([^"]+)"/.exec(res.headers.get("content-disposition") ?? "")?.[1];
  const href = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href, download: name ?? "download" });
  a.click();
  URL.revokeObjectURL(href);
}
