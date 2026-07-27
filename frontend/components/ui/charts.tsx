import type { ReactNode } from "react";

export interface ChartDatum {
  label: string;
  value: number;
  tone?: "primary" | "success" | "warning" | "danger" | "neutral" | "purple";
}

const color: Record<NonNullable<ChartDatum["tone"]>, string> = {
  primary: "hsl(var(--primary))",
  success: "hsl(var(--success))",
  warning: "hsl(var(--warning))",
  danger: "hsl(var(--danger))",
  neutral: "hsl(var(--muted-foreground))",
  purple: "rgb(139 92 246)",
};

export function DonutChart({ data, center }: { data: ChartDatum[]; center?: ReactNode }) {
  const total = data.reduce((sum, item) => sum + Math.max(0, item.value), 0);
  let offset = 0;
  const radius = 42;
  const circumference = 2 * Math.PI * radius;

  return (
    <div className="flex flex-col items-center gap-5 sm:flex-row sm:items-center">
      <div className="relative h-36 w-36 shrink-0">
        <svg viewBox="0 0 112 112" className="h-full w-full -rotate-90" role="img" aria-label="Répartition">
          <circle cx="56" cy="56" r={radius} fill="none" stroke="hsl(var(--muted))" strokeWidth="12" />
          {total > 0
            ? data.map((item, index) => {
                const length = (Math.max(0, item.value) / total) * circumference;
                const currentOffset = offset;
                offset += length;
                return (
                  <circle
                    key={`${item.label}-${index}`}
                    cx="56"
                    cy="56"
                    r={radius}
                    fill="none"
                    stroke={color[item.tone ?? "primary"]}
                    strokeWidth="12"
                    strokeLinecap="round"
                    strokeDasharray={`${Math.max(0, length - 2)} ${circumference}`}
                    strokeDashoffset={-currentOffset}
                  />
                );
              })
            : null}
        </svg>
        <div className="absolute inset-0 grid place-items-center text-center">{center ?? <span className="text-xl font-semibold tabular-nums">{total}</span>}</div>
      </div>
      <div className="w-full space-y-2.5">
        {data.map((item, index) => (
          <div key={`${item.label}-${index}`} className="flex items-center gap-3 text-xs">
            <span className="h-2 w-2 rounded-full" style={{ backgroundColor: color[item.tone ?? "primary"] }} aria-hidden="true" />
            <span className="min-w-0 flex-1 truncate text-muted-foreground">{item.label}</span>
            <span className="font-semibold tabular-nums text-foreground">{item.value}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function HorizontalBars({ data, valueFormatter }: { data: ChartDatum[]; valueFormatter?: (value: number) => string }) {
  const max = Math.max(...data.map((item) => item.value), 1);
  return (
    <div className="space-y-4">
      {data.map((item, index) => (
        <div key={`${item.label}-${index}`}>
          <div className="mb-1.5 flex items-center justify-between gap-3 text-xs">
            <span className="truncate text-muted-foreground">{item.label}</span>
            <span className="font-semibold tabular-nums text-foreground">{valueFormatter ? valueFormatter(item.value) : item.value}</span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-muted">
            <div
              className="h-full rounded-full transition-[width] duration-500"
              style={{ width: `${Math.max(item.value > 0 ? 4 : 0, (item.value / max) * 100)}%`, backgroundColor: color[item.tone ?? "primary"] }}
            />
          </div>
        </div>
      ))}
    </div>
  );
}

export function ScoreRing({ score, label = "Score technique" }: { score: number | null; label?: string }) {
  const safeScore = score === null ? 0 : Math.min(100, Math.max(0, score));
  const radius = 46;
  const circumference = 2 * Math.PI * radius;
  const dash = (safeScore / 100) * circumference;
  const tone = safeScore >= 85 ? "success" : safeScore >= 65 ? "warning" : "danger";
  return (
    <div className="relative h-40 w-40" role="img" aria-label={`${label}: ${score === null ? "indisponible" : `${Math.round(score)} sur 100`}`}>
      <svg viewBox="0 0 120 120" className="h-full w-full -rotate-90">
        <circle cx="60" cy="60" r={radius} fill="none" stroke="hsl(var(--muted))" strokeWidth="10" />
        {score !== null ? (
          <circle cx="60" cy="60" r={radius} fill="none" stroke={color[tone]} strokeWidth="10" strokeLinecap="round" strokeDasharray={`${dash} ${circumference}`} />
        ) : null}
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
        <span className="text-3xl font-semibold tracking-tight tabular-nums text-foreground">{score === null ? "—" : Math.round(score)}</span>
        <span className="mt-1 text-[11px] font-medium text-muted-foreground">sur 100</span>
      </div>
    </div>
  );
}
