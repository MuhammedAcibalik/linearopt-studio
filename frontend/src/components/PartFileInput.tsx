import { useId, useRef } from "react";
import { useI18n } from "@/lib/i18n";

interface PartFileInputProps {
  file?: File;
  onFile: (file?: File) => void;
  describedBy?: string;
  disabled?: boolean;
}

export function PartFileInput({ file, onFile, describedBy, disabled }: PartFileInputProps) {
  const { lang } = useI18n();
  const input = useRef<HTMLInputElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const status = useId();
  const tr = lang === "tr";
  const filename = file?.name.replace(/[\p{Cc}\u202a-\u202e\u2066-\u2069]/gu, "\ufffd");
  return (
    <div className="min-w-0 space-y-1">
      <input ref={input} type="file" name="file" accept=".csv,.xlsx" hidden aria-hidden="true" disabled={disabled}
        onChange={(event) => {
          const next = event.currentTarget.files?.[0];
          event.currentTarget.value = "";
          if (next) onFile(next);
        }} />
      <div className="flex flex-wrap gap-2">
        <button ref={trigger} type="button" className="button" disabled={disabled}
          aria-describedby={describedBy ? describedBy + " " + status : status}
          onClick={() => input.current?.click()}>
          {file ? (tr ? "Dosyayı değiştir" : "Change file")
            : (tr ? "CSV veya XLSX seç" : "Choose CSV or XLSX")}
        </button>
        {file && <button type="button" className="button" disabled={disabled} onClick={() => {
          onFile(undefined);
          trigger.current?.focus();
        }}>{tr ? "Dosyayı kaldır" : "Remove file"}</button>}
      </div>
      <p id={status} role="status" className="break-words text-sm text-muted-foreground" data-testid="part-file-name">
        {filename ? <bdi>{filename}</bdi> : (tr ? "Dosya seçilmedi." : "No file selected.")}
      </p>
    </div>
  );
}
