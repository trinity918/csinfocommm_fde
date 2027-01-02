"""Read one monthly record per PDF page and keep its human-checkable sources."""

import csv
import io
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path
from time import monotonic

import pymupdf as pdf

MAX_PAGES = 12  # per PDF; the single page limit for uploads and evaluation


class DocumentTimeout(ValueError):
    """An upload exceeded its shared document extraction time budget."""


def _remaining(deadline):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise DocumentTimeout(
            "Document processing took too long. Upload fewer scans or use text PDFs."
        )
    return remaining


def _ocr(page, deadline):
    command = os.environ.get("TESSERACT_CMD") or "tesseract"
    args = [command]
    if os.name == "nt" and Path(command).name.lower() in {"wsl", "wsl.exe"}:
        args += ["-e", "tesseract"]
    if page.rect.get_area() * (240 / 72) ** 2 > 12_000_000:
        raise ValueError("Page exceeds the OCR rendering limit.")
    pix = page.get_pixmap(dpi=240, colorspace=pdf.csGRAY)
    content = pix.tobytes("png")
    try:
        output = subprocess.run(
            [*args, "stdin", "stdout", "-l", "eng+hin", "--psm", "6", "tsv"],
            input=content,
            capture_output=True,
            timeout=min(25, _remaining(deadline)) if deadline is not None else 25,
            check=True,
        ).stdout.decode("utf8")
    except subprocess.TimeoutExpired as exc:
        if deadline is not None:
            raise DocumentTimeout(
                "Document processing took too long. Upload fewer scans or use text PDFs."
            ) from exc
        raise ValueError("OCR timed out. Try a text PDF.") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(
            "OCR unavailable or timed out. Check Tesseract and the English and Hindi language packs."
        ) from exc
    words = []
    for item in csv.DictReader(
        io.StringIO(output), delimiter="\t", quoting=csv.QUOTE_NONE
    ):
        if item["level"] == "5" and item["text"]:
            x, y, w, h = (int(item[k]) for k in ("left", "top", "width", "height"))
            words.append(
                (pdf.Rect(x, y, x + w, y + h), item["text"], float(item["conf"]) / 100)
            )
    return words, pix.width, pix.height


def _spans(page, doc_id, deadline):
    raw = page.get_text("words")
    scanned = not raw
    if scanned:
        words, width, height = _ocr(page, deadline)
    else:
        words = [
            (pdf.Rect(word[:4]) * page.rotation_matrix, word[4], 1.0) for word in raw
        ]
        width, height = page.rect.width, page.rect.height
    if len(words) > 5000:
        raise ValueError("Too many words on one page.")
    # PDF tables frequently expose each cell as a different text block.
    lines = []
    for rect, text, confidence in sorted(words, key=lambda w: w[0].y0 + w[0].y1):
        center = (rect.y0 + rect.y1) / 2
        if not lines or center - lines[-1][0] > 0.45 * rect.height:
            lines.append((center, []))
        lines[-1][1].append((rect, text, confidence))
    spans = []
    number = page.number + 1
    for index, (_, group) in enumerate(lines, 1):
        box = pdf.Rect()
        for rect, _, _ in group:
            box |= rect
        bbox = [box.x0 / width, box.y0 / height, box.x1 / width, box.y1 / height]
        spans.append(
            {
                "id": f"{doc_id}:p{number}:l{index}",
                "doc_id": doc_id,
                "page": number,
                "text": " ".join(w[1] for w in sorted(group, key=lambda w: w[0].x0)),
                "bbox": [round(min(1, max(0, x)), 6) for x in bbox],
                "ocr": scanned,
                "confidence": round(min(w[2] for w in group), 3),
            }
        )
    return spans


def _amount(raw):
    raw = re.sub(r"^(?:INR|Rs\.?|₹)\s*", "", raw, flags=re.IGNORECASE)
    if not re.fullmatch(
        r"[+-]?(?:\d{1,12}|\d{1,3}(?:,\d{3}){1,3}|\d{1,2}(?:,\d{2}){1,3},\d{3})(?:\.\d{1,2})?",
        raw,
    ):
        raise ValueError("Unrecognized amount.")
    return float(raw.replace(",", ""))


def _date(text):
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, pattern).date().isoformat()
        except ValueError:
            continue
    raise ValueError("Invalid date.")


def _transaction(span, columns):
    cells = span["text"].split()
    n = len(columns)
    if len(cells) < n + 2:
        raise ValueError("Incomplete transaction.")
    values = dict(zip(columns, cells[-n:], strict=True))
    if "amount" in values:
        amount = _amount(values["amount"])
    else:
        debit, credit = (
            0 if values[k] in {"-", "—"} else _amount(values[k])
            for k in ("debit", "credit")
        )
        if min(debit, credit) < 0 or bool(debit) == bool(credit):
            raise ValueError("Ambiguous debit and credit.")
        amount = credit - debit
    return {
        "id": span["id"],
        "date": _date(cells[0]),
        "description": " ".join(cells[1:-n]),
        "amount": amount,
        "balance": _amount(values["balance"]),
    }


