import { lazy, Suspense, type ReactNode } from "react";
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
const Team = lazy(() => import("@/pages/Team"));
const Settings = lazy(() => import("@/pages/Settings"));
const Admin = lazy(() => import("@/pages/Admin"));
const Help = lazy(() => import("@/pages/Help"));

const AuthLayout = ({ children, signUp = false }: { children: ReactNode; signUp?: boolean }) => {
  const { t, lang } = useI18n();
  return (
    <div className="auth-screen">
      <header className="auth-header"><Logo /><LangToggle /></header>
      <main className="auth-main">
        <section className="auth-info">
          <h1 className="page-title">{signUp ? (lang === "tr" ? "Hesabınızı oluşturun" : "Create your account") : (lang === "tr" ? "Çalışma alanınıza giriş yapın" : "Sign in to your workspace")}</h1>
          <p className="page-subtitle">{t("hero_sub")}</p>
        </section>
        <div className="auth-widget">{children}</div>
      </main>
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
                    <SignIn routing="path" path="/sign-in" signUpUrl="/sign-up" withSignUp />
                  </AuthLayout>
                }
              />
              <Route
                path="/sign-up/*"
                element={
                  <AuthLayout signUp>
                    <SignUp routing="path" path="/sign-up" signInUrl="/sign-in" />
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
