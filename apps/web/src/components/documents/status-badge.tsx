import type { DocumentStatus } from "@evidencehub/shared";
import { cn } from "cn";
import { CheckCircle2, Clock, Loader2, XCircle } from "lucide-react";

const CONFIG: Record<DocumentStatus, { label: string; cls: string; icon: React.ComponentType<{ className?: string }> }> = {
  queued: { label: "Queued", cls: "bg-muted text-muted-foreground", icon: Clock },
  processing: { label: "Processing", cls: "bg-sky-50 text-sky-700 dark:bg-sky-950/40 dark:text-sky-400", icon: Loader2 },
  ready: { label: "Ready", cls: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-400", icon: CheckCircle2 },
  failed: { label: "Failed", cls: "bg-rose-50 text-rose-700 dark:bg-rose-950/40 dark:text-rose-400", icon: XCircle },
};

export function StatusBadge({ status }: { status: DocumentStatus }) {
  const { label, cls, icon: Icon } = CONFIG[status];
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium", cls)} data-status={status}>
      <Icon className={cn("size-3.5", status === "processing" && "animate-spin")} />
      {label}
    </span>
  );
}