def _record(spans, record_id):
    sources = {}

    def field(key, pattern):
        matches = [
            (s["id"], m[1])
            for s in spans
            if (
                m := re.fullmatch(
                    rf"(?:{pattern})\s*[:：]\s*(.+)", s["text"], re.IGNORECASE
                )
            )
        ]
        if len(matches) != 1:
            raise ValueError(f"Missing or ambiguous {key} field.")
        sources[key], value = matches[0]
        return value.strip()

    applicant = field(
        "applicant",
        r"account holder|customer name|employee(?: name)?|staff name|name|कर्मचारी",
    )
    common = {"id": record_id, "applicant": applicant, "sources": sources, "issues": []}
    if any(
        re.match(
            r"(?:pay month|salary month|वेतन माह|net pay|net salary|take home|शुद्ध वेतन)\b",
            s["text"],
            re.IGNORECASE,
        )
        for s in spans
    ):
        month = field("month", r"pay month|salary month|वेतन माह")
        gross = _amount(
            field("gross", r"gross earnings|gross salary|gross pay|सकल वेतन")
        )
        deductions = _amount(field("deductions", r"(?:total )?deductions|कटौती"))
        net = _amount(field("net", r"net pay|net salary|take home|शुद्ध वेतन"))
        try:
            month = datetime.strptime(month, "%Y-%m").strftime("%Y-%m")
        except ValueError as exc:
            raise ValueError("Invalid salary month. Expected YYYY-MM.") from exc
        return dict(
            **common,
            kind="slip",
            month=month,
            gross=gross,
            deductions=deductions,
            net=net,
        )

    period = field("period", r"(?:statement )?period")
    dates = re.split(r"\s+(?:to|-|through)\s+", period, flags=re.IGNORECASE)
    if len(dates) != 2:
        raise ValueError("Expected start and end dates for the statement period.")
    start, end = map(_date, dates)
    opening = _amount(field("opening", r"opening balance|balance brought forward"))
    closing = _amount(field("closing", r"closing balance|balance carried forward"))
    headers = [
        (i, m[1])
        for i, s in enumerate(spans)
        if (
            m := re.fullmatch(
                r"(?:posting )?date (?:memo|narration|description|particulars) (debit credit|credit debit|amount) (?:running )?balance",
                s["text"],
                re.IGNORECASE,
            )
        )
    ]
    if len(headers) != 1:
        raise ValueError("Unsupported transaction columns.")
    first, title = headers[0]
    columns = title.lower().split() + ["balance"]
    last = next(i for i, s in enumerate(spans) if s["id"] == sources["closing"])
    if last <= first + 1:
        raise ValueError("Missing transaction rows.")
    rows = [_transaction(s, columns) for s in spans[first + 1 : last]]
    return dict(
        **common,
        kind="statement",
        month=start[:7],
        start=start,
        end=end,
        opening=opening,
        closing=closing,
        rows=rows,
    )


SLIP_WORDS = re.compile(
    r"pay month|salary month|वेतन माह|net pay|net salary|take home|शुद्ध वेतन", re.I
)
SLIP_MONTH = re.compile(r"(?:pay month|salary month|वेतन माह)\s*[:：]\s*(\d{4}-\d{2})\b", re.I)
PERIOD = re.compile(r"(?:statement )?period\s*[:：]\s*(.+?)\s+(?:to|-|through)\s+", re.I)


def _identify(spans):
    """Best-effort kind and month of a page that failed to parse, for display
    only: "this looks like the Oct 2026 statement". Never produces a record."""
    text = [s["text"] for s in spans]
    if any(SLIP_WORDS.search(t) for t in text):
        kind = "slip"
        months = {m[1] for t in text if (m := SLIP_MONTH.search(t))}
    elif any(PERIOD.search(t) for t in text):
        kind = "statement"
        months = set()
        for t in text:
            if m := PERIOD.search(t):
                try:
                    months.add(_date(m[1])[:7])
                except ValueError:
                    pass
    else:
        return {"kind": None, "month": None}
    return {"kind": kind, "month": months.pop() if len(months) == 1 else None}


def extract(content: bytes, doc_id: str, filename: str, *, deadline=None) -> dict:
    """Return linked records and page warnings. A failed page never yields partial rows."""
    if not content.startswith(b"%PDF-"):
        raise ValueError("Expected a PDF file.")
    try:
        doc = pdf.open(stream=content, filetype="pdf")
    except (ValueError, RuntimeError) as exc:
        raise ValueError("Unreadable PDF file.") from exc
    with doc:
        if doc.needs_pass or not 1 <= len(doc) <= MAX_PAGES:
            raise ValueError(f"Provide an unencrypted PDF with 1–{MAX_PAGES} pages.")
        result = {
            "doc_id": doc_id,
            "filename": filename,
            "pages": len(doc),
            "spans": [],
            "records": [],
            "warnings": [],
        }
        for page in doc:
            spans = []
            try:
                if deadline is not None:
                    _remaining(deadline)
                spans = _spans(page, doc_id, deadline)
                result["spans"].extend(spans)
                result["records"].append(_record(spans, f"{doc_id}:p{page.number + 1}"))
                continue
            except DocumentTimeout:
                raise
            except ValueError as exc:
                result["warnings"].append(f"{filename}, page {page.number + 1}: {exc}")
            except RuntimeError:
                result["warnings"].append(
                    f"{filename}, page {page.number + 1}: PDF rendering failed."
                )
            # Pages that could not be read, with what they appear to be.
            result.setdefault("unread", []).append(
                {"page": page.number + 1, **_identify(spans)}
            )
        return result
