"""CLI for the UPSC OCR pipeline (Mistral Document AI).

Workflow:
    1. Open web/page_selector.html, upload a PDF, tick pages, download a trimmed PDF.
    2. Move the trimmed PDF into input/, then run one of:

    python main.py run input/sociology_selected.pdf
        -> output/sociology_selected.json + _questions.json  (OCR + extract in one step)

    python main.py ocr input/sociology_selected.pdf
        -> output/sociology_selected.json          (OCR only; --select for a page subset)

    python main.py extract output/sociology_selected.json
        -> output/sociology_selected_questions.json (structured questions)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src import config
from src.extract import extract_questions
from src.pipeline import load_selection, process_directory, process_pdf


def _cmd_run(args) -> int:
    """OCR a (trimmed) PDF, then extract questions from the result, in one step."""
    config.require_api_key()
    ocr_json = process_pdf(Path(args.pdf), output_dir=args.output)
    print(f"OCR -> {ocr_json}")
    questions = extract_questions(ocr_json, output_dir=args.output, use_llm=not args.no_llm)
    print(f"Questions -> {questions}")
    return 0


def _cmd_ocr(args) -> int:
    config.require_api_key()
    pages = load_selection(Path(args.select)) if args.select else None
    if args.pdf:
        if pages is not None:
            print(f"OCR-ing {len(pages)} selected page(s) of {Path(args.pdf).name} ...")
        out = process_pdf(Path(args.pdf), output_dir=args.output, pages=pages)
        print(f"Wrote {out}")
        return 0
    written = process_directory(output_dir=args.output)
    if not written:
        print(f"No PDFs found in {config.INPUT_DIR}. Drop scanned PDFs there and re-run.")
        return 0
    print(f"Done. Wrote {len(written)} JSON file(s).")
    return 0


def _cmd_extract(args) -> int:
    out = extract_questions(Path(args.ocr_json), output_dir=args.output, use_llm=not args.no_llm)
    print(f"Wrote {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="UPSC OCR pipeline (Mistral Document AI).")
    # Shared options available to every subcommand (e.g. `ocr ... -o dir`).
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-o", "--output", default=None, help="Output directory (default: ./output).")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", parents=[common], help="OCR a trimmed PDF and extract questions in one step.")
    p_run.add_argument("pdf", help="Path to the (trimmed) PDF from the page selector.")
    p_run.add_argument("--no-llm", action="store_true", help="Rule-based extraction only; skip LLM fallback.")
    p_run.set_defaults(func=_cmd_run)

    p_ocr = sub.add_parser("ocr", parents=[common], help="OCR a PDF (or the whole input dir) to structured JSON.")
    p_ocr.add_argument("pdf", nargs="?", help="PDF path. Omit to process every PDF in input/.")
    p_ocr.add_argument("--select", default=None, help="Optional selection JSON listing 0-based pages to OCR.")
    p_ocr.set_defaults(func=_cmd_ocr)

    p_ext = sub.add_parser("extract", parents=[common], help="Extract structured questions from an OCR JSON.")
    p_ext.add_argument("ocr_json", help="Path to an OCR output JSON (from the ocr step).")
    p_ext.add_argument("--no-llm", action="store_true", help="Rule-based only; skip LLM fallback.")
    p_ext.set_defaults(func=_cmd_extract)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (RuntimeError, FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
