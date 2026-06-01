# ocr-pipeline

Scanned-PDF → structured-JSON OCR pipeline for the UPSC agent, powered by
[Mistral Document AI](https://docs.mistral.ai/capabilities/OCR/) (`mistral-ocr-latest`).

## What it does

Turns a scanned UPSC question book into structured questions, OCR-ing only the
pages you actually need:

1. **Select pages (browser, no server)** — open `web/page_selector.html`, upload any
   PDF, tick the pages worth OCR-ing, and download those pages as a single trimmed PDF.
   The API key never touches the browser.
2. **OCR + extract (one command)** — drop the trimmed PDF in `input/` and run
   `python main.py run …`. It OCRs the (small) PDF via Mistral and parses the text into
   a `<name>_questions.json` with one record per question (text, year, paper, marks, topic).

## Setup

```powershell
# 1. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Add your API key
copy .env.example .env
#   then edit .env and set MISTRAL_API_KEY=...
```

Get an API key from the [Mistral console](https://console.mistral.ai/) → API Keys.

## Workflow

**1. Select pages in the browser.** Open `web/page_selector.html` (double-click it):

- Click **Upload PDF**, pick e.g. `sociology.pdf`.
- Tick the pages with questions (use Select-all / Clear / the `19-131, 5` range box).
- Click **Download selected pages** → saves `sociology_selected.pdf`.
- Move that file into `input/`.

> If your browser blocks the local PDF worker (some Chrome setups), serve the folder
> instead: `python -m http.server` inside `web/`, then open `http://localhost:8000/page_selector.html`.

**2. OCR + extract in one command:**

```powershell
python main.py run input\sociology_selected.pdf
#   -> output\sociology_selected.json            (OCR)
#   -> output\sociology_selected_questions.json  (structured questions)
#   add --no-llm for rule-based extraction only
```

Or run the stages separately:

```powershell
python main.py ocr     input\sociology_selected.pdf   # -> output\sociology_selected.json
python main.py extract output\sociology_selected.json # -> ..._questions.json
python main.py -h                                      # full command help
```

## Output shapes

`output/<name>.json` (OCR):

```json
{
  "source_file": "sociology.pdf",
  "model": "mistral-ocr-latest",
  "page_count": 12,
  "full_text": "concatenated markdown of all pages",
  "pages": [{ "index": 11, "markdown": "...", "dimensions": {...}, "image_count": 0 }]
}
```

`output/<name>_questions.json` (extraction):

```json
{
  "source_file": "sociology.pdf",
  "question_count": 1508,
  "counts": { "rule_based": 1508, "llm_recovered": 0 },
  "by_year": { "1980": 1, "...": 0, "2025": 56 },
  "questions": [
    {
      "question_text": "What is common sense? How are common knowledge and sociology related? Explain.",
      "year": 2025, "paper": "I", "question_no": "1a", "marks": 10,
      "word_limit": null, "topic": "1. Sociology - The Discipline",
      "source_page": 11, "raw_code": "(25/1/1a/10)", "method": "rule"
    }
  ]
}
```

Each PYQ ends with a code `(year/paper/question-no/[words/]marks)` — the rule-based
parser reads this directly; the Mistral LLM fallback recovers questions whose code
was garbled by OCR.

## Project layout

```
ocr-pipeline/
├── main.py            # CLI: run | ocr | extract
├── requirements.txt
├── .env.example       # copy to .env, add MISTRAL_API_KEY
├── input/             # drop trimmed PDFs here
├── output/            # JSON results land here
├── web/
│   ├── page_selector.html  # browser tool: upload PDF -> pick pages -> trimmed PDF
│   └── vendor/             # PDF.js + pdf-lib (vendored, offline)
└── src/
    ├── config.py      # env / settings
    ├── ocr.py         # Mistral OCR client wrapper (supports page subset)
    ├── pipeline.py    # PDF -> OCR -> JSON orchestration
    └── extract.py     # OCR JSON -> structured questions
```
