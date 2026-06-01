"""Thin wrapper around the Mistral Document AI OCR API.

Uploads a PDF, requests a signed URL, then runs `mistral-ocr-latest` over it.
Returns the raw OCR response object from the Mistral SDK.
"""
from __future__ import annotations

from pathlib import Path

from mistralai import Mistral

from . import config


class MistralOCR:
    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.model = model or config.OCR_MODEL
        self.client = Mistral(api_key=api_key or config.require_api_key())

    def process_pdf(self, pdf_path: Path, pages: list[int] | None = None, include_images: bool = False):
        """Run OCR on a PDF and return the SDK OCR response.

        `pages` is an optional list of 0-based page indices; when given, only those
        pages are processed (and billed). Returned pages keep their original index.
        """
        pdf_path = Path(pdf_path)
        if not pdf_path.exists():
            raise FileNotFoundError(f"PDF not found: {pdf_path}")

        # 1) Upload the file for OCR processing.
        with pdf_path.open("rb") as fh:
            uploaded = self.client.files.upload(
                file={"file_name": pdf_path.name, "content": fh.read()},
                purpose="ocr",
            )

        # 2) Get a short-lived signed URL the OCR model can read from.
        signed = self.client.files.get_signed_url(file_id=uploaded.id)

        # 3) Run OCR (optionally restricted to selected pages).
        kwargs = {
            "model": self.model,
            "document": {"type": "document_url", "document_url": signed.url},
            "include_image_base64": include_images,
        }
        if pages:
            kwargs["pages"] = sorted(set(pages))
        response = self.client.ocr.process(**kwargs)
        return response
