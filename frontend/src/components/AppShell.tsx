import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { UserButton } from "@clerk/react";
import {
  BookOpen, Boxes, Building2, Factory, FolderKanban, History, LayoutDashboard,
  Menu, PanelLeft, Scissors, Search, Settings, ShieldCheck, Users, type LucideIcon,
} from "lucide-react";
import { uiLabel, useI18n, type I18nKey, type Lang } from "@/lib/i18n";
import { useWorkspace } from "@/lib/workspace";
import { QueryState } from "./Common";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "./ui/select";

type NavItem = readonly [to: string, key: I18nKey, icon: LucideIcon, end?: boolean];
const QuickNavigation = lazy(() => import("./QuickNavigation"));
const MobileNavigation = lazy(() => import("./MobileNavigation"));
const OPERATIONS: readonly NavItem[] = [
  ["/app", "nav_dashboard", LayoutDashboard, true],
  ["/app/optimize", "nav_optimize", Scissors],
  ["/app/jobs", "nav_jobs", History],
];
const LIBRARY: readonly NavItem[] = [
  ["/app/projects", "nav_projects", FolderKanban],
  ["/app/materials", "nav_materials", Boxes],
  ["/app/production", "nav_production", Factory],
];
const WORKSPACE: readonly NavItem[] = [
  ["/app/team", "nav_team", Users],
  ["/app/settings", "nav_settings", Settings],
];
const HELP: NavItem = ["/app/help", "nav_help", BookOpen];
const ADMIN: NavItem = ["/app/admin", "nav_admin", ShieldCheck];

export const Logo = () => (
  <Link to="/" className="brand" aria-label="LinearOpt Studio" data-testid="brand-logo">
    <img width={32} height={32} src="/linearopt.svg" alt="" />
    <span className="brand-name">LinearOpt <span>Studio</span></span>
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
        <span className="kpi-icon" aria-hidden="true"><Building2 size={18} /></span>
        <div className="workspace-name">
          <SelectValue>{org.org.name}</SelectValue>
          <small>{uiLabel(lang, org.org.plan)}</small>
        </div>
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
    { label: lang === "tr" ? "Planlama" : "Planning", items: OPERATIONS },
    { label: lang === "tr" ? "Kaynaklar" : "Resources", items: LIBRARY },
    { label: lang === "tr" ? "Yönetim" : "Management", items: me?.user.platform_role === "platform_admin" ? [...WORKSPACE, ADMIN] : WORKSPACE },
  ];
  return (
    <nav className="rail-nav" aria-label={lang === "tr" ? "Ana gezinme" : "Main navigation"}
      data-testid={mobile ? "mobile-nav" : "sidebar-nav"}>
      {groups.map(({ label, items }) => (
        <div key={label} className="rail-group">
          <p className="rail-label">{label}</p>
          {items.map(([to, key, Icon, end]) => (
            <NavLink key={to} to={to} end={end} onClick={close} className="rail-link" title={t(key)} aria-label={t(key)}
              data-testid={`${mobile ? "mobile-" : ""}nav-${key.replace("nav_", "")}`}>
              <Icon size={18} strokeWidth={1.7} aria-hidden="true" />
              <span>{t(key)}</span>
            </NavLink>
          ))}
        </div>
      ))}
      <NavLink to={HELP[0]} onClick={close} className="rail-link rail-help" title={t(HELP[1])} aria-label={t(HELP[1])}
        data-testid={mobile ? "mobile-nav-help" : "nav-help"}>
        <BookOpen size={18} strokeWidth={1.7} aria-hidden="true" /><span>{t(HELP[1])}</span>
      </NavLink>
    </nav>
  );
}

export default function AppShell() {
  const { lang } = useI18n();
  const { org, me, error, refresh } = useWorkspace();
  const [jump, setJump] = useState(false);
  const previous = useRef<HTMLElement | null>(null);
  const openJump = () => {
    previous.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setJump(true);
  };
  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "k" || event.altKey || event.shiftKey ||
          event.defaultPrevented || event.repeat || document.querySelector('[role="dialog"],[role="listbox"]')) return;
      event.preventDefault();
      openJump();
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, []);
  const { pathname } = useLocation();
  const [menu, setMenu] = useState(false);
  const [compact, setCompact] = useState(() => localStorage.getItem("lo.compact") === "true");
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
    const desktop = matchMedia("(width > 650px)");
    const closeOnDesktop = () => {
      if (desktop.matches) {
        menuDestination.current = true;
        setMenu(false);
      }
    };
    desktop.addEventListener("change", closeOnDesktop);
    return () => desktop.removeEventListener("change", closeOnDesktop);
  }, [menu]);
  const workspace = lang === "tr" ? "Çalışma alanı" : "Workspace";
  return (
    <div className="app-shell" ref={shell} data-compact={compact}>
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
            <button className="button button-icon rail-toggle" type="button" data-testid="rail-toggle"
              aria-label={lang === "tr" ? "Dar menü" : "Compact navigation"} aria-pressed={compact}
              onClick={() => {
                localStorage.setItem("lo.compact", String(!compact));
                setCompact(!compact);
              }}>
              <PanelLeft size={18} aria-hidden="true"/>
            </button>
            <WorkspaceSwitcher onOpenChange={setWorkspacePopup} />
          </div>
          <div className="topbar-account">
            <button type="button" aria-keyshortcuts="Control+k Meta+k" aria-haspopup="dialog"
              className="button hidden md:inline-flex text-muted-foreground" style={{ minWidth: "clamp(160px, 19vw, 320px)", background: "var(--surface)" }} data-testid="quick-nav" onClick={openJump}>
              <Search size={15} aria-hidden="true" />{lang === "tr" ? "Sayfaya git" : "Go to page"}
              <kbd className="ml-auto rounded-sm border bg-white px-1 text-xs text-muted-foreground" aria-hidden="true">Ctrl K</kbd>
            </button>
            {jump && <Suspense fallback={null}>
              <QuickNavigation items={[...OPERATIONS, ...LIBRARY, ...WORKSPACE, ...(me?.user.platform_role === "platform_admin" ? [ADMIN] : []), HELP]}
                close={moved => {
                  setJump(false);
                  const destination = moved ? main.current : previous.current;
                  requestAnimationFrame(() => destination?.focus({ preventScroll: true }));
                }} />
            </Suspense>}
            <LangToggle />
            <div className="grid shrink-0 place-items-center rounded-full bg-muted text-xs font-semibold text-primary"
              style={{ minWidth: 34, minHeight: 34 }}><UserButton /></div>
            {me?.user.name && org && <div className="hidden text-xs lg:block" style={{ maxWidth: "12vw" }}>
              <strong className="block truncate">{me.user.name}</strong>
              <span className="text-muted-foreground">{uiLabel(lang, org.role)}</span>
            </div>}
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
