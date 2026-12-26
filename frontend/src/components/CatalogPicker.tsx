import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Boxes, ChevronDown, Folder } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { DirectoryPagination } from "@/components/DirectoryPagination";
import { Field, inp, QueryState } from "@/components/Common";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { errMsg } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

export const CATALOG_PAGE_SIZE = 25;

interface CatalogPage<T> {
  items: T[];
  total: number;
}

interface PickerProps<T> {
  id: string;
  title: string;
  description: string;
  triggerLabel: string;
  selectedId?: string;
  disabled?: boolean;
  invalid?: boolean;
  describedBy?: string;
  queryKey: readonly unknown[];
  load: (q: string, page: number, signal: AbortSignal) => Promise<CatalogPage<T>>;
  row: (item: T) => ReactNode;
  available: (item: T) => boolean;
  choose: (item: T) => boolean;
  verifyBeforeChoosing?: (listed: T, current: T) => boolean;
}

export function CatalogPicker<T extends { id: string }>(props: PickerProps<T>) {
  const [open, setOpen] = useState(false);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <button type="button" className="button max-w-full text-left" style={props.id === "project-select" ? { flex: "1 1 auto", justifyContent: "flex-start" } : undefined}
          data-testid={props.id} disabled={props.disabled} aria-invalid={props.invalid}
          aria-describedby={props.describedBy}>
          {props.id === "project-select" ? <Folder size={16} className="shrink-0 text-primary" aria-hidden="true" />
            : <Boxes size={16} className="shrink-0 text-primary" aria-hidden="true" />}
          <span className="wrap-anywhere">{props.triggerLabel}</span>
          <ChevronDown size={15} className="ml-auto shrink-0 text-muted-foreground" aria-hidden="true" />
        </button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{props.title}</DialogTitle>
          <DialogDescription>{props.description}</DialogDescription>
        </DialogHeader>
        <CatalogResults {...props} close={() => setOpen(false)} />
      </DialogContent>
    </Dialog>
  );
}

function CatalogResults<T extends { id: string }>({
  title, selectedId, queryKey, load, row, available, choose, verifyBeforeChoosing, close,
}: PickerProps<T> & { close: () => void }) {
  const { lang, t } = useI18n();
  const tr = lang === "tr";
  const [search, setSearch] = useState("");
  const [request, setRequest] = useState({ q: "", page: 1 });
  const [entryUnavailable, setEntryUnavailable] = useState(false);
  const [checking, setChecking] = useState(false);
  const searchField = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const verifying = useRef(false);
  const q = search.trim();
  const waiting = q !== request.q;
  useEffect(() => {
    if (!waiting) return;
    const timer = window.setTimeout(() => setRequest({ q, page: 1 }), 250);
    return () => window.clearTimeout(timer);
  }, [q, waiting]);
  useEffect(() => () => { verifying.current = false; }, []);

  // Detach the previous query while typing. Its consumed AbortSignal cancels the request.
  const results = useQuery({
    queryKey: [...queryKey, waiting ? null : request.q, request.page],
    queryFn: ({ signal }) => load(request.q, request.page, signal),
    enabled: !waiting,
    placeholderData: (previous, query) => !waiting && query?.queryKey.at(-2) === request.q ? previous : undefined,
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
  });
  const loading = waiting || results.isPending || results.isPlaceholderData;
  const items = results.data?.items ?? [];

  const activate = async (item: T) => {
    if (verifying.current || !available(item)) return;
    setEntryUnavailable(false);
    if (verifyBeforeChoosing) {
      verifying.current = true;
      setChecking(true);
      const refreshed = await results.refetch({ cancelRefetch: false });
      if (!verifying.current) return;
      verifying.current = false;
      setChecking(false);
      if (refreshed.isError) return;
      const current = refreshed.data?.items.find((entry) => entry.id === item.id);
      if (!current || !available(current) || !verifyBeforeChoosing(item, current)) {
        setEntryUnavailable(true);
        searchField.current?.focus();
        return;
      }
      item = current;
    }
    if (choose(item)) close();
  };

  const move = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    const options = [...(list.current?.querySelectorAll<HTMLButtonElement>("button:enabled") ?? [])];
    const input = searchField.current;
    const current = options.indexOf(event.target as HTMLButtonElement);
    if (!options.length || (event.target !== input && current < 0)) return;
    event.preventDefault();
    const target = event.key === "ArrowDown"
      ? options[Math.min(current + 1, options.length - 1)]
      : current < 0 ? options.at(-1) : options[current - 1] ?? input;
    target?.focus();
  };
  const retry = () => {
    setEntryUnavailable(false);
    searchField.current?.focus();
    void results.refetch();
  };

  return (
    <div className="min-w-0 space-y-2" onKeyDown={move}>
      <Field label={t("search")}>
        <input ref={searchField} type="search" className={inp} value={search} maxLength={100}
          data-testid="catalog-search" readOnly={checking}
          onChange={(event) => { setSearch(event.target.value); setEntryUnavailable(false); }} />
      </Field>
      {entryUnavailable && <QueryState
        error={tr ? "Bu kayıt artık seçilemiyor." : "This entry is no longer available."} retry={retry} />}
      {checking && <QueryState />}
      {loading ? <QueryState /> : results.isError ?
        <QueryState error={errMsg(results.error)} retry={retry} />
        : !items.length ? <p role="status" className="text-sm">{tr ? "Eşleşen kayıt yok." : "No matching entries."}</p>
          : <ul ref={list} aria-label={title} className="max-h-[45dvh] divide-y overflow-y-auto" data-testid="catalog-results">
            {items.map((item) => (
              <li key={item.id}>
                <button type="button" className="catalog-option" data-testid={`catalog-option-${item.id}`}
                  aria-current={item.id === selectedId || undefined} aria-disabled={checking || undefined}
                  disabled={!available(item)} onClick={() => void activate(item)}>
                  {row(item)}
                </button>
              </li>
            ))}
          </ul>}
      <DirectoryPagination label={title} page={request.page} size={CATALOG_PAGE_SIZE} total={results.data?.total ?? 0}
        loading={loading || checking} onPageChange={(page) => { setEntryUnavailable(false); setRequest({ q, page }); }} />
    </div>
  );
}
