"use client";

import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { Icon } from "@/components/ui/icon";

type ToastVariant = "success" | "error" | "info";
interface ToastInput {
  title: string;
  description?: string;
  variant?: ToastVariant;
}
interface ToastItem extends ToastInput { id: number }

const ToastContext = createContext<{ showToast: (toast: ToastInput) => void } | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const showToast = useCallback((toast: ToastInput) => {
    const id = Date.now() + Math.floor(Math.random() * 1000);
    setItems((current) => [...current, { ...toast, id }]);
    window.setTimeout(() => setItems((current) => current.filter((item) => item.id !== id)), 4500);
  }, []);
  const value = useMemo(() => ({ showToast }), [showToast]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed right-4 top-4 z-[70] flex w-[calc(100%-2rem)] max-w-sm flex-col gap-2" aria-live="polite">
        {items.map((item) => {
          const variant = item.variant ?? "info";
          const styles = {
            success: "border-success/20 bg-surface text-success",
            error: "border-danger/20 bg-surface text-danger",
            info: "border-primary/20 bg-surface text-primary",
          }[variant];
          const icon = variant === "success" ? "check-circle" : variant === "error" ? "alert" : "info";
          return (
            <div key={item.id} className={`pointer-events-auto flex gap-3 rounded-xl border p-4 shadow-modal ${styles}`}>
              <Icon name={icon} size={19} className="mt-0.5 shrink-0" />
              <div>
                <p className="text-sm font-semibold text-foreground">{item.title}</p>
                {item.description ? <p className="mt-1 text-xs leading-5 text-muted-foreground">{item.description}</p> : null}
              </div>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const value = useContext(ToastContext);
  if (!value) throw new Error("useToast must be used inside ToastProvider");
  return value;
}
