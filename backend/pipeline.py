"""Synthetic input checks and evidence matching shared by service and evaluation."""

import hashlib
import threading
from time import monotonic

import pymupdf

from .documents import DocumentTimeout, extract
from .engine import assess
from .inference import screen

# MuPDF's shared context cannot be used concurrently across threads.
pdf_lock = threading.Lock()
EXTRACTION_SECONDS = 25


def read_files(files):
    docs, images, seen = [], [], set()
    with pdf_lock:
        deadline = monotonic() + EXTRACTION_SECONDS
        for n, (name, content) in enumerate(files):
            digest = hashlib.sha256(content).hexdigest()
            if digest in seen:
                raise ValueError(
                    f"{name} is identical to another attached file. Remove the duplicate."
                )
            seen.add(digest)
            if not content.startswith(b"%PDF-"):
                raise ValueError(f"{name} is not a PDF file. Only PDF documents are supported.")
            try:
                # extract() enforces encryption and the page limit.
                try:
                    doc = extract(content, f"d{n}", name, deadline=deadline)
                except DocumentTimeout:
                    raise
                except ValueError as exc:
                    raise ValueError(f"{name}: {exc}") from exc
                with pymupdf.open(stream=content, filetype="pdf") as pdf:
                    doc.update(verified=[], sha256=digest)
                    for page in pdf:
                        spans = [
                            s for s in doc["spans"] if s["page"] == page.number + 1
                        ]
                        if not any(
                            "SYNTHETIC SAMPLE" in s["text"].upper() for s in spans
                        ):
                            raise ValueError(
                                f"{name}, page {page.number + 1} does not show the "
                                "SYNTHETIC SAMPLE marker, or the scan is too faint to "
                                "read. Only synthetic sample documents can be analysed."
                            )
                        # Only send individual scanned pay field crops, never a full page.
                        allowed = {
                            r["sources"].get(k)
                            for r in doc["records"]
                            if r["kind"] == "slip"
                            for k in ("gross", "deductions", "net")
                        }
                        for s in spans:
                            if s["ocr"] and s["id"] in allowed and len(images) < 9:
                                clip = pymupdf.Rect(s["bbox"]) * pymupdf.Rect(
                                    0, 0, 1, 1
                                ).torect(page.rect)
                                if 0 < clip.width <= 1200 and 0 < clip.height <= 100:
                                    images.append(
                                        page.get_pixmap(clip=clip, dpi=144).tobytes(
                                            "png"
                                        )
                                    )
                    docs.append(doc)
            except (RuntimeError, pymupdf.FileDataError) as e:
                raise ValueError(f"{name} could not be read as a PDF.") from e
    if not any(d["records"] for d in docs):
        raise ValueError(
            "No bank statement or salary slip could be read from these files. Check "
            "that they are the applicant's statements and salary slips in PDF form."
        )
    return docs, images


def analyze(router, docs, images, terms, cache=True):
    # Untrusted text never reaches a model and always becomes a visible issue.
    for doc, warning in screen(docs):
        if warning not in doc["warnings"]:
            doc["warnings"].append(warning)
    result = router.infer(docs, images, cache=cache)
    selections = iter(result["net"])
    for doc in docs:
        for record in doc["records"]:
            if record["kind"] == "slip" and next(selections) != record["sources"].get(
                "net"
            ):
                doc["warnings"].append(
                    f"Model and document parser disagree on net pay for {record['month']}."
                )
    return {**result, "result": assess(docs, result["labels"], terms)}
