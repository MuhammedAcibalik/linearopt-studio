import { useI18n, type Lang } from "@/lib/i18n";
import type { JobState, ResultStatus } from "@/types/api";

export type BadgeStatus = JobState | ResultStatus | string;

const STYLES: Record<string, string> = {
  GLOBAL_OPTIMAL: "bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]",
  FEASIBLE_NOT_PROVEN: "bg-[#FFFBEB] text-[#92400E] border-[#FDE68A]",
  PROVEN_INFEASIBLE: "bg-[#FEF2F2] text-[#991B1B] border-[#FECACA]",
  FAILED: "bg-[#FEF2F2] text-[#991B1B] border-[#FECACA]",
  INVALID_INPUT: "bg-[#FEF2F2] text-[#991B1B] border-[#FECACA]",
  UNSUPPORTED_CONSTRAINT: "bg-[#FEF2F2] text-[#991B1B] border-[#FECACA]",
  SOLVER_CRASHED: "bg-[#FEF2F2] text-[#991B1B] border-[#FECACA]",
  QUEUED: "bg-[#EFF6FF] text-[#1E40AF] border-[#BFDBFE]",
  RUNNING: "bg-[#EFF6FF] text-[#1E40AF] border-[#BFDBFE]",
  VERIFYING: "bg-[#EFF6FF] text-[#1E40AF] border-[#BFDBFE]",
  VALIDATING: "bg-[#EFF6FF] text-[#1E40AF] border-[#BFDBFE]",
};

const LABELS: Record<Lang, Record<string, string>> = {
  tr: {
    GLOBAL_OPTIMAL: "Global optimal (kanıtlı)",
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
  },
  en: {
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
    VALIDATING: "Validating",
    EXPIRED: "Expired",
    COMPLETED: "Completed",
  },
};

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
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${
        STYLES[status] || "bg-[#F1F5F9] text-[#334155] border-[#E2E8F0]"
      }`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current" />
      {LABELS[lang][status] || status}
    </span>
  );
};
