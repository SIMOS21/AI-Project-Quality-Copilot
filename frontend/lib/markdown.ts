export type MarkdownBlock =
  | { type: "heading"; level: 1 | 2 | 3; text: string }
  | { type: "paragraph"; lines: string[] }
  | { type: "unordered-list"; items: string[] }
  | { type: "ordered-list"; items: string[] }
  | { type: "table"; headers: string[]; rows: string[][] };

const TABLE_SEPARATOR_CELL = /^:?[\-–—_]{1,}:?$/;

function normalizeLine(line: string): string {
  return line
    .replace(/[¦｜]/g, "|")
    .replace(/[\u200B-\u200D\uFEFF]/g, "")
    .replace(/\u00A0/g, " ")
    .trim();
}

function splitTableRow(line: string): string[] {
  const normalized = normalizeLine(line).replace(/^\|+/, "").replace(/\|+$/, "");
  return normalized.split("|").map((cell) => cell.trim());
}

function pipeCount(line: string): number {
  return (normalizeLine(line).match(/\|/g) ?? []).length;
}

function looksLikeTableRow(line: string): boolean {
  const normalized = normalizeLine(line);
  if (pipeCount(normalized) < 2) return false;
  const cells = splitTableRow(normalized);
  return cells.length >= 2 && cells.some((cell) => cell.length > 0);
}

function isTableSeparator(line: string): boolean {
  if (!looksLikeTableRow(line)) return false;
  const nonEmptyCells = splitTableRow(line).filter(Boolean);
  return nonEmptyCells.length > 0
    && nonEmptyCells.every((cell) => TABLE_SEPARATOR_CELL.test(cell.replace(/\s+/g, "")));
}

function isTableStart(lines: string[], index: number): boolean {
  const current = normalizeLine(lines[index] ?? "");
  const next = normalizeLine(lines[index + 1] ?? "");
  if (!looksLikeTableRow(current)) return false;
  return isTableSeparator(next) || looksLikeTableRow(next);
}

function normalizeCellCount(row: string[], columnCount: number): string[] {
  if (row.length === columnCount) return row;
  if (row.length < columnCount) {
    return [...row, ...Array.from({ length: columnCount - row.length }, () => "")];
  }
  return [...row.slice(0, columnCount - 1), row.slice(columnCount - 1).join(" | ")];
}

function parseInlineTable(line: string): Extract<MarkdownBlock, { type: "table" }> | null {
  if (pipeCount(line) < 6) return null;

  const cells = normalizeLine(line)
    .split("|")
    .map((cell) => cell.trim())
    .filter(Boolean);

  let separatorStart = -1;
  let separatorLength = 0;
  let currentStart = -1;
  let currentLength = 0;

  cells.forEach((cell, cellIndex) => {
    const isSeparator = TABLE_SEPARATOR_CELL.test(cell.replace(/\s+/g, ""));
    if (isSeparator) {
      if (currentLength === 0) currentStart = cellIndex;
      currentLength += 1;
      if (currentLength > separatorLength) {
        separatorStart = currentStart;
        separatorLength = currentLength;
      }
    } else {
      currentStart = -1;
      currentLength = 0;
    }
  });

  if (separatorStart < 2 || separatorLength < 2) return null;
  const headerCandidates = cells.slice(0, separatorStart);
  if (headerCandidates.length < separatorLength) return null;

  const headers = headerCandidates.slice(-separatorLength);
  const rowCells = cells.slice(separatorStart + separatorLength);
  if (rowCells.length < separatorLength) return null;

  const rows: string[][] = [];
  for (let index = 0; index < rowCells.length; index += separatorLength) {
    const row = rowCells.slice(index, index + separatorLength);
    if (row.length === separatorLength) rows.push(row);
  }

  return rows.length ? { type: "table", headers, rows } : null;
}

export function parseMarkdownBlocks(content: string): MarkdownBlock[] {
  const normalizedContent = content
    .replace(/\\r\\n|\\n|\\r/g, "\n")
    .replace(/\r\n?/g, "\n");
  const lines = normalizedContent.split("\n");
  const blocks: MarkdownBlock[] = [];
  let index = 0;

  while (index < lines.length) {
    const line = normalizeLine(lines[index] ?? "");

    if (!line) {
      index += 1;
      continue;
    }

    const inlineTable = parseInlineTable(line);
    if (inlineTable) {
      blocks.push(inlineTable);
      index += 1;
      continue;
    }

    const heading = /^(#{1,3})\s+(.+)$/.exec(line);
    if (heading) {
      const marker = heading[1] ?? "#";
      const headingText = heading[2] ?? "";
      blocks.push({
        type: "heading",
        level: marker.length as 1 | 2 | 3,
        text: headingText.trim(),
      });
      index += 1;
      continue;
    }

    if (isTableStart(lines, index)) {
      const headers = splitTableRow(line);
      const columnCount = Math.max(headers.length, 2);
      const rows: string[][] = [];
      index += 1;

      if (index < lines.length && isTableSeparator(lines[index] ?? "")) {
        index += 1;
      }

      while (index < lines.length) {
        const candidate = normalizeLine(lines[index] ?? "");
        if (!candidate || !looksLikeTableRow(candidate)) break;
        if (!isTableSeparator(candidate)) {
          rows.push(normalizeCellCount(splitTableRow(candidate), columnCount));
        }
        index += 1;
      }

      blocks.push({
        type: "table",
        headers: normalizeCellCount(headers, columnCount),
        rows,
      });
      continue;
    }

    if (/^[-*+]\s+/.test(line)) {
      const items: string[] = [];
      while (index < lines.length) {
        const match = /^[-*+]\s+(.+)$/.exec(normalizeLine(lines[index] ?? ""));
        if (!match) break;
        items.push((match[1] ?? "").trim());
        index += 1;
      }
      blocks.push({ type: "unordered-list", items });
      continue;
    }

    if (/^\d+[.)]\s+/.test(line)) {
      const items: string[] = [];
      while (index < lines.length) {
        const match = /^\d+[.)]\s+(.+)$/.exec(normalizeLine(lines[index] ?? ""));
        if (!match) break;
        items.push((match[1] ?? "").trim());
        index += 1;
      }
      blocks.push({ type: "ordered-list", items });
      continue;
    }

    const paragraphLines: string[] = [line];
    index += 1;
    while (index < lines.length) {
      const candidate = normalizeLine(lines[index] ?? "");
      if (!candidate) break;
      if (/^(#{1,3})\s+/.test(candidate)) break;
      if (/^[-*+]\s+/.test(candidate) || /^\d+[.)]\s+/.test(candidate)) break;
      if (isTableStart(lines, index)) break;
      paragraphLines.push(candidate);
      index += 1;
    }
    blocks.push({ type: "paragraph", lines: paragraphLines });
  }

  return blocks;
}
