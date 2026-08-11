import type { ReactNode } from "react";
import { parseMarkdownBlocks } from "@/lib/markdown";

type MarkdownContentProps = {
  content: string;
  className?: string;
  onCitationClick?: (rank: number) => void;
};

function renderInline(
  text: string,
  onCitationClick?: (rank: number) => void,
): ReactNode[] {
  const tokens = text
    .split(/(`[^`]+`|\*\*[^*]+\*\*|\[S\d+\])/g)
    .filter(Boolean);
  return tokens.map((token, index) => {
    if (token.startsWith("**") && token.endsWith("**")) {
      return (
        <strong key={`${token}-${index}`} className="font-semibold text-foreground">
          {token.slice(2, -2)}
        </strong>
      );
    }
    if (token.startsWith("`") && token.endsWith("`")) {
      return (
        <code
          key={`${token}-${index}`}
          className="rounded bg-muted px-1 py-0.5 font-mono text-[0.92em] text-foreground"
        >
          {token.slice(1, -1)}
        </code>
      );
    }
    const citation = /^\[S(\d+)\]$/.exec(token);
    if (citation) {
      const rank = Number(citation[1]);
      return (
        <button
          key={`${token}-${index}`}
          type="button"
          onClick={() => onCitationClick?.(rank)}
          className="mx-0.5 inline-flex rounded bg-primary-subtle px-1.5 py-0.5 text-[0.78em] font-semibold text-primary hover:bg-primary/15"
          title={`Afficher la source S${rank}`}
        >
          S{rank}
        </button>
      );
    }
    return token;
  });
}

export function MarkdownContent({
  content,
  className = "",
  onCitationClick,
}: MarkdownContentProps) {
  const blocks = parseMarkdownBlocks(content);

  return (
    <div className={`space-y-3 text-sm leading-6 text-muted-foreground ${className}`}>
      {blocks.map((block, index) => {
        if (block.type === "heading") {
          const headingClass =
            block.level === 1
              ? "text-base"
              : block.level === 2
                ? "text-sm"
                : "text-xs uppercase tracking-wide";
          return (
            <p
              key={`heading-${index}`}
              className={`${headingClass} font-semibold text-foreground`}
            >
              {renderInline(block.text, onCitationClick)}
            </p>
          );
        }

        if (block.type === "paragraph") {
          return (
            <p key={`paragraph-${index}`} className="whitespace-pre-wrap break-words">
              {block.lines.map((line, lineIndex) => (
                <span key={`${line}-${lineIndex}`}>
                  {lineIndex > 0 ? <br /> : null}
                  {renderInline(line, onCitationClick)}
                </span>
              ))}
            </p>
          );
        }

        if (block.type === "unordered-list" || block.type === "ordered-list") {
          const List = block.type === "unordered-list" ? "ul" : "ol";
          return (
            <List
              key={`list-${index}`}
              className={
                block.type === "unordered-list"
                  ? "list-disc space-y-1 pl-5"
                  : "list-decimal space-y-1 pl-5"
              }
            >
              {block.items.map((item, itemIndex) => (
                <li key={`${item}-${itemIndex}`}>
                  {renderInline(item, onCitationClick)}
                </li>
              ))}
            </List>
          );
        }

        return (
          <div key={`table-${index}`} className="overflow-x-auto rounded-xl border border-border">
            <table className="min-w-full border-collapse text-left text-xs">
              <thead className="bg-muted/80 text-foreground">
                <tr>
                  {block.headers.map((header, headerIndex) => (
                    <th
                      key={`${header}-${headerIndex}`}
                      scope="col"
                      className="whitespace-nowrap border-b border-border px-3 py-2.5 font-semibold"
                    >
                      {renderInline(header || "—", onCitationClick)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-border bg-surface">
                {block.rows.map((row, rowIndex) => (
                  <tr key={`row-${rowIndex}`} className="align-top">
                    {block.headers.map((_, cellIndex) => (
                      <td
                        key={`cell-${rowIndex}-${cellIndex}`}
                        className="min-w-32 px-3 py-2.5 leading-5"
                      >
                        {renderInline(row[cellIndex] || "—", onCitationClick)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      })}
    </div>
  );
}
