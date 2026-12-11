import { useEffect, useState, type ComponentProps, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { ClerkProvider } from "@clerk/react";
import { toast } from "sonner";
import { BACKEND_URL } from "@/lib/api";
import { clerkConfigSchema } from "@/lib/schemas";
import { useI18n } from "@/lib/i18n";
import { Logo } from "@/components/AppShell";
import { QueryState } from "@/components/Common";
import type { ClerkConfigResponse } from "@/types/api";
import type { trTR } from "@clerk/localizations/tr-TR";

const appearance = {
  variables: {
    colorPrimary: "var(--color-primary)",
    colorForeground: "var(--color-foreground)",
    colorBackground: "var(--color-card)",
    colorBorder: "var(--color-border)",
    fontFamily: "var(--font-sans)",
    borderRadius: "var(--radius-md)",
  },
  elements: {
    rootBox: { width: "100%" },
    cardBox: { width: "100%", border: "1px solid var(--color-border)", boxShadow: "none" },
    card: { boxShadow: "none" },
    headerTitle: { fontSize: "1.25rem", fontWeight: 650, letterSpacing: "-.02em" },
  },
} satisfies NonNullable<ComponentProps<typeof ClerkProvider>["appearance"]>;

export default function ClerkAuthProvider({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const { lang } = useI18n();
  const [initialLang] = useState(lang);
  const [turkish, setTurkish] = useState<typeof trTR | null>();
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

  useEffect(() => {
    if (lang !== "tr" || turkish !== undefined) return;
    let current = true;
    void import("./clerk-tr").then(({ turkishClerk }) => {
      if (current) setTurkish(turkishClerk);
    }, () => {
      if (current) {
        setTurkish(null);
        toast.error("Kimlik ekranının Türkçe çevirisi yüklenemedi.");
      }
    });
    return () => { current = false; };
  }, [lang, turkish]);

  if (!config || (initialLang === "tr" && turkish === undefined)) {
    return (
      <main className="mx-auto max-w-xl space-y-5 px-4 py-8">
        <Logo />
        <QueryState error={unavailable ? (lang === "tr" ? "Kimlik hizmetine ulaşılamıyor." : "Sign-in is currently unavailable.") : undefined}
          retry={unavailable ? () => window.location.reload() : undefined} />
      </main>
    );
  }

  return (
    <ClerkProvider
      publishableKey={config.publishable_key}
      proxyUrl={config.proxy_url || undefined}
      appearance={appearance}
      localization={lang === "tr" ? turkish ?? undefined : undefined}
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
