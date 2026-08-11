"""Professional exports for grounded chat answers."""

from __future__ import annotations

import html
import io
import re
import uuid
from dataclasses import dataclass

import fitz
from docx import Document as WordDocument
from docx.shared import Inches, Pt
from sqlalchemy.orm import Session

from app.models.chat import ChatMessageRole
from app.models.user import User
from app.repositories.chat_repository import ChatRepository
from app.services.chat_service import ChatConversationNotFoundError
from app.services.project_service import get_project

_MARKDOWN_RE = re.compile(r"(^|\s)(#{1,3}|[-*+] |\d+[.)] )")


@dataclass(frozen=True)
class ChatExportFile:
    filename: str
    media_type: str
    content: bytes


def _clean_markdown(value: str) -> str:
    text = value.replace("**", "").replace("`", "")
    text = re.sub(r"^#{1,3}\s+", "", text, flags=re.MULTILINE)
    return text.strip()


def _export_docx(project_name: str, content: str, citations: list) -> bytes:
    document = WordDocument()
    section = document.sections[0]
    section.top_margin = Inches(0.65)
    section.bottom_margin = Inches(0.65)
    section.left_margin = Inches(0.7)
    section.right_margin = Inches(0.7)
    document.add_heading("Analyse AI Project Quality Copilot", 0)
    document.add_paragraph(project_name, style="Subtitle")

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("### "):
            document.add_heading(line[4:], level=3)
        elif line.startswith("## "):
            document.add_heading(line[3:], level=2)
        elif line.startswith("# "):
            document.add_heading(line[2:], level=1)
        elif re.match(r"^[-*+]\s+", line):
            document.add_paragraph(_clean_markdown(line[2:]), style="List Bullet")
        elif re.match(r"^\d+[.)]\s+", line):
            document.add_paragraph(
                _clean_markdown(re.sub(r"^\d+[.)]\s+", "", line)),
                style="List Number",
            )
        else:
            document.add_paragraph(_clean_markdown(line))

    document.add_heading("Sources vérifiées", level=1)
    table = document.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    headers = ["Source", "Document", "Localisation", "Extrait"]
    for index, label in enumerate(headers):
        table.rows[0].cells[index].text = label
    for citation in citations:
        row = table.add_row().cells
        location = (
            f"Page {citation.page_number}"
            if citation.page_number is not None
            else citation.section_title
            or citation.sheet_name
            or f"Chunk {citation.chunk_index + 1}"
        )
        row[0].text = f"S{citation.source_rank}"
        row[1].text = citation.filename
        row[2].text = location
        row[3].text = citation.quote[:700]
    for paragraph in document.paragraphs:
        for run in paragraph.runs:
            run.font.name = "Arial"
            run.font.size = Pt(10)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _export_pdf(project_name: str, content: str, citations: list) -> bytes:
    source_items = "".join(
        (
            f"<li><b>S{citation.source_rank} — {html.escape(citation.filename)}</b> "
            f"({html.escape(str(citation.page_number or citation.section_title or citation.sheet_name or 'source'))})"
            f"<br><small>{html.escape(citation.quote[:900])}</small></li>"
        )
        for citation in citations
    )
    body = html.escape(content).replace("\n", "<br>")
    markup = f"""
    <html><head><style>
    body {{ font-family: sans-serif; font-size: 10pt; line-height: 1.45; color: #172033; }}
    h1 {{ color: #1d4ed8; }} li {{ margin-bottom: 8px; }}
    .answer {{ margin-top: 18px; }}
    </style></head><body>
    <h1>Analyse AI Project Quality Copilot</h1>
    <h2>{html.escape(project_name)}</h2>
    <div class="answer">{body}</div>
    <h2>Sources vérifiées</h2><ol>{source_items}</ol>
    </body></html>
    """
    story = fitz.Story(markup)
    output = io.BytesIO()
    writer = fitz.DocumentWriter(output)
    mediabox = fitz.paper_rect("a4")
    content_rect = mediabox + (42, 48, -42, -48)

    def rectfn(_rect_num: int, _filled: bool):
        return mediabox, content_rect, None

    story.write(writer, rectfn)
    writer.close()
    return output.getvalue()


def export_chat_message(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    message_id: uuid.UUID,
    export_format: str,
) -> ChatExportFile:
    project = get_project(db, actor=actor, project_id=project_id)
    repo = ChatRepository(db)
    message = repo.get_message(project_id, message_id)
    if message is None or message.role != ChatMessageRole.ASSISTANT:
        raise ChatConversationNotFoundError()
    citations = repo.citations_for_messages([message.id]).get(message.id, [])
    safe_project = re.sub(r"[^A-Za-z0-9_-]+", "-", project.name).strip("-")[:70]
    if export_format == "docx":
        return ChatExportFile(
            filename=f"{safe_project}-analyse-{message.id}.docx",
            media_type=(
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            ),
            content=_export_docx(project.name, message.content, citations),
        )
    if export_format == "pdf":
        return ChatExportFile(
            filename=f"{safe_project}-analyse-{message.id}.pdf",
            media_type="application/pdf",
            content=_export_pdf(project.name, message.content, citations),
        )
    raise ValueError("unsupported export format")
