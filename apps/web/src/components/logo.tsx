import { cn } from "cn";
import { BookOpenCheck } from "lucide-react";

export function Logo({ className }: { className?: string }) {
  return (
    <div className={cn("flex items-center gap-2 font-semibold tracking-tight", className)}>
      <span className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
        <BookOpenCheck className="size-4.5" />
      </span>
      <span>EvidenceHub</span>
    </div>
  );
}
