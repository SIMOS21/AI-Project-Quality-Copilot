"""XLSX sheet and row extraction."""

from pathlib import Path

from openpyxl import load_workbook

from app.processing.base import ExtractedUnit, ExtractionResult
from app.processing.errors import NoExtractableContentError, ProcessingLimitExceededError
from app.processing.normalization import normalize_cell_value


class XlsxExtractor:
    name = "openpyxl"
    version = "1"

    def __init__(self, *, max_sheets: int, max_rows: int) -> None:
        self.max_sheets = max_sheets
        self.max_rows = max_rows

    def extract(self, path: Path) -> ExtractionResult:
        try:
            workbook = load_workbook(path, read_only=True, data_only=True)
        except Exception as exc:
            raise NoExtractableContentError() from exc
        try:
            if len(workbook.worksheets) > self.max_sheets:
                raise ProcessingLimitExceededError()
            units: list[ExtractedUnit] = []
            total_rows = 0
            non_empty_rows = 0
            for sheet in workbook.worksheets:
                sheet_rows: list[str] = []
                first_row: int | None = None
                last_row: int | None = None
                for row_index, row in enumerate(sheet.iter_rows(values_only=True), start=1):
                    total_rows += 1
                    if total_rows > self.max_rows:
                        raise ProcessingLimitExceededError()
                    values = [normalize_cell_value(value) for value in row]
                    while values and values[-1] == "":
                        values.pop()
                    if not any(values):
                        continue
                    non_empty_rows += 1
                    first_row = first_row or row_index
                    last_row = row_index
                    sheet_rows.append("\t".join(values))
                # Cell values are normalized individually; preserve tab-separated columns.
                text = "\n".join(sheet_rows).strip()
                if text:
                    units.append(
                        ExtractedUnit(
                            text=text,
                            source_kind="sheet",
                            sheet_name=sheet.title,
                            section_title=sheet.title,
                            metadata={
                                "first_row": first_row,
                                "last_row": last_row,
                                "non_empty_row_count": len(sheet_rows),
                                "sheet_state": sheet.sheet_state,
                            },
                        )
                    )
            if not units:
                raise NoExtractableContentError()
            return ExtractionResult(
                units=units,
                metadata={
                    "format": "xlsx",
                    "sheet_count": len(workbook.worksheets),
                    "row_count": total_rows,
                    "non_empty_row_count": non_empty_rows,
                },
            )
        finally:
            workbook.close()
