import { useEffect, useState, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { ClerkProvider } from "@clerk/react";
import { BACKEND_URL } from "@/lib/api";
import { clerkConfigSchema } from "@/lib/schemas";
import type { ClerkConfigResponse } from "@/types/api";

const appearance = {
  variables: {
    colorPrimary: "#2563EB",
    colorForeground: "#0F172A",
    colorBackground: "#FFFFFF",
    colorBorder: "#E2E8F0",
    fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif",
    borderRadius: "6px",
  },
};

export default function ClerkAuthProvider({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const [config, setConfig] = useState<ClerkConfigResponse | null>(null);
  const [unavailable, setUnavailable] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const load = async (attempt = 0) => {
      try {
        const res = await fetch(`${BACKEND_URL}/api/clerk/config`);
        if (res.ok) {
          const parsed = clerkConfigSchema.safeParse(await res.json());
          if (parsed.success && parsed.data.enabled) {
            if (!cancelled) setConfig(parsed.data);
            return;
          }
        }
      } catch {
        // Retry until Clerk config readiness succeeds or attempts exhaust.
      }
      if (cancelled) return;
      if (attempt >= 20) {
        setUnavailable(true);
        return;
      }
      timer = setTimeout(() => {
        void load(attempt + 1);
      }, 1500);
    };

    void load();
    return () => {
      cancelled = true;
      if (timer !== undefined) clearTimeout(timer);
    };
  }, []);

  if (unavailable) {
    return (
      <p style={{ padding: 24 }}>
        Sign-in is unavailable right now. Refresh the page to try again.
      </p>
    );
  }
  if (!config) return null;

  return (
    <ClerkProvider
      publishableKey={config.publishable_key}
      proxyUrl={config.proxy_url || undefined}
      appearance={appearance}
      routerPush={(to) => navigate(to)}
      routerReplace={(to) => navigate(to, { replace: true })}
      signInUrl="/sign-in"
      signUpUrl="/sign-up"
      signInFallbackRedirectUrl="/app"
      signUpFallbackRedirectUrl="/app"
      afterSignOutUrl="/"
    >
      {children}
    </ClerkProvider>
  );
}
