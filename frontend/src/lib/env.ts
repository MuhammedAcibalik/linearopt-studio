const DEVELOPMENT_BACKEND = "http://127.0.0.1:8000";

export function resolveBackendUrl(raw: string | undefined, development: boolean): string {
  const value = raw?.trim();
  if (!value) {
    if (development) return DEVELOPMENT_BACKEND;
    throw new Error("VITE_BACKEND_URL is required for build and preview.");
  }

  let url: URL;
  try {
    if (!/^https?:\/\/[^/\\\s]/i.test(value) || /[\\\s]/.test(value)) throw new Error();
    url = new URL(value);
  } catch {
    throw new Error("VITE_BACKEND_URL is not a valid HTTP(S) URL.");
  }

  if (url.username || url.password || url.pathname !== "/" || /[?#]/.test(value)) {
    throw new Error("VITE_BACKEND_URL must be a backend origin without credentials, path, query or fragment.");
  }

  const host = url.hostname.replace(/\.$/, "");
  const local = host === "localhost" || host.endsWith(".localhost") ||
    host === "0.0.0.0" || /^127(?:\.\d{1,3}){3}$/.test(host) ||
    host === "[::]" || host === "[::1]" || host.startsWith("[::ffff:7f");
  if (!development && local) {
    throw new Error("VITE_BACKEND_URL cannot point to loopback in build or preview.");
  }
  if (!development && url.protocol !== "https:") {
    throw new Error("VITE_BACKEND_URL must use HTTPS in build or preview.");
  }
  return url.origin;
}
