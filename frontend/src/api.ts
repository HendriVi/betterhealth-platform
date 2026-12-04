let csrf = "";
let renewal: Promise<unknown> | null = null;
export const init = async () => {
  const r = await fetch("/api/v1/auth/browser/config", {
    credentials: "same-origin",
  });
  if (!r.ok) throw new Error("The service is temporarily unavailable.");
  const data = await r.json();
  csrf = data.csrf;
  return data as { sandbox: boolean; csrf: string };
};
export async function api<T = Record<string, unknown>>(
  path: string,
  method = "GET",
  body?: unknown,
  retry = true,
): Promise<T> {
  const r = await fetch("/api/v1" + path, {
    method,
    credentials: "same-origin",
    headers: {
      "X-BH-CSRF": csrf,
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (r.status === 401 && retry && !path.startsWith("/auth/")) {
    try {
      // Parallel dashboard requests must share one rotating refresh token.
      if (!renewal) {
        renewal = api("/auth/browser/refresh", "POST", {}, false).finally(
          () => {
            renewal = null;
          },
        );
      }
      await renewal;
      return api<T>(path, method, body, false);
    } catch {
      throw new Error("Your session has ended. Please sign in again.");
    }
  }
  if (!r.ok) {
    const d = await r.json().catch(() => ({}));
    throw new Error(
      typeof d.error?.message === "string"
        ? d.error.message
        : "Unable to complete this request. Please try again.",
    );
  }
  return r.json() as Promise<T>;
}
export function download(data: unknown, name: string) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}
export const stamp = () => ({
  measured_at: new Date().toISOString(),
  timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  source: "client-confirmed",
  quality: "self_reported",
  provenance: { entry_method: "manual", client_version: "phase4-v1" },
});
export const number = (v: unknown, digits = 1) =>
  typeof v === "number" && Number.isFinite(v)
    ? v.toLocaleString("de-CH", { maximumFractionDigits: digits })
    : "Not available";
export const date = (v: string) =>
  new Date(v).toLocaleDateString("en-CH", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });

export async function upload(path: string, file: File) {
  const body = new FormData();
  body.append("file", file);
  const response = await fetch("/api/v1" + path, {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-BH-CSRF": csrf },
    body,
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error?.message || "Upload failed");
  return data;
}
export async function attachment(path: string, name: string) {
  const response = await fetch("/api/v1" + path, {
    credentials: "same-origin",
  });
  if (!response.ok)
    throw new Error("This document is unavailable or remains quarantined.");
  const url = URL.createObjectURL(await response.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}
