import type { ReactNode } from "react";
import { Icon, type IconName } from "@/components/ui/icon";

export function MetricCard({
  label,
  value,
  description,
  icon,
  tone = "blue",
  trend,
}: {
  label: string;
  value: ReactNode;
  description?: ReactNode;
  icon: IconName;
  tone?: "blue" | "green" | "amber" | "red" | "neutral";
  trend?: ReactNode;
}) {
  const tones = {
    blue: "bg-primary-subtle text-primary",
    green: "bg-success-subtle text-success-strong",
    amber: "bg-warning-subtle text-warning-strong",
    red: "bg-danger-subtle text-danger-strong",
    neutral: "bg-muted text-muted-foreground",
  }[tone];
  return (
    <div className="rounded-2xl border border-border bg-surface p-4 shadow-card sm:p-5">
      <div className="flex items-start justify-between gap-3">
        <div className={`grid h-9 w-9 place-items-center rounded-xl ${tones}`}>
          <Icon name={icon} size={18} />
        </div>
        {trend ? <div className="text-xs font-medium text-muted-foreground">{trend}</div> : null}
      </div>
      <p className="mt-4 text-2xl font-semibold tracking-tight text-foreground tabular-nums">{value}</p>
      <p className="mt-1 text-xs font-medium text-muted-foreground">{label}</p>
      {description ? <p className="mt-2 text-[11px] leading-4 text-muted-foreground/[0.85]">{description}</p> : null}
    </div>
  );
}
