import type { ReactNode } from "react";
import { Icon, type IconName } from "@/components/ui/icon";

export function EmptyState({
  icon = "folder",
  title,
  description,
  action,
  compact = false,
}: {
  icon?: IconName;
  title: string;
  description: string;
  action?: ReactNode;
  compact?: boolean;
}) {
  return (
    <div className={`flex flex-col items-center justify-center text-center ${compact ? "px-5 py-9" : "px-6 py-16"}`}>
      <div className="grid h-11 w-11 place-items-center rounded-xl border border-border bg-muted text-muted-foreground">
        <Icon name={icon} size={20} />
      </div>
      <h3 className="mt-4 text-sm font-semibold text-foreground">{title}</h3>
      <p className="mt-1.5 max-w-md text-sm leading-6 text-muted-foreground">{description}</p>
      {action ? <div className="mt-5">{action}</div> : null}
    </div>
  );
}

export function ErrorState({
  title = "Impossible de charger les données",
  description,
  action,
  compact = false,
}: {
  title?: string;
  description: string;
  action?: ReactNode;
  compact?: boolean;
}) {
  return (
    <div className={`flex flex-col items-center justify-center text-center ${compact ? "px-5 py-9" : "px-6 py-16"}`} role="alert">
      <div className="grid h-11 w-11 place-items-center rounded-xl border border-danger/[0.15] bg-danger-subtle text-danger">
        <Icon name="alert" size={20} />
      </div>
      <h3 className="mt-4 text-sm font-semibold text-foreground">{title}</h3>
      <p className="mt-1.5 max-w-lg text-sm leading-6 text-muted-foreground">{description}</p>
      {action ? <div className="mt-5">{action}</div> : null}
    </div>
  );
}
