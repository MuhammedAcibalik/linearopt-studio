import { useI18n } from "@/lib/i18n";

export function DirectoryPagination({ label, page, size, total, loading, onPageChange, pageNumber }: {
  label: string;
  page: number;
  size: number;
  total: number;
  loading: boolean;
  onPageChange: (page: number) => void;
  pageNumber?: boolean;
}) {
  const { lang, num } = useI18n();
  const last = Math.max(1, Math.ceil(total / size));
  if (last === 1 && page === 1) return null;
  const tr = lang === "tr";
  const previous = loading || page <= 1;
  const next = loading || page >= last;
  const range = page <= last && total > 0 ? `${num((page - 1) * size + 1)}–${num(Math.min(page * size, total))}` : "0";

  return (
    <nav aria-label={label} className="mt-3 flex flex-wrap items-center gap-2">
      <button type="button" className="button" aria-disabled={previous}
        onClick={() => { if (!previous) onPageChange(Math.min(page - 1, last)); }}>
        {tr ? "Önceki" : "Previous"}
      </button>
      <span role="status" className="tnum text-sm text-muted-foreground">
        {loading ? (tr ? "Yükleniyor…" : "Loading…") : pageNumber
          ? `${tr ? "Sayfa" : "Page"} ${num(page)} / ${num(last)}` : `${range} / ${num(total)}`}
      </span>
      <button type="button" className="button" aria-disabled={next}
        onClick={() => { if (!next) onPageChange(page + 1); }}>
        {tr ? "Sonraki" : "Next"}
      </button>
    </nav>
  );
}
