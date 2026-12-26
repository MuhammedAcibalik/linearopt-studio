import { AlertCircle, ChevronDown, CircleDashed, Inbox, type LucideIcon } from "lucide-react";
import type { CSSProperties, ReactNode } from "react";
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
        {crumbs && <nav className="page-crumbs mb-2" aria-label={lang === "tr" ? "Sayfa yolu" : "Breadcrumb"} data-testid="breadcrumbs">{crumbs}</nav>}
        {eyebrow && <p className="page-kicker">{eyebrow}</p>}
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
  icon?: LucideIcon;
  children: ReactNode;
  actions?: ReactNode;
  className?: string;
  testId?: string;
  id?: string;
}

export const Panel = ({ title, description, children, actions, icon: Icon, className = "", testId, id }: PanelProps) => (
  <section id={id} data-testid={testId} className={`panel ${className}`}>
    {title && (
      <div className="panel-header">
        <div className="min-w-0">
          <h2 className="panel-title flex items-center gap-2">
            {Icon && <Icon size={18} className="shrink-0 text-primary" aria-hidden="true" />}{title}
          </h2>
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
  hint?: ReactNode;
  style?: CSSProperties;
  testId?: string;
  icon?: LucideIcon;
}

export const Kpi = ({ label, value, hint, testId, icon: Icon, style }: KpiProps) => (
  <div className="kpi" data-testid={testId} style={Icon ? undefined : style}>
    <div className="kpi-label">{label}
      {Icon && <span className="kpi-icon shrink-0" style={{ color: style?.color, background: "color-mix(in srgb,currentColor 10%,white)" }}>
        <Icon size={18} aria-hidden="true" />
      </span>}
    </div>
    <div className="kpi-value tnum">{value}</div>
    {hint && <div className="mt-2 text-xs text-muted-foreground">{hint}</div>}
  </div>
);

export function ResetFilters({ onReset }: { onReset: () => void }) {
  const { lang } = useI18n();
  return <button type="button" className="text-link min-h-9 text-sm" onClick={onReset}>
    {lang === "tr" ? "Filtreleri temizle" : "Clear filters"}
  </button>;
}

export function SectionSummary({ children, icon: Icon }: { children: ReactNode; icon: LucideIcon }) {
  return <summary className="flex min-h-10 items-center gap-3 font-semibold">
    <Icon className="shrink-0 text-primary" aria-hidden="true" size={18} />
    {children}
    <ChevronDown className="ml-auto shrink-0 text-muted-foreground" size={16} aria-hidden="true" />
  </summary>;
}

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
      <Icon size={17} className={error ? "shrink-0" : "shrink-0 animate-spin"} aria-hidden="true" />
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
