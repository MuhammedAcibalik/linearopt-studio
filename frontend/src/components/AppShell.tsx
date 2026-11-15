import { Link, NavLink, Outlet, useNavigate } from "react-router";
import { UserButton } from "@clerk/react";
import {
  BookOpen,
  Boxes,
  FolderKanban,
  History,
  LayoutDashboard,
  Scissors,
  Settings,
  ShieldCheck,
  Users,
  type LucideIcon,
} from "lucide-react";
import { useI18n, type I18nKey, type Lang } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "./ui/select";

type NavItem = readonly [to: string, key: I18nKey, icon: LucideIcon, end?: boolean];

const NAV: readonly NavItem[] = [
  ["/app", "nav_dashboard", LayoutDashboard, true],
  ["/app/optimize", "nav_optimize", Scissors],
  ["/app/jobs", "nav_jobs", History],
  ["/app/projects", "nav_projects", FolderKanban],
  ["/app/materials", "nav_materials", Boxes],
  ["/app/team", "nav_team", Users],
  ["/app/settings", "nav_settings", Settings],
  ["/app/help", "nav_help", BookOpen],
];

export const Logo = () => (
  <Link to="/" className="flex items-center gap-2" data-testid="brand-logo">
    <svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true">
      <rect x="1" y="9" width="24" height="8" rx="1.5" fill="#2563EB" />
      <rect x="9" y="7" width="1.5" height="12" fill="#0F172A" />
      <rect x="17" y="7" width="1.5" height="12" fill="#0F172A" />
    </svg>
    <span className="text-[15px] font-semibold tracking-tight text-[#0F172A]">
      LinearOpt <span className="text-[#2563EB]">Studio</span>
    </span>
  </Link>
);

export const LangToggle = () => {
  const { lang, setLang } = useI18n();
  const langs: readonly Lang[] = ["tr", "en"];
  return (
    <div className="flex rounded-md border border-[#E2E8F0] bg-white p-0.5 text-xs" data-testid="lang-toggle">
      {langs.map((l) => (
        <button
          key={l}
          data-testid={`lang-${l}`}
          onClick={() => setLang(l)}
          className={`rounded px-2 py-1 font-medium uppercase transition-colors ${
            lang === l ? "bg-[#EFF6FF] text-[#1E40AF]" : "text-[#64748B] hover:text-[#0F172A]"
          }`}
        >
          {l}
        </button>
      ))}
    </div>
  );
};

const WorkspaceSwitcher = () => {
  const { me, org, switchOrg } = useWorkspace();
  const navigate = useNavigate();
  if (!me || !org) return <div className="h-9 w-56 animate-pulse rounded-md bg-[#F1F5F9]" />;
  return (
    <Select
      value={org.org.id}
      onValueChange={async (id) => {
        await switchOrg(id);
        navigate("/app");
      }}
    >
      <SelectTrigger
        className="h-9 w-72 max-w-[60vw] bg-white text-sm"
        data-testid="workspace-switcher"
        title={org.org.name}
      >
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {me.workspaces.map((w) => (
          <SelectItem key={w.org_id} value={w.org_id} data-testid={`workspace-option-${w.org_id}`}>
            {w.name}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
};

export default function AppShell() {
  const { t } = useI18n();
  const { me, org, error } = useWorkspace();
  const nav: readonly NavItem[] =
    me?.user?.platform_role === "platform_admin"
      ? [...NAV, ["/app/admin", "nav_admin", ShieldCheck]]
      : NAV;

  return (
    <div className="flex min-h-screen bg-[#F8FAFC]">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-[#E2E8F0] bg-white md:flex">
        <div className="px-5 py-4">
          <Logo />
        </div>
        <nav className="flex-1 space-y-0.5 px-3" data-testid="sidebar-nav">
          {nav.map(([to, key, Icon, end]) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              data-testid={`nav-${key.replace("nav_", "")}`}
              className={({ isActive }) =>
                `flex items-center gap-2.5 rounded-md px-3 py-2 text-sm transition-colors ${
                  isActive
                    ? "bg-[#EFF6FF] font-medium text-[#1E40AF]"
                    : "text-[#475569] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                }`
              }
            >
              <Icon size={16} strokeWidth={1.75} />
              {t(key)}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-[#E2E8F0] px-5 py-3 text-[11px] text-[#94A3B8]">
          LinearOpt Solver Hub · v0.1
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-3 border-b border-[#E2E8F0] bg-white/90 px-4 backdrop-blur md:px-8">
          <div className="flex items-center gap-3">
            <div className="md:hidden">
              <Logo />
            </div>
            <WorkspaceSwitcher />
          </div>
          <div className="flex items-center gap-3">
            <LangToggle />
            <UserButton />
          </div>
        </header>
        <nav className="flex gap-1 overflow-x-auto border-b border-[#E2E8F0] bg-white px-3 py-2 md:hidden">
          {nav.map(([to, key, , end]) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                `whitespace-nowrap rounded px-2.5 py-1 text-xs ${
                  isActive ? "bg-[#EFF6FF] text-[#1E40AF]" : "text-[#475569]"
                }`
              }
            >
              {t(key)}
            </NavLink>
          ))}
        </nav>
        <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 md:px-8">
          {error && (
            <div
              className="mb-4 rounded-md border border-[#FECACA] bg-[#FEF2F2] p-3 text-sm text-[#991B1B]"
              data-testid="workspace-error"
            >
              {error.message}
            </div>
          )}
          {org ? (
            <Outlet key={`${org.org.id}:${org.role}:${org.permissions.join(",")}`} />
          ) : (
            <div className="h-40 animate-pulse rounded-[10px] bg-white" />
          )}
        </main>
      </div>
    </div>
  );
}
