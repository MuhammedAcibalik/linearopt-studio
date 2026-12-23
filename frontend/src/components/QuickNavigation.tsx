import { useId, useState } from "react";
import type { LucideIcon } from "lucide-react";
import { useNavigate } from "react-router";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "./ui/dialog";
import { type I18nKey, useI18n } from "@/lib/i18n";

export default function QuickNavigation({ items, close }: {
  items: readonly (readonly [string, I18nKey, LucideIcon, boolean?])[];
  close: (navigated: boolean) => void;
}) {
  const { t, lang } = useI18n();
  const navigate = useNavigate();
  const [filter, setFilter] = useState("");
  const [index, setIndex] = useState(0);
  const id = useId();
  const tr = lang === "tr";
  const label = tr ? "Sayfaya git" : "Go to page";
  const matches = items.filter(([, key]) => t(key).toLocaleLowerCase(lang).includes(filter.trim().toLocaleLowerCase(lang)));
  const go = (to: string) => {
    close(true);
    navigate(to);
  };
  return (
    <Dialog open onOpenChange={value => { if (!value) close(false); }}>
      <DialogContent onCloseAutoFocus={event => event.preventDefault()}>
        <DialogTitle>{label}</DialogTitle>
        <DialogDescription>{tr ? "Oklarla seçin, Enter ile açın." : "Choose with the arrow keys, open with Enter."}</DialogDescription>
        <input className="field-input" role="combobox" aria-label={label} aria-expanded="true" aria-controls={id}
          aria-autocomplete="list" aria-activedescendant={matches[index] ? id + index : undefined}
          value={filter} onChange={event => { setFilter(event.target.value); setIndex(0); }}
          onKeyDown={event => {
            if (!matches.length || event.nativeEvent.isComposing) return;
            if (event.key === "Enter" && matches[index]) go(matches[index][0]);
            if (event.key === "ArrowDown" || event.key === "ArrowUp") {
              event.preventDefault();
              const next = (index + (event.key === "ArrowUp" ? -1 : 1) + matches.length) % matches.length;
              setIndex(next);
              document.getElementById(id + next)?.scrollIntoView({ block: "nearest" });
            }
          }} />
        <ul id={id} role="listbox" aria-label={label}>
          {matches.map(([to, key, Icon], i) => <li key={to} id={id + i} role="option" aria-selected={i === index}
            className={`rail-link ${i === index ? "bg-muted font-semibold" : ""}`} style={{ cursor: "pointer" }}
            onClick={() => go(to)}>
            <Icon size={17} aria-hidden="true" />{t(key)}
          </li>)}
        </ul>
        {!matches.length && <p role="status">{tr ? "Eşleşen sayfa yok." : "No matching pages."}</p>}
      </DialogContent>
    </Dialog>
  );
}
