export const PageHeader = ({ title, subtitle, actions, crumbs }) => (
  <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
    <div>
      {crumbs && <div className="mb-1 text-xs text-[#64748B]" data-testid="breadcrumbs">{crumbs}</div>}
      <h1 className="text-2xl font-semibold tracking-tight text-[#0F172A]" data-testid="page-title">{title}</h1>
      {subtitle && <p className="mt-1 text-sm text-[#64748B]">{subtitle}</p>}
    </div>
    {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
  </div>
);

export const Panel = ({ title, children, actions, className = "", testId }) => (
  <section data-testid={testId} className={`rounded-[10px] border border-[#E2E8F0] bg-white ${className}`}>
    {title && (
      <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3">
        <h2 className="text-sm font-semibold text-[#0F172A]">{title}</h2>
        {actions}
      </div>
    )}
    <div className="p-4">{children}</div>
  </section>
);

export const Kpi = ({ label, value, hint, testId }) => (
  <div className="rounded-[10px] border border-[#E2E8F0] bg-white px-4 py-3" data-testid={testId}>
    <div className="text-xs font-medium text-[#64748B]">{label}</div>
    <div className="tnum mt-1 text-[22px] font-semibold text-[#0F172A]">{value}</div>
    {hint && <div className="mt-0.5 text-xs text-[#64748B]">{hint}</div>}
  </div>
);

export const Empty = ({ children }) => (
  <div className="rounded-md border border-dashed border-[#E2E8F0] bg-[#F8FAFC] px-4 py-8 text-center text-sm text-[#64748B]" data-testid="empty-state">{children}</div>
);

export const Field = ({ label, children }) => (
  <label className="block">
    <span className="mb-1 block text-xs font-medium text-[#475569]">{label}</span>
    {children}
  </label>
);
