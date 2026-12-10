import { AlertCircle, CircleDashed, Inbox, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { uiLabel, useI18n } from "@/lib/i18n";

export interface PageHeaderProps {
  title: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
  crumbs?: ReactNode;
  eyebrow?: string;
}

export const PageHeader = ({ title, subtitle, actions, crumbs, eyebrow }: PageHeaderProps) => {
  const { lang } = useI18n();
  return (
    <header className="page-header">
      <div className="min-w-0">
        {crumbs && <nav className="page-crumbs" aria-label={lang === "tr" ? "Sayfa yolu" : "Breadcrumb"} data-testid="breadcrumbs">{crumbs}</nav>}
        {eyebrow && <p className="page-kicker mb-2">{eyebrow}</p>}
        <h1 className="page-title" data-testid="page-title">{title}</h1>
        {subtitle && <div className="page-subtitle">{subtitle}</div>}
      </div>
      {actions && <div className="flex min-w-0 flex-wrap gap-2 no-print">{actions}</div>}
    </header>
  );
};

export interface PanelProps {
  title?: string;
  description?: ReactNode;
  children: ReactNode;
  actions?: ReactNode;
  className?: string;
  testId?: string;
  id?: string;
}

export const Panel = ({ title, description, children, actions, className = "", testId, id }: PanelProps) => (
  <section id={id} data-testid={testId} className={`panel ${className}`}>
    {title && (
      <div className="panel-header">
        <div className="min-w-0">
          <h2 className="panel-title">{title}</h2>
          {description && <div className="mt-1 text-sm text-muted-foreground">{description}</div>}
        </div>
        {actions}
      </div>
    )}
    <div className="panel-body">{children}</div>
  </section>
);

export interface KpiProps {
  label: string;
  value: ReactNode;
  hint?: string;
  className?: string;
  testId?: string;
  icon?: LucideIcon;
  live?: boolean;
}

export const Kpi = ({ label, value, hint, testId, icon: Icon, live, className }: KpiProps) => (
  <div className={className ? "kpi " + className : "kpi"} data-testid={testId}>
    {Icon && <span className={`kpi-icon mb-3 ${live ? "kpi-icon-live" : ""}`}><Icon size={17} aria-hidden="true" /></span>}
    <div className="kpi-label">{label}</div>
    <div className="kpi-value tnum">{value}</div>
    {hint && <div className="mt-1.5 text-xs text-muted-foreground">{hint}</div>}
  </div>
);

export const Empty = ({ children, action }: { children: ReactNode; action?: ReactNode }) => (
  <div className="empty-state" data-testid="empty-state">
    <span className="kpi-icon"><Inbox size={18} aria-hidden="true" /></span>
    <div>{children}</div>
    {action}
  </div>
);

export const QueryState = ({ error, retry, testId }: { error?: string; retry?: () => void; testId?: string }) => {
  const { lang } = useI18n();
  const Icon = error ? AlertCircle : CircleDashed;
  return (
    <div role={error ? "alert" : "status"} className={`query-state ${error ? "query-error" : ""}`} data-testid={testId}>
      <Icon size={17} className="mt-0.5 shrink-0" aria-hidden="true" />
      <span className="min-w-0 flex-1">{error ? uiLabel(lang, error) : (lang === "tr" ? "İçerik yükleniyor…" : "Loading content…")}</span>
      {retry && <button type="button" className="text-link" onClick={retry}>{lang === "tr" ? "Tekrar dene" : "Try again"}</button>}
    </div>
  );
};

export const Field = ({ label, children }: { label: string; children: ReactNode }) => (
  <label className="block min-w-0">
    <span className="field-label">{label}</span>
    {children}
  </label>
);

export const inp = "field-input";
