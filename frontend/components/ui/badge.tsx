import type { HTMLAttributes, ReactNode } from "react";

export type BadgeTone = "neutral" | "blue" | "green" | "amber" | "red" | "purple";

interface BadgeProps extends Omit<HTMLAttributes<HTMLSpanElement>, "children"> {
  tone?: BadgeTone;
  children: ReactNode;
  dot?: boolean;
}

export function Badge({
  tone = "neutral",
  children,
  dot = false,
  className = "",
  ...spanProps
}: BadgeProps) {
  const tones: Record<BadgeTone, string> = {
    neutral: "border-border bg-muted text-muted-foreground",
    blue: "border-primary/[0.15] bg-primary-subtle text-primary",
    green: "border-success/[0.15] bg-success-subtle text-success-strong",
    amber: "border-warning/20 bg-warning-subtle text-warning-strong",
    red: "border-danger/[0.15] bg-danger-subtle text-danger-strong",
    purple: "border-purple-200 bg-purple-50 text-purple-700",
  };
  const dots: Record<BadgeTone, string> = {
    neutral: "bg-slate-400",
    blue: "bg-primary",
    green: "bg-success",
    amber: "bg-warning",
    red: "bg-danger",
    purple: "bg-purple-500",
  };
  return (
    <span
      {...spanProps}
      className={`inline-flex min-h-6 items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold leading-4 ${tones[tone]} ${className}`}
    >
      {dot ? <span className={`h-1.5 w-1.5 rounded-full ${dots[tone]}`} aria-hidden="true" /> : null}
      {children}
    </span>
  );
}
