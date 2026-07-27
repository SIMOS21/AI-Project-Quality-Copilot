import type { ButtonHTMLAttributes } from "react";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger" | "outline";
export type ButtonSize = "sm" | "md" | "lg" | "icon";

export function buttonClassName(
  variant: ButtonVariant = "primary",
  size: ButtonSize = "md",
  className = "",
): string {
  const variants: Record<ButtonVariant, string> = {
    primary:
      "border-primary bg-primary text-primary-foreground shadow-sm hover:bg-primary/[0.92] active:bg-primary/[0.85]",
    secondary:
      "border-border bg-surface text-foreground shadow-sm hover:bg-muted active:bg-muted/80",
    ghost: "border-transparent bg-transparent text-muted-foreground hover:bg-muted hover:text-foreground",
    danger:
      "border-danger bg-danger text-white shadow-sm hover:bg-danger/90 active:bg-danger/80",
    outline:
      "border-border bg-transparent text-foreground hover:border-primary/[0.35] hover:bg-primary-subtle hover:text-primary",
  };
  const sizes: Record<ButtonSize, string> = {
    sm: "h-8 gap-1.5 rounded-lg px-3 text-xs",
    md: "h-10 gap-2 rounded-xl px-4 text-sm",
    lg: "h-11 gap-2 rounded-xl px-5 text-sm",
    icon: "h-9 w-9 rounded-lg p-0",
  };
  return `inline-flex shrink-0 items-center justify-center border font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/30 focus-visible:ring-offset-2 disabled:pointer-events-none disabled:opacity-50 ${variants[variant]} ${sizes[size]} ${className}`;
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
}

export function Button({
  variant = "primary",
  size = "md",
  loading = false,
  className = "",
  disabled,
  children,
  type = "button",
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={buttonClassName(variant, size, className)}
      disabled={disabled || loading}
      {...props}
    >
      {loading ? (
        <span className="h-4 w-4 animate-spin rounded-full border-2 border-current border-r-transparent" aria-hidden="true" />
      ) : null}
      {children}
    </button>
  );
}
