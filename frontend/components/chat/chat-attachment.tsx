"use client";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { formatBytes } from "@/lib/formatters";
import type { ChatAttachment } from "@/types/domain";

function warningMessages(attachment: ChatAttachment): string[] {
  const warnings = attachment.security_report.warnings;
  if (!Array.isArray(warnings)) return [];
  return warnings.filter((item): item is string => typeof item === "string");
}

export function attachmentSecurityLabel(attachment: ChatAttachment): string {
  if (attachment.security_status === "safe") return "Fichier vérifié";
  if (attachment.security_status === "warning") return "Vérifié avec alerte";
  return "Contrôle historique";
}

export function attachmentSecurityDescription(attachment: ChatAttachment): string {
  const warnings = warningMessages(attachment);
  if (warnings.length > 0) return warnings.join("\n");
  const clamav = attachment.security_report.clamav;
  if (clamav && typeof clamav === "object" && "status" in clamav) {
    const status = (clamav as { status?: unknown }).status;
    if (status === "clean") return "Contrôles structurels et analyse antimalware réussis.";
  }
  return "Type, signature, structure et contenu lisible contrôlés côté serveur.";
}

export function AttachmentSecurityBadge({ attachment }: { attachment: ChatAttachment }) {
  return (
    <Badge
      tone={attachment.security_status === "safe" ? "green" : "amber"}
      dot
      title={attachmentSecurityDescription(attachment)}
    >
      {attachmentSecurityLabel(attachment)}
    </Badge>
  );
}

interface ChatAttachmentChipProps {
  attachment: ChatAttachment;
  selected?: boolean;
  disabled?: boolean;
  onSelect?: () => void;
  onRemove?: () => void;
  removeLabel?: string;
  compact?: boolean;
}

export function ChatAttachmentChip({
  attachment,
  selected = false,
  disabled = false,
  onSelect,
  onRemove,
  removeLabel = "Retirer le fichier",
  compact = false,
}: ChatAttachmentChipProps) {
  return (
    <div
      className={`flex min-w-0 items-center gap-2 rounded-xl border px-2.5 py-2 transition ${
        selected
          ? "border-primary/35 bg-primary-subtle ring-2 ring-primary/[0.08]"
          : "border-border bg-surface"
      } ${compact ? "max-w-72" : "w-full"}`}
    >
      <button
        type="button"
        onClick={onSelect}
        disabled={disabled || !onSelect}
        className="flex min-w-0 flex-1 items-center gap-2 text-left disabled:cursor-default"
        aria-pressed={onSelect ? selected : undefined}
        title={attachmentSecurityDescription(attachment)}
      >
        <span
          className={`grid h-8 w-8 shrink-0 place-items-center rounded-lg ${
            attachment.security_status === "safe"
              ? "bg-success-subtle text-success-strong"
              : "bg-warning-subtle text-warning-strong"
          }`}
        >
          <Icon name="file" size={15} />
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-[11px] font-semibold text-foreground" title={attachment.filename}>
            {attachment.filename}
          </span>
          <span className="mt-0.5 block text-[9px] text-muted-foreground">
            {formatBytes(attachment.file_size_bytes)} · {attachmentSecurityLabel(attachment)}
          </span>
        </span>
        {selected ? <Icon name="check-circle" size={15} className="shrink-0 text-primary" /> : null}
      </button>
      {onRemove ? (
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="h-7 w-7 shrink-0"
          onClick={onRemove}
          disabled={disabled}
          aria-label={removeLabel}
          title={removeLabel}
        >
          <Icon name="close" size={13} />
        </Button>
      ) : null}
    </div>
  );
}

export function MessageAttachmentList({ attachments }: { attachments: ChatAttachment[] }) {
  if (attachments.length === 0) return null;
  return (
    <div className="mb-2 flex flex-wrap justify-end gap-2">
      {attachments.map((attachment) => (
        <div
          key={attachment.id}
          className="flex max-w-64 items-center gap-2 rounded-xl border border-white/15 bg-white/10 px-2.5 py-2 text-left"
          title={attachmentSecurityDescription(attachment)}
        >
          <Icon name="file" size={14} className="shrink-0 text-slate-200" />
          <span className="min-w-0">
            <span className="block truncate text-[10px] font-semibold text-white">
              {attachment.filename}
            </span>
            <span className="block text-[8px] text-slate-300">
              {formatBytes(attachment.file_size_bytes)} · vérifié
            </span>
          </span>
        </div>
      ))}
    </div>
  );
}
