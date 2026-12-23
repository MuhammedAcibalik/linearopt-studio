import { lazy, Suspense, type ComponentProps, type ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router";
import { Show, SignIn, SignUp } from "@clerk/react";
import AppShell, { LangToggle, Logo } from "@/components/AppShell";
import { QueryState } from "@/components/Common";
import ClerkAuthProvider from "@/components/auth/ClerkAuthProvider";
import { Toaster } from "@/components/ui/sonner";
import { I18nProvider, useI18n } from "@/lib/i18n";
import { WorkspaceProvider } from "@/lib/workspace";

const Landing = lazy(() => import("@/pages/Landing"));
const Dashboard = lazy(() => import("@/pages/Dashboard"));
const Optimize = lazy(() => import("@/pages/Optimize"));
const Jobs = lazy(() => import("@/pages/Jobs"));
const JobDetail = lazy(() => import("@/pages/JobDetail"));
const Projects = lazy(() => import("@/pages/Projects"));
const ProjectDetail = lazy(() => import("@/pages/ProjectDetail"));
const Materials = lazy(() => import("@/pages/Materials"));
const Production = lazy(() => import("@/pages/Production"));
const Team = lazy(() => import("@/pages/Team"));
const Settings = lazy(() => import("@/pages/Settings"));
const Admin = lazy(() => import("@/pages/Admin"));
const Help = lazy(() => import("@/pages/Help"));

const authAppearance = {
  elements: {
    cardBox: { maxWidth: "100%" },
    card: { padding: "var(--auth-card-gutter)", gap: "clamp(14px, 2.4svh, 22px)" },
    header: { alignItems: "stretch" },
    headerTitle: { textAlign: "start", fontSize: "clamp(1.25rem, 1rem + .32vw, 1.5rem)", lineHeight: 1.25 },
    headerSubtitle: { textAlign: "start", lineHeight: 1.5 },
    formFieldInput: { fontSize: "1rem", minHeight: "var(--auth-control-height)" },
    formFieldErrorText: { overflowWrap: "anywhere" },
    identityPreviewText: { whiteSpace: "normal", overflowWrap: "anywhere" },
    formButtonPrimary: { minHeight: "var(--auth-control-height)" },
    socialButtonsBlockButton: { minHeight: "var(--auth-control-height)" },
  },
} satisfies NonNullable<ComponentProps<typeof SignIn>["appearance"]>;

const AuthLayout = ({ children, signUp = false }: { children: ReactNode; signUp?: boolean }) => {
  const { t, lang } = useI18n();
  return (
    <div className="auth-screen">
      <main className="auth-form">
        <header className="auth-header"><Logo /><LangToggle /></header>
        <section className="auth-info">
          <p className="page-kicker">{lang === "tr" ? "Güvenli çalışma alanı" : "Secure workspace"}</p>
          <h1>{signUp ? (lang === "tr" ? "Hesabınızı oluşturun." : "Create your account.") : (lang === "tr" ? "Çalışma alanınıza dönün." : "Return to your workspace.")}</h1>
          <p className="page-subtitle">{lang === "tr" ? "Kesim planlarına, projelere ve ekip iş akışlarına erişin." : "Access cutting plans, projects and team workflows."}</p>
          <div className="auth-widget">{children}</div>
        </section>
      </main>
      <aside className="auth-side bg-muted">
        <div className="auth-story">
          <img src="/profile.svg" alt="" className="w-full" width="760" height="530"
            style={{ height: "auto", maxHeight: "46svh", objectFit: "contain" }} />
          <h2>{lang === "tr" ? "Her çubuktan daha fazla verim." : "Get more from every bar."}</h2>
          <p className="text-base leading-relaxed text-muted-foreground">{t("hero_sub")}</p>
        </div>
      </aside>
    </div>
  );
};

const Protected = ({ children }: { children: ReactNode }) => (
  <>
    <Show when="signed-in">
      <WorkspaceProvider>{children}</WorkspaceProvider>
    </Show>
    <Show when="signed-out">
      <Navigate to="/sign-in" replace />
    </Show>
  </>
);

function App() {
  return (
    <I18nProvider>
      <BrowserRouter>
        <ClerkAuthProvider>
          <Suspense fallback={<QueryState />}>
            <Routes>
              <Route path="/" element={<Landing />} />
              <Route
                path="/sign-in/*"
                element={
                  <AuthLayout>
                    <SignIn routing="path" path="/sign-in" signUpUrl="/sign-up" withSignUp appearance={authAppearance} />
                  </AuthLayout>
                }
              />
              <Route
                path="/sign-up/*"
                element={
                  <AuthLayout signUp>
                    <SignUp routing="path" path="/sign-up" signInUrl="/sign-in" appearance={authAppearance} />
                  </AuthLayout>
                }
              />
              <Route
                path="/app"
                element={
                  <Protected>
                    <AppShell />
                  </Protected>
                }
              >
                <Route index element={<Dashboard />} />
                <Route path="optimize" element={<Optimize />} />
                <Route path="jobs" element={<Jobs />} />
                <Route path="jobs/:id" element={<JobDetail />} />
                <Route path="projects" element={<Projects />} />
                <Route path="projects/:id" element={<ProjectDetail />} />
                <Route path="materials" element={<Materials />} />
                <Route path="production" element={<Production />} />
                <Route path="team" element={<Team />} />
                <Route path="settings" element={<Settings />} />
                <Route path="admin" element={<Admin />} />
                <Route path="help" element={<Help />} />
              </Route>
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
          <Toaster position="top-right" />
        </ClerkAuthProvider>
      </BrowserRouter>
    </I18nProvider>
  );
}

export default App;
