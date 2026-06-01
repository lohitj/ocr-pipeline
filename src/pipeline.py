"""Orchestration: scanned PDF -> Mistral OCR -> structured JSON on disk."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from . import config
from .ocr import MistralOCR


def _page_to_dict(page) -> dict:
    """Normalise a single SDK page object into a plain dict."""
    dims = getattr(page, "dimensions", None)
    return {
        "index": getattr(page, "index", None),
        "markdown": getattr(page, "markdown", "") or "",
        "dimensions": {
            "dpi": getattr(dims, "dpi", None),
            "height": getattr(dims, "height", None),
            "width": getattr(dims, "width", None),
        }
        if dims is not None
        else None,
        "image_count": len(getattr(page, "images", []) or []),
    }


def load_selection(selection_path: Path) -> list[int]:
    """Read a selection file exported from the preview HTML; return 0-based page indices."""
    data = json.loads(Path(selection_path).read_text(encoding="utf-8"))
    pages = data.get("pages", [])
    if not isinstance(pages, list) or not all(isinstance(p, int) for p in pages):
        raise ValueError(f"{selection_path} has no valid integer 'pages' list.")
    return sorted(set(pages))


def build_document(source_pdf: Path, response) -> dict:
    """Assemble the structured-JSON document from an OCR response."""
    pages = [_page_to_dict(p) for p in getattr(response, "pages", []) or []]
    usage = getattr(response, "usage_info", None)
    return {
        "source_file": Path(source_pdf).name,
        "model": getattr(response, "model", config.OCR_MODEL),
        "processed_at": datetime.now(timezone.utc).isoformat(),
        "page_count": len(pages),
        "usage": {
            "pages_processed": getattr(usage, "pages_processed", None),
            "doc_size_bytes": getattr(usage, "doc_size_bytes", None),
        }
        if usage is not None
        else None,
        "full_text": "\n\n".join(p["markdown"] for p in pages).strip(),
        "pages": pages,
    }


def process_pdf(
    pdf_path: Path,
    output_dir: Path | None = None,
    ocr: MistralOCR | None = None,
    pages: list[int] | None = None,
) -> Path:
    """OCR one PDF and write `<name>.json` to the output dir. Returns the JSON path.

    `pages` optionally restricts OCR to the given 0-based page indices.
    """
    pdf_path = Path(pdf_path)
    output_dir = Path(output_dir or config.OUTPUT_DIR)
    output_dir.mkdir(parents=True, exist_ok=True)

    ocr = ocr or MistralOCR()
    response = ocr.process_pdf(pdf_path, pages=pages)
    document = build_document(pdf_path, response)

    out_path = output_dir / f"{pdf_path.stem}.json"
    out_path.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


def process_directory(input_dir: Path | None = None, output_dir: Path | None = None) -> list[Path]:
    """OCR every PDF in `input_dir`. Returns the list of written JSON paths."""
    input_dir = Path(input_dir or config.INPUT_DIR)
    pdfs = sorted(input_dir.glob("*.pdf"))
    if not pdfs:
        return []

    ocr = MistralOCR()  # reuse one client across files
    written: list[Path] = []
    for pdf in pdfs:
        print(f"[ocr] processing {pdf.name} ...")
        out = process_pdf(pdf, output_dir=output_dir, ocr=ocr)
        print(f"[ocr]   -> {out}")
        written.append(out)
    return written
