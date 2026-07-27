"use client";

import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Modal } from "@/components/ui/modal";

export function ConfirmDialog({
  open,
  onClose,
  onConfirm,
  title,
  description,
  confirmLabel,
  loading = false,
  tone = "danger",
  details,
}: {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void | Promise<void>;
  title: string;
  description: string;
  confirmLabel: string;
  loading?: boolean;
  tone?: "danger" | "primary";
  details?: ReactNode;
}) {
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      description={description}
      size="sm"
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={loading}>Annuler</Button>
          <Button variant={tone === "danger" ? "danger" : "primary"} onClick={() => void onConfirm()} loading={loading}>{confirmLabel}</Button>
        </>
      }
    >
      <div className={`flex gap-3 rounded-xl border p-4 ${tone === "danger" ? "border-danger/20 bg-danger-subtle" : "border-primary/[0.15] bg-primary-subtle"}`}>
        <Icon name={tone === "danger" ? "alert" : "info"} size={19} className={`mt-0.5 shrink-0 ${tone === "danger" ? "text-danger" : "text-primary"}`} />
        <div className="text-sm leading-6 text-muted-foreground">{details ?? "Cette action sera enregistrée dans l’historique du projet."}</div>
      </div>
    </Modal>
  );
}
