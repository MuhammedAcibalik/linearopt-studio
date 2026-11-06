import "@/App.css";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { Show, SignIn, SignUp } from "@clerk/react";
import ClerkAuthProvider from "@/components/auth/ClerkAuthProvider";
import { Toaster } from "@/components/ui/sonner";
import { I18nProvider } from "@/lib/i18n";
import { WorkspaceProvider } from "@/lib/workspace";
import AppShell from "@/components/AppShell";
import Landing from "@/pages/Landing";
import Dashboard from "@/pages/Dashboard";
import Optimize from "@/pages/Optimize";
import JobDetail from "@/pages/JobDetail";
import Jobs from "@/pages/Jobs";
import Projects from "@/pages/Projects";
import ProjectDetail from "@/pages/ProjectDetail";
import Materials from "@/pages/Materials";
import Team from "@/pages/Team";
import Settings from "@/pages/Settings";
import Admin from "@/pages/Admin";
import Help from "@/pages/Help";
import { Logo } from "@/components/AppShell";

const AuthLayout = ({ children }) => (
  <div className="flex min-h-screen flex-col items-center justify-center gap-6 bg-[#F8FAFC] px-4 py-10">
    <Logo />
    {children}
  </div>
);

const Protected = ({ children }) => (
  <>
    <Show when="signed-in"><WorkspaceProvider>{children}</WorkspaceProvider></Show>
    <Show when="signed-out"><Navigate to="/sign-in" replace /></Show>
  </>
);

function App() {
  return (
    <I18nProvider>
      <BrowserRouter>
        <ClerkAuthProvider>
          <Routes>
            <Route path="/" element={<Landing />} />
            <Route path="/sign-in/*" element={<AuthLayout><SignIn routing="path" path="/sign-in" signUpUrl="/sign-up" withSignUp /></AuthLayout>} />
            <Route path="/sign-up/*" element={<AuthLayout><SignUp routing="path" path="/sign-up" signInUrl="/sign-in" /></AuthLayout>} />
            <Route path="/app" element={<Protected><AppShell /></Protected>}>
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
          <Toaster position="top-right" />
        </ClerkAuthProvider>
      </BrowserRouter>
    </I18nProvider>
  );
}

export default App;
