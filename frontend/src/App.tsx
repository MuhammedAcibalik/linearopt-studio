import { lazy, Suspense, type ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router";
import { Show, SignIn, SignUp } from "@clerk/react";
import AppShell, { Logo } from "@/components/AppShell";
import ClerkAuthProvider from "@/components/auth/ClerkAuthProvider";
import { Toaster } from "@/components/ui/sonner";
import { I18nProvider } from "@/lib/i18n";
import { WorkspaceProvider } from "@/lib/workspace";
import Landing from "@/pages/Landing";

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

const AuthLayout = ({ children }: { children: ReactNode }) => (
  <div className="flex min-h-screen flex-col items-center justify-center gap-6 bg-[#F8FAFC] px-4 py-10">
    <Logo />
    {children}
  </div>
);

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

const RouteFallback = () => <div className="h-40 animate-pulse rounded-[10px] bg-white" />;

function App() {
  return (
    <I18nProvider>
      <BrowserRouter>
        <ClerkAuthProvider>
          <Suspense fallback={<RouteFallback />}>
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
                  <AuthLayout>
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
