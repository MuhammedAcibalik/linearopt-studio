import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { UserButton } from "@clerk/react";
import {
  BookOpen, Boxes, ChevronRight, Factory, FolderKanban, History, LayoutDashboard,
  Menu, Scissors, Settings, ShieldCheck, Users, type LucideIcon,
} from "lucide-react";
import { useI18n, type I18nKey, type Lang } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import { QueryState } from "./Common";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "./ui/select";

type NavItem = readonly [to: string, key: I18nKey, icon: LucideIcon, end?: boolean];
const MobileNavigation = lazy(() => import("./MobileNavigation"));

const OPERATIONS: readonly NavItem[] = [
  ["/app", "nav_dashboard", LayoutDashboard, true],
  ["/app/optimize", "nav_optimize", Scissors],
  ["/app/jobs", "nav_jobs", History],
  ["/app/projects", "nav_projects", FolderKanban],
  ["/app/materials", "nav_materials", Boxes],
];
const WORKSPACE: readonly NavItem[] = [
  ["/app/team", "nav_team", Users],
  ["/app/settings", "nav_settings", Settings],
  ["/app/help", "nav_help", BookOpen],
];
const ADMIN: NavItem = ["/app/admin", "nav_admin", ShieldCheck];

export const Logo = () => (
  <Link to="/" className="brand" data-testid="brand-logo">
    <span className="brand-mark" aria-hidden="true">
      <svg width="23" height="23" viewBox="0 0 24 24" fill="none">
        <path d="M3.5 8h17v8h-17z" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" />
        <path d="M9.25 5.75v12.5m5.5-12.5v12.5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
      </svg>
    </span>
    <span>LinearOpt <span className="brand-sub">Studio</span></span>
  </Link>
);

export const LangToggle = () => {
  const { lang, setLang } = useI18n();
  const langs: readonly Lang[] = ["tr", "en"];
  return (
    <div className="language-toggle" role="group" aria-label={lang === "tr" ? "Arayüz dili" : "Interface language"} data-testid="lang-toggle">
      {langs.map((value) => (
        <button key={value} type="button" data-testid={`lang-${value}`} lang={value}
          aria-label={value === "tr" ? "TR · Türkçe" : "EN · English"} aria-pressed={lang === value}
          onClick={() => setLang(value)}>
          {value.toUpperCase()}
        </button>
      ))}
    </div>
  );
};

