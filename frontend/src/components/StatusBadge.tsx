import { useI18n, type Lang } from "@/lib/i18n";
import type { JobState, ResultStatus } from "@/types/api";

export type BadgeStatus = JobState | ResultStatus | string;

const STYLES: Record<string, string> = {
  GLOBAL_OPTIMAL: "notice-success",
  FEASIBLE_NOT_PROVEN: "notice-warning",
  PROVEN_INFEASIBLE: "notice-danger",
  FAILED: "notice-danger",
  INVALID_INPUT: "notice-danger",
  UNSUPPORTED_CONSTRAINT: "notice-danger",
  SOLVER_CRASHED: "notice-danger",
  QUEUED: "notice-info",
  RUNNING: "notice-info",
  VERIFYING: "notice-info",
  VALIDATING: "notice-info",
};

const LABELS: Record<Lang, Record<string, string>> = {
  tr: {
    CREATED: "Oluşturuldu",
    GLOBAL_OPTIMAL: "Küresel optimum (kanıtlı)",
    FEASIBLE_NOT_PROVEN: "Uygun · kanıtlanmadı",
    PROVEN_INFEASIBLE: "Kanıtlı olarak çözümsüz",
    UNKNOWN: "Belirsiz",
    INVALID_INPUT: "Geçersiz girdi",
    UNSUPPORTED_CONSTRAINT: "Desteklenmeyen kısıt",
    SOLVER_CRASHED: "Çözücü çöktü",
    CANCELLED: "İptal edildi",
    FAILED: "Başarısız",
    QUEUED: "Kuyrukta",
    RUNNING: "Çalışıyor",
    VERIFYING: "Doğrulanıyor",
    VALIDATING: "Doğrulanıyor",
    EXPIRED: "Süresi doldu",
    COMPLETED: "Tamamlandı",
    PRESOLVE: "Ön inceleme",
    INCUMBENT: "Doğrulanmış plan",
    ATTEMPT: "Çözücü denemesi",
    RECOVERED: "Kurtarıldı",
  },
  en: {
    CREATED: "Created",
    GLOBAL_OPTIMAL: "Global optimal (proven)",
    FEASIBLE_NOT_PROVEN: "Feasible · not proven",
    PROVEN_INFEASIBLE: "Proven infeasible",
    UNKNOWN: "Unknown",
    INVALID_INPUT: "Invalid input",
    UNSUPPORTED_CONSTRAINT: "Unsupported constraint",
    SOLVER_CRASHED: "Solver crashed",
    CANCELLED: "Cancelled",
    FAILED: "Failed",
    QUEUED: "Queued",
    RUNNING: "Running",
    VERIFYING: "Verifying",
    PRESOLVE: "Screening",
    INCUMBENT: "Verified plan",
    ATTEMPT: "Solver attempt",
    RECOVERED: "Recovered",
    VALIDATING: "Validating",
    EXPIRED: "Expired",
    COMPLETED: "Completed",
  },
};

export const statusLabel = (lang: Lang, status: BadgeStatus) => LABELS[lang][status] || LABELS[lang].UNKNOWN;

export interface StatusBadgeProps {
  status: BadgeStatus;
  testId?: string;
}

export const StatusBadge = ({ status, testId }: StatusBadgeProps) => {
  const { lang } = useI18n();
  return (
    <span
      data-testid={testId || "status-badge"}
      data-status={status}
      className={`status-pill ${
        STYLES[status] || "bg-muted text-muted-foreground"
      }`}
    >
      <span className="size-1.5 shrink-0 rounded-full bg-current" aria-hidden="true" />
      {statusLabel(lang, status)}
    </span>
  );
};