const WorkspaceSwitcher = ({ onOpenChange }: { onOpenChange: (open: boolean) => void }) => {
  const { lang } = useI18n();
  const { me, org, switchOrg } = useWorkspace();
  const navigate = useNavigate();
  const label = lang === "tr" ? "Çalışma alanı" : "Workspace";
  const ready = Boolean(me && org);
  useEffect(() => () => onOpenChange(false), [ready, onOpenChange]);
  if (!me || !org) return <div className="workspace-placeholder" aria-hidden="true" />;
  return (
    <Select value={org.org.id} onOpenChange={onOpenChange} onValueChange={async (id) => {
      await switchOrg(id);
      navigate("/app");
    }}>
      <SelectTrigger className="workspace-trigger" aria-label={label}
        data-testid="workspace-switcher" title={org.org.name}>
        <Factory size={16} className="shrink-0 text-primary" aria-hidden="true" />
        <SelectValue />
      </SelectTrigger>
      <SelectContent align="start">
        {me.workspaces.map((w) => (
          <SelectItem key={w.org_id} value={w.org_id} data-testid={`workspace-option-${w.org_id}`}>
            {w.name}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
};

function Navigation({ mobile = false, close }: { mobile?: boolean; close?: () => void }) {
  const { t, lang } = useI18n();
  const { me } = useWorkspace();
  const groups = [
    { label: lang === "tr" ? "Üretim" : "Production", items: OPERATIONS },
    { label: lang === "tr" ? "Çalışma alanı" : "Workspace", items: me?.user.platform_role === "platform_admin" ? [...WORKSPACE, ADMIN] : WORKSPACE },
  ];
  return (
    <nav className="rail-nav" aria-label={lang === "tr" ? "Ana gezinme" : "Main navigation"}
      data-testid={mobile ? "mobile-nav" : "sidebar-nav"}>
      {groups.map(({ label, items }) => (
        <div key={label} className="rail-group">
          <p className="rail-label">{label}</p>
          {items.map(([to, key, Icon, end]) => (
            <NavLink key={to} to={to} end={end} onClick={close} className="rail-link"
              data-testid={`${mobile ? "mobile-" : ""}nav-${key.replace("nav_", "")}`}>
              <Icon size={17} strokeWidth={1.8} aria-hidden="true" />
              <span>{t(key)}</span>
            </NavLink>
          ))}
        </div>
      ))}
    </nav>
  );
}

export default function AppShell() {
  const { t, lang } = useI18n();
  const { org, error, refresh } = useWorkspace();
  const { pathname } = useLocation();
  const [menu, setMenu] = useState(false);
  const shell = useRef<HTMLDivElement>(null);
  const setWorkspacePopup = useCallback((open: boolean) => {
    if (shell.current) shell.current.inert = open;
  }, []);
  const main = useRef<HTMLElement>(null);
  const menuTrigger = useRef<HTMLButtonElement>(null);
  const menuDestination = useRef(false);
  const lastPath = useRef(pathname);
  useEffect(() => {
    if (lastPath.current !== pathname) {
      main.current?.focus({ preventScroll: true });
      window.scrollTo(0, 0);
    }
    lastPath.current = pathname;
  }, [pathname]);
  useEffect(() => {
    if (!menu) return;
    const desktop = matchMedia("(min-width: 1024px)");
    const closeOnDesktop = () => {
      if (desktop.matches) {
        menuDestination.current = true;
        setMenu(false);
      }
    };
    desktop.addEventListener("change", closeOnDesktop);
    return () => desktop.removeEventListener("change", closeOnDesktop);
  }, [menu]);
  const section = [...OPERATIONS, ...WORKSPACE, ADMIN].find(([to, , , end]) =>
    end ? pathname === to : pathname === to || pathname.startsWith(`${to}/`));
  const workspace = lang === "tr" ? "Çalışma alanı" : "Workspace";
  return (
    <div className="app-shell" ref={shell}>
      <a href="#main-content" className="skip-link">{lang === "tr" ? "Ana içeriğe geç" : "Skip to main content"}</a>
      <aside className="app-rail">
        <div className="rail-brand"><Logo /></div>
        <Navigation />
      </aside>
      <div className="app-column">
        <header className="app-topbar">
          <div className="topbar-location">
            <button ref={menuTrigger} type="button" className="button button-icon menu-trigger"
              aria-label={lang === "tr" ? "Gezinmeyi aç" : "Open navigation"} aria-haspopup="dialog" aria-expanded={menu}
              onClick={() => { menuDestination.current = false; setMenu(true); }}>
              <Menu size={19} aria-hidden="true" />
            </button>
            {menu && <Suspense fallback={null}>
              <MobileNavigation close={() => setMenu(false)} restoreFocus={() => {
                if (menuDestination.current) main.current?.focus({ preventScroll: true });
                else menuTrigger.current?.focus();
              }}>
                <div className="rail-brand"><Logo /></div>
                <Navigation mobile close={() => { menuDestination.current = true; setMenu(false); }} />
              </MobileNavigation>
            </Suspense>}
            <WorkspaceSwitcher onOpenChange={setWorkspacePopup} />
            {section && <span className="topbar-section"><ChevronRight size={13} aria-hidden="true" />{t(section[1])}</span>}
          </div>
          <div className="topbar-account">
            <LangToggle />
            <UserButton />
          </div>
        </header>
        <main id="main-content" ref={main} tabIndex={-1} className="app-main"
          aria-label={workspace} aria-busy={!org && !error}>
          {error && <QueryState error={error.message} retry={() => void refresh()} testId="workspace-error" />}
          {org ? (
            <Suspense fallback={<QueryState />}>
              <Outlet key={`${org.org.id}:${org.role}:${org.permissions.join(",")}`} />
            </Suspense>
          ) : !error && <QueryState />}
        </main>
      </div>
    </div>
  );
}
