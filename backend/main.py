"""Single-reviewer service with immutable source PDFs and optimistic case updates."""

import base64
import hmac
import json
import logging
import os
import re
import threading
import time
from collections import deque
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal
from uuid import uuid4

import sqlalchemy as sa
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .engine import _money, assess, emi
from .inference import LABELS, Router, Unavailable, configured, env_limit
from .pipeline import analyze, read_files

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data" / "samples"
try:
    from data.generate import SCENARIOS
except ImportError:  # the catalogue text is optional
    SCENARIOS = {}
MONEY_FIELDS = ("gross", "deductions", "net", "opening", "closing")
# Stored with every assessment version so a future reader can migrate old
# cases. Versions saved before this field existed are schema 1.
ASSESSMENT_SCHEMA = 2
metadata = sa.MetaData()
cases = sa.Table(
    "cases",
    metadata,
    sa.Column("id", sa.String, primary_key=True),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.Column("data", sa.JSON, nullable=False),
)
files = sa.Table(
    "pdfs",
    metadata,
    sa.Column("case_id", sa.String, primary_key=True),
    sa.Column("doc", sa.String, primary_key=True),
    sa.Column("content", sa.LargeBinary, nullable=False),
)
# Officer decisions are append-only. One decision per case revision. A later
# revision keeps older decisions in the history but marks them superseded.
decisions = sa.Table(
    "decisions",
    metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("case_id", sa.String, nullable=False, index=True),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.Column("final_decision", sa.String, nullable=False),
    sa.Column("draft_decision", sa.String, nullable=False),
    sa.Column("override", sa.Boolean, nullable=False),
    sa.Column("rationale", sa.String, nullable=False),
    sa.Column("integrity_override_reason", sa.String),
    sa.Column("open_issues", sa.Integer, nullable=False),
    sa.Column("officer", sa.String, nullable=False),
    sa.Column("recorded_at", sa.String, nullable=False),
    # Sanctioned terms and the server's re-assessment at them (approvals only).
    # Nullable: decisions recorded before these columns existed have none.
    sa.Column("approved_principal", sa.Float),
    sa.Column("approved_rate", sa.Float),
    sa.Column("approved_months", sa.Integer),
    sa.Column("approved_emi", sa.Float),
    sa.Column("approved_foir", sa.Float),
    # The engine's POL-002 observed text at those terms, e.g. "> 50.00%".
    sa.Column("approved_foir_display", sa.String),
    sa.Column("approved_decision", sa.String),
    # A policy deviation: a Reject-effect rule still fails at the approved terms.
    sa.Column("deviation", sa.Boolean),
    sa.Column("deviation_rules", sa.JSON),
    sa.Column("deviation_acknowledged", sa.Boolean),
    # Every rule at the approved terms, for the note's "At the approved terms"
    # block: [{id, title, effect, status, observed, threshold}].
    sa.Column("approved_rules", sa.JSON),
    # A larger principal (needs confirmation) or a longer tenure (a neutral
    # note: it lowers the EMI) than the applicant asked for.
    sa.Column("principal_above_request", sa.Boolean),
    sa.Column("tenure_above_request", sa.Boolean),
    sa.UniqueConstraint("case_id", "revision"),
)


def migrate(db):
    """Add columns introduced after a database was created. Additive only."""
    present = {c["name"] for c in sa.inspect(db).get_columns("decisions")}
    with db.begin() as conn:
        for column in decisions.columns:
            if column.name not in present:
                kind = column.type.compile(dialect=db.dialect)
                conn.exec_driver_sql(
                    f'ALTER TABLE decisions ADD COLUMN "{column.name}" {kind}'
                )


class Terms(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra="forbid")
    principal: float = Field(gt=0, le=1e10)
    annual_rate: float = Field(ge=0, le=100)
    months: int = Field(ge=1, le=600)


class Scenario(Terms):
    policy_version: Literal["1.0", "2.0"] = "1.0"


class Edit(BaseModel):
    """One reviewer action that creates exactly one new revision.

    label "verified": confirm one scanned amount (row_id) or several (row_ids).
    label "corrected": replace one scanned amount with `value`; `field` picks
    "amount" or "balance" on a transaction line.
    Any transaction label: reclassify one transaction (row_id) or several with
    the same direction of payment (row_ids), under one reason.
    """
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    version: int = Field(ge=1)
    row_id: str | None = Field(default=None, min_length=1, max_length=120)
    row_ids: list[str] | None = Field(default=None, min_length=1, max_length=24)
    label: str
    reason: str = Field(min_length=3, max_length=500)
    value: float | None = Field(default=None, allow_inf_nan=False, ge=-1e12, le=1e12)
    field: Literal["amount", "balance"] | None = None
    # Required when the correction supersedes a recorded policy-deviation approval.
    supersede_acknowledged: bool = False

    @model_validator(mode="after")
    def one_target(self):
        if (self.row_id is None) == (self.row_ids is None):
            raise ValueError("Give row_id or row_ids, not both.")
        if self.row_ids is not None:
            if self.label == "corrected":
                raise ValueError("Correct one scanned amount at a time.")
            if len(set(self.row_ids)) != len(self.row_ids) or any(
                not 1 <= len(r) <= 120 for r in self.row_ids
            ):
                raise ValueError("List each source once.")
        if (self.value is not None) != (self.label == "corrected"):
            raise ValueError("A corrected amount needs a value, and only corrections take one.")
        if self.field is not None and self.label != "corrected":
            raise ValueError("field applies only to corrections.")
        return self

    @property
    def targets(self):
        return self.row_ids if self.row_ids is not None else [self.row_id]


def meaningful(text, minimum):
    """Enough characters and at least three distinct words."""
    text = " ".join(text.split())
    return len(text) >= minimum and len(set(text.casefold().split())) >= 3


class Decision(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    revision: int = Field(ge=1)
    final_decision: Literal["approve", "reject", "refer"]
    rationale: str = Field(min_length=3, max_length=2000)
    officer: str = Field(min_length=2, max_length=100)
    integrity_override_reason: str | None = Field(default=None, max_length=2000)
    # Sanctioned terms for an approval. Each defaults to the requested term.
    approved_principal: float | None = Field(
        default=None, gt=0, le=1e10, allow_inf_nan=False
    )
    approved_rate: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    approved_months: int | None = Field(default=None, ge=1, le=600, strict=True)
    deviation_acknowledged: bool = False
    # Confirms sanctioning a larger principal than requested.
    exceeds_acknowledged: bool = False


READING_UNAVAILABLE = (
    "Automatic reading is unavailable right now (the AI service is out of quota or "
    "not responding). Nothing was saved. Try again in a few minutes, or ask your "
    "administrator to check the service."
)

READING_LIMITED = (
    "This server has reached its own limit on automatic readings for now, to stay "
    "within the free AI quota. Nothing was saved. Wait a minute and try again; if it "
    "keeps happening, the daily limit is used up and analysis resumes tomorrow."
)

READING_NOT_SET_UP = (
    "Automatic reading is not set up on this server, so new applications cannot be "
    "analysed. Nothing was saved. Ask your administrator."
)

FIELD_RULES = {
    "principal": "Loan amount must be more than 0 and at most 10,000,000,000.",
    "annual_rate": "Annual interest rate must be between 0 and 100%.",
    "months": "Tenure must be a whole number of months from 1 to 600.",
    "approved_principal": "Approved principal must be more than 0 and at most 10,000,000,000.",
    "approved_rate": "Approved interest rate must be between 0 and 100%.",
    "approved_months": "Approved tenure must be a whole number of months from 1 to 600.",
    "rationale": "Give a rationale of 3 to 2,000 characters.",
    "officer": "Enter the officer name (2 to 100 characters).",
    "reason": "Give a review reason of 3 to 500 characters.",
    "policy_version": "Policy version must be 1.0 or 2.0.",
    "row_ids": "Select between 1 and 24 transactions.",
}


def validation_message(errors) -> str:
    """Field-named sentences instead of pydantic's error list."""
    messages = []
    for error in errors:
        if error.get("type") == "json_invalid":
            messages.append("The request body is not valid JSON.")
            continue
        # Field names only: drop "body" and list positions such as row_ids[3].
        loc = [
            str(part) for part in error.get("loc", ())
            if part != "body" and not isinstance(part, int)
        ]
        if loc and loc[-1] in FIELD_RULES:
            text = FIELD_RULES[loc[-1]]
        elif loc:
            text = f"{loc[-1].replace('_', ' ').capitalize()} is invalid."
        else:
            text = str(error.get("msg", "")).removeprefix("Value error, ")
        if text and text not in messages:
            messages.append(text)
    return " ".join(messages) or "The request was not accepted. Check the values."


def terms_error(exc: ValidationError) -> str:
    """Readable, field-named messages instead of pydantic's report format."""
    fields = dict.fromkeys(
        str(error["loc"][0]) for error in exc.errors() if error["loc"]
    )
    return " ".join(FIELD_RULES.get(f, f"{f} is invalid.") for f in fields)


CONTENT_SECURITY_POLICY = (
    "default-src 'self'; img-src 'self' blob: data:; style-src 'self' "
    "'unsafe-inline'; worker-src 'self' blob:; connect-src 'self'; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; "
    "frame-ancestors 'none'"
)


def secure(request, response):
    """Security headers for every response, including generated errors."""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = (
        "camera=(), microphone=(), geolocation=(), payment=()"
    )
    if request.headers.get("x-forwarded-proto") == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    return response


def now():
    return datetime.now(UTC).isoformat()


def apply_edit(case, edit):
    prior = case["versions"][-1]
    if edit.version != prior["number"]:
        raise HTTPException(409, "This case changed. Refresh before submitting.")
    docs = case["documents"]
    labels = prior["labels"].copy()

    def owner(source):
        doc = next((d for d in docs if any(s["id"] == source for s in d["spans"])), None)
        if not doc:
            raise HTTPException(422, "Select a source from this case.")
        return doc

    def scanned(doc, source):
        return any(s["id"] == source and s["ocr"] for s in doc["spans"])

    key = edit.targets[0]
    doc = owner(key)
    if edit.label == "verified":
        pending = [(owner(k), k) for k in edit.targets]
        for target_doc, source in pending:
            if source in target_doc["verified"] or not scanned(target_doc, source):
                raise HTTPException(422, "Select only unconfirmed scans.")
        for target_doc, source in pending:
            target_doc["verified"].append(source)
    elif edit.label == "corrected":
        if not scanned(doc, key):
            raise HTTPException(422, "Only scanned amounts can be corrected.")
        record, name = None, None
        for candidate in doc["records"]:
            for money in MONEY_FIELDS:
                if candidate["sources"].get(money) == key:
                    record, name = candidate, money
            for row in candidate.get("rows", []):
                if row["id"] == key:
                    record, name = row, edit.field
        if record is None or name is None:
            raise HTTPException(
                422, "Select a scanned amount. For a transaction line, choose amount or balance."
            )
        try:
            value = _money(edit.value)
        except ValueError as exc:
            raise HTTPException(422, "Enter the amount in rupees and paise.") from exc
        if name in ("gross", "deductions", "net") and value < 0:
            raise HTTPException(422, "Pay amounts cannot be negative.")
        if value == _money(record[name]):
            raise HTTPException(422, "The corrected amount matches the scanned value.")
        doc.setdefault("corrections", []).append(
            dict(
                source=key,
                field=name,
                original=record[name],
                value=float(value),
                reason=edit.reason,
                revision=edit.version + 1,
                created_at=now(),
            )
        )
        record[name] = float(value)
        if key not in doc["verified"]:
            doc["verified"].append(key)
    else:
        amounts = {
            row["id"]: row["amount"]
            for d in docs
            for record in d["records"]
            for row in record.get("rows", [])
        }
        if edit.label not in LABELS or any(
            target not in labels or target not in amounts or labels[target] == edit.label
            for target in edit.targets
        ):
            raise HTTPException(
                422,
                "Select transactions that do not already have this classification, "
                "and a valid classification.",
            )
        if len({amounts[target] > 0 for target in edit.targets}) > 1:
            raise HTTPException(
                422, "Relabel credits and debits separately: they take different classifications."
            )
        for target in edit.targets:
            labels[target] = edit.label
            reviewed = owner(target).setdefault("reviewed", [])
            if target not in reviewed:
                reviewed.append(target)
    result = assess(docs, labels, case["terms"], prior["result"]["policy_version"])
    case["versions"].append(
        dict(
            number=edit.version + 1,
            schema=ASSESSMENT_SCHEMA,
            created_at=now(),
            labels=labels,
            result=result,
            provider=prior["provider"],
            model=prior["model"],
            correction=edit.model_dump(exclude_none=True),
        )
    )


def duplicate_key(name, terms):
    """Same applicant name (case and spacing ignored) and the same loan terms."""
    return (
        " ".join(str(name).casefold().split()),
        float(terms["principal"]),
        float(terms["annual_rate"]),
        int(terms["months"]),
    )


def mark_duplicates(items):
    """Each item lists other cases with the same applicant and terms, or any
    identical uploaded PDF. A warning only: nothing is merged or blocked."""
    for item in items:
        item["document_hashes"] = [h for h in json.loads(item.pop("hashes") or "[]") if h]
    for item in items:
        key = duplicate_key(item["name"], item["terms"])
        hashes = set(item["document_hashes"])
        item["duplicates"] = [
            other["id"]
            for other in items
            if other["id"] != item["id"]
            and (
                duplicate_key(other["name"], other["terms"]) == key
                or hashes & set(other["document_hashes"])
            )
        ]


def sanction(case, latest, decision):
    """Re-assess at the approved terms with the same engine call as /simulate.

    A Reject-effect rule that fails at those terms makes the approval a policy
    deviation, which the officer must acknowledge explicitly.
    """
    requested = case["terms"]
    approved = dict(
        principal=decision.approved_principal or requested["principal"],
        annual_rate=(
            requested["annual_rate"]
            if decision.approved_rate is None
            else decision.approved_rate
        ),
        months=decision.approved_months or requested["months"],
    )
    try:
        result = assess(
            case["documents"],
            latest["labels"],
            {**requested, **approved},
            latest["result"]["policy_version"],
        )
    except ValueError as exc:
        raise HTTPException(422, f"Approved terms: {exc}") from exc
    failed = [
        r for r in result["rules"] if r["effect"] == "Reject" and r["status"] == "fail"
    ]
    outcome = result["decision"].casefold()
    # Recorded for a larger principal or a longer tenure than requested. Only a
    # larger principal needs an explicit confirmation: a longer tenure is how
    # the FOIR counter-offer works, and it lends no more money.
    more_money = approved["principal"] > requested["principal"]
    if more_money and not decision.exceeds_acknowledged:
        raise HTTPException(
            422,
            "The approved principal is larger than the applicant requested. Confirm "
            "that you are sanctioning more than the applicant requested, or choose a "
            "principal within the request.",
        )
    if failed and not decision.deviation_acknowledged:
        names = "; ".join(
            f"{r['id']} {r['title']} ({r['observed']}, required {r['threshold']})"
            for r in failed
        )
        raise HTTPException(
            422,
            f"Approving at these terms is a policy deviation: {names} fails. "
            "Acknowledge the deviation to record it, or choose compliant terms.",
        )
    return dict(
        approved_principal=approved["principal"],
        approved_rate=approved["annual_rate"],
        approved_months=approved["months"],
        approved_emi=result["facts"]["proposed_emi"]["value"],
        approved_foir=result["facts"]["foir"]["value"],
        approved_foir_display=next(
            r["observed"] for r in result["rules"] if r["id"] == "POL-002"
        ),
        approved_decision=outcome,
        deviation=bool(failed),
        deviation_rules=[r["id"] for r in failed],
        deviation_acknowledged=bool(failed),
        approved_rules=[
            {k: r[k] for k in ("id", "title", "effect", "status", "observed", "threshold")}
            for r in result["rules"]
        ],
        principal_above_request=more_money,
        tenure_above_request=approved["months"] > requested["months"],
    )


def create_app(folder=None, router=None, password=None):
    folder = Path(folder or os.environ.get("STORAGE_DIR", ROOT / "storage"))
    folder.mkdir(parents=True, exist_ok=True)
    db = sa.create_engine(
        sa.URL.create("sqlite", database=str(folder / "cases.sqlite"))
    )
    metadata.create_all(db)
    migrate(db)
    router = router or Router(configured())
    password = os.getenv("REVIEW_PASSWORD", "") if password is None else password
    if os.getenv("RENDER") and (len(password) < 16 or not router.providers):
        raise RuntimeError(
            "Hosted service needs REVIEW_PASSWORD (16+ characters) and an inference key."
        )
    # Public free-tier safeguards, configurable for local test runs.
    uploads_per_minute = env_limit("UPLOAD_LIMIT_PER_MINUTE", 8, 1, 10000)
    analyses_per_hour = env_limit("ANALYSES_PER_HOUR", 30, 1, 100000)
    if not password:
        logging.getLogger("creditlens").warning(
            "REVIEW_PASSWORD is not set: the API is open to anyone who can reach it."
        )
    app = FastAPI(title="CreditLens", docs_url=None, redoc_url=None, openapi_url=None)
    recent = deque()
    analyses = deque()
    analysis_lock = threading.Lock()

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        return secure(
            request, JSONResponse({"detail": validation_message(exc.errors())}, 422)
        )

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        # Never send stack traces or exception text to the browser.
        logging.getLogger("creditlens").error(
            "Unhandled error on %s %s: %s", request.method, request.url.path,
            type(exc).__name__,
        )
        return secure(
            request,
            JSONResponse({"detail": "Unexpected server error. Nothing was changed."}, 500),
        )
    gate = threading.Lock()

    @app.middleware("http")
    async def protect(request: Request, call_next):
        path = request.url.path
        if password and path != "/api/health":
            token = base64.b64encode(f"reviewer:{password}".encode()).decode()
            if not hmac.compare_digest(
                request.headers.get("authorization", "").encode(),
                f"Basic {token}".encode(),
            ):
                return secure(request, Response(
                    status_code=401,
                    headers={"WWW-Authenticate": 'Basic realm="CreditLens"'},
                ))
        if request.method == "POST":
            if request.headers.get("sec-fetch-site") == "cross-site":
                return secure(request, Response(status_code=403))
            length = request.headers.get("content-length", "")
            maximum = 16_000_000 if path == "/api/cases" else 4096
            if not length.isdigit() or len(length) > 9 or int(length) > maximum:
                return secure(request, JSONResponse(
                    {"detail": "Missing length or upload limit exceeded."}, 413
                ))
            if path == "/api/cases":
                t = time.monotonic()
                while recent and recent[0] < t - 60:
                    recent.popleft()
                if len(recent) >= uploads_per_minute:
                    return secure(request, JSONResponse(
                        {
                            "detail": f"Too many uploads (limit {uploads_per_minute} "
                            "per minute). Retry in a minute."
                        },
                        429,
                    ))
                recent.append(t)
        response = await call_next(request)
        return secure(request, response)

    @app.get("/api/health")
    def health():
        with db.connect() as conn:
            conn.execute(sa.select(cases.c.id).limit(1))
        return dict(
            status="ok" if router.providers else "unconfigured",
            providers=[p.name for p in router.providers],
            # Deployed commit: Render sets RENDER_GIT_COMMIT. No secrets here.
            version=(
                os.getenv("RENDER_GIT_COMMIT") or os.getenv("APP_VERSION") or "dev"
            )[:40],
        )

    @app.get("/api/samples")
    def samples():
        items = []
        for p in sorted(SAMPLES.glob("C*/terms.json")):
            terms = json.loads(p.read_text(encoding="utf8"))
            items.append(
                dict(
                    id=p.parent.name,
                    scenario=SCENARIOS.get(terms["name"]),
                    name=terms.pop("name"),
                    terms=terms,
                    files=sorted(f.name for f in p.parent.glob("*.pdf")),
                )
            )
        return items

    @app.get("/api/samples/{sid}/{filename}")
    def sample(sid: str, filename: str):
        if any(item["id"] == sid and filename in item["files"] for item in samples()):
            return FileResponse(SAMPLES / sid / filename, media_type="application/pdf")
        raise HTTPException(404, "Sample unavailable.")

    def decision_rows(conn, cid=None):
        query = sa.select(decisions).order_by(decisions.c.case_id, decisions.c.id)
        if cid is not None:
            query = query.where(decisions.c.case_id == cid)
        return [dict(row) for row in conn.execute(query).mappings()]

    def decision_status(rows, revision):
        """pending: none yet. decided: recorded for the current revision.
        superseded: only older revisions were decided, so decide again."""
        latest = rows[-1] if rows else None
        if latest is None:
            return dict(
                decision_status="pending",
                final_decision=None,
                decided_by=None,
                decided_at=None,
                decided_revision=None,
                deviation=False,
                deviation_history=False,
                principal_above_request=False,
                approved_principal=None,
                approved_rate=None,
                approved_months=None,
            )
        decided = latest["revision"] == revision
        return dict(
            decision_status="decided" if decided else "superseded",
            final_decision=latest["final_decision"],
            decided_by=latest["officer"],
            decided_at=latest["recorded_at"],
            decided_revision=latest["revision"],
            # Only a decision that still applies flags the queue.
            deviation=bool(decided and latest.get("deviation")),
            # Any decision on the case, current or superseded, was a deviation.
            deviation_history=any(bool(r.get("deviation")) for r in rows),
            principal_above_request=bool(decided and latest.get("principal_above_request")),
            # Sanctioned terms of the latest decision (approvals only).
            approved_principal=latest.get("approved_principal"),
            approved_rate=latest.get("approved_rate"),
            approved_months=latest.get("approved_months"),
        )

    def with_decisions(case, conn):
        rows = decision_rows(conn, case["id"])
        revision = case["versions"][-1]["number"]
        case["decisions"] = [dict(r, current=r["revision"] == revision) for r in rows]
        case.update(decision_status(rows, revision))
        return case

    @app.get("/api/cases")
    def queue():
        # Project the queue fields in SQLite. Full evidence and history belong
        # to the single-case route, where the reviewer actually needs them.
        data = cases.c.data
        query = sa.select(
            cases.c.id,
            sa.func.json_extract(data, "$.name").label("name"),
            sa.func.json_extract(data, "$.created_at").label("created_at"),
            sa.func.json_extract(data, "$.terms", type_=sa.JSON()).label("terms"),
            sa.func.json_extract(data, "$.versions[#-1].result.decision").label(
                "decision"
            ),
            sa.func.json_array_length(data, "$.versions[#-1].result.issues").label(
                "issues"
            ),
            # Absent on versions stored before missing documents were listed.
            sa.func.coalesce(
                sa.func.json_array_length(
                    data, "$.versions[#-1].result.missing_documents"
                ),
                0,
            ).label("missing_documents"),
            sa.func.coalesce(
                sa.func.json_array_length(
                    data, "$.versions[#-1].result.unreadable_documents"
                ),
                0,
            ).label("unreadable_documents"),
            # Content hashes of the uploaded PDFs, for the duplicate warning.
            sa.literal_column(
                "(SELECT json_group_array(json_extract(value, '$.sha256')) "
                "FROM json_each(cases.data, '$.documents'))"
            ).label("hashes"),
        ).order_by(sa.desc("created_at"), cases.c.id)
        with db.connect() as conn:
            items = [dict(row) for row in conn.execute(query).mappings()]
            revisions = dict(conn.execute(sa.select(cases.c.id, cases.c.revision)).all())
            grouped = {}
            for row in decision_rows(conn):
                grouped.setdefault(row["case_id"], []).append(row)
        mark_duplicates(items)
        for item in items:
            item["open_items"] = item.pop("issues") + item["missing_documents"]
            item["scenario"] = SCENARIOS.get(item["name"])
            item.update(
                decision_status(grouped.get(item["id"], []), revisions[item["id"]])
            )
        return items

    def load_case(cid):
        with db.connect() as conn:
            case = conn.scalar(sa.select(cases.c.data).where(cases.c.id == cid))
        if not case:
            raise HTTPException(404, "Case not found.")
        return case

    @app.get("/api/cases/{cid}")
    def get_case(cid: str):
        case = load_case(cid)
        with db.connect() as conn:
            return with_decisions(case, conn)

    @app.get("/api/cases/{cid}/documents/{doc}")
    def source(cid: str, doc: str):
        with db.connect() as conn:
            raw = conn.scalar(
                sa.select(files.c.content).where(
                    files.c.case_id == cid, files.c.doc == doc
                )
            )
        if not raw:
            raise HTTPException(404, "Source not found.")
        return Response(
            raw,
            media_type="application/pdf",
            headers={"Content-Disposition": "attachment; filename=source.pdf"},
        )

    @app.post("/api/cases", status_code=201)
    def create(
        name: str = Form(..., min_length=1, max_length=100),
        principal: float = Form(...),
        annual_rate: float = Form(...),
        months: int = Form(...),
        application_date: date = Form(...),
        synthetic: bool = Form(...),
        uploads: list[UploadFile] = File(..., alias="files"),
    ):
        if not synthetic:
            raise HTTPException(422, "Confirm that the applicant and documents are synthetic.")
        if not name.strip():
            raise HTTPException(422, "Enter the applicant's name.")
        latest = datetime.now(UTC).date() + timedelta(days=1)
        if application_date > latest or application_date.year < 1901:
            raise HTTPException(
                422,
                f"Application date must be a real date no later than {latest.isoformat()}.",
            )
        try:
            values = Terms(
                principal=principal, annual_rate=annual_rate, months=months
            ).model_dump()
            emi(**values)
        except ValidationError as e:
            raise HTTPException(422, terms_error(e)) from e
        except ValueError as e:
            raise HTTPException(422, f"Loan terms: {e}") from e
        if (
            len(uploads) > 6
            or sum(f.size or 0 for f in uploads) > 15_000_000
            or any((f.size or 0) > 5_000_000 for f in uploads)
        ):
            raise HTTPException(413, "Limit 6 PDFs, 5 MB each and 15 MB total.")
        with analysis_lock:
            moment = time.monotonic()
            while analyses and analyses[0] < moment - 3600:
                analyses.popleft()
            if len(analyses) >= analyses_per_hour:
                raise HTTPException(
                    429,
                    f"Hourly analysis limit reached ({analyses_per_hour} per hour). "
                    "Retry later.",
                )
        if not gate.acquire(blocking=False):
            raise HTTPException(429, "A case is processing. Retry in a moment.")
        try:
            terms = dict(
                **values,
                application_date=application_date.isoformat(),
                name=name.strip(),
            )
            raw = [
                (Path(f.filename or "source.pdf").name[:120], f.file.read())
                for f in uploads
            ]
            docs, images = read_files(raw)
            # Only accepted documents use the hourly analysis budget.
            with analysis_lock:
                analyses.append(time.monotonic())
            outcome = analyze(router, docs, images, terms)
        except Unavailable as e:
            # Provider names, quotas and configuration stay in the server log.
            logging.getLogger("creditlens").warning("Inference unavailable: %s", e)
            raise HTTPException(
                503,
                READING_NOT_SET_UP
                if not router.providers
                else READING_LIMITED
                if getattr(e, "local_limit", False)
                else READING_UNAVAILABLE,
            ) from e
        except ValueError as e:
            raise HTTPException(422, str(e).splitlines()[0]) from e
        finally:
            gate.release()
        cid = uuid4().hex
        created = now()
        case = dict(
            id=cid,
            name=name.strip(),
            created_at=created,
            terms=terms,
            documents=docs,
            versions=[
                dict(
                    number=1,
                    schema=ASSESSMENT_SCHEMA,
                    created_at=created,
                    correction=None,
                    **outcome,
                )
            ],
        )
        with db.begin() as conn:
            conn.execute(cases.insert().values(id=cid, data=case, revision=1))
            conn.execute(
                files.insert(),
                [
                    dict(case_id=cid, doc=d["doc_id"], content=b)
                    for d, (_, b) in zip(docs, raw)
                ],
            )
            return with_decisions(case, conn)

    @app.post("/api/cases/{cid}/corrections")
    def correct(cid: str, edit: Edit):
        case = load_case(cid)
        current = case["versions"][-1]["number"]
        with db.connect() as conn:
            deviation = any(
                r["revision"] == current and r.get("deviation")
                for r in decision_rows(conn, cid)
            )
        if deviation and edit.version == current and not edit.supersede_acknowledged:
            raise HTTPException(
                422,
                "This correction supersedes a recorded policy-deviation approval. "
                "Confirm that you understand the case will need a new decision.",
            )
        apply_edit(case, edit)
        with db.begin() as conn:
            changed = conn.execute(
                cases.update()
                .where(cases.c.id == cid, cases.c.revision == edit.version)
                .values(data=case, revision=edit.version + 1)
            )
            if changed.rowcount != 1:
                raise HTTPException(
                    409, "Another correction was saved. Refresh to review."
                )
            return with_decisions(case, conn)

    @app.post("/api/cases/{cid}/decision", status_code=201)
    def decide(cid: str, decision: Decision):
        """Record the credit officer's final, immutable decision for one revision."""
        case = load_case(cid)
        latest = case["versions"][-1]
        # Stale or repeated submissions are refused before content validation.
        if decision.revision != latest["number"]:
            raise HTTPException(
                409, "The assessment changed. Refresh and review the latest revision."
            )
        with db.connect() as conn:
            if any(r["revision"] == decision.revision for r in decision_rows(conn, cid)):
                raise HTTPException(
                    409,
                    "A decision is already recorded for this revision. It cannot be changed.",
                )
        if re.search(r"\[describe [^\]]*\]", decision.rationale, re.I):
            raise HTTPException(
                422, "Replace the bracketed text in the rationale with what you found."
            )
        result = latest["result"]
        draft = result["decision"].casefold()
        sanctioned = dict(
            approved_principal=None, approved_rate=None, approved_months=None,
            approved_emi=None, approved_foir=None, approved_foir_display=None,
            approved_decision=None, deviation=False, deviation_rules=[],
            deviation_acknowledged=False, approved_rules=None,
            principal_above_request=False, tenure_above_request=False,
        )
        if decision.final_decision == "approve":
            sanctioned.update(sanction(case, latest, decision))
        # An override is a final decision that differs from the policy draft at
        # the decided terms: the approved terms for an approval, otherwise the
        # requested terms. Approving at compliant revised terms is not one.
        compared = sanctioned["approved_decision"] or draft
        override = decision.final_decision != compared
        if override and not meaningful(decision.rationale, 20):
            at = " at the approved terms" if sanctioned["approved_decision"] else ""
            raise HTTPException(
                422,
                f"Explain in at least 20 characters and three words why the policy "
                f"draft{at} ({compared.title()}) becomes {decision.final_decision}.",
            )
        # Missing required documents are open items for approval too.
        issues = result.get("issues", []) + result.get("missing_documents", [])
        integrity = decision.integrity_override_reason or None
        if decision.final_decision == "approve" and issues:
            if not integrity or not meaningful(integrity, 20):
                count = len(issues)
                raise HTTPException(
                    422,
                    f"{count} open item{'' if count == 1 else 's'} (unresolved issues, "
                    "unconfirmed scans or missing documents) "
                    f"{'remains' if count == 1 else 'remain'}. Resolve "
                    f"{'it' if count == 1 else 'them'}, or give a reason for approving with "
                    "open items of at least 20 characters and three words.",
                )
        elif decision.final_decision != "approve" or not issues:
            integrity = None
        record = dict(
            case_id=cid,
            revision=decision.revision,
            final_decision=decision.final_decision,
            draft_decision=draft,
            override=override,
            rationale=" ".join(decision.rationale.split()),
            integrity_override_reason=integrity,
            open_issues=len(issues),
            officer=" ".join(decision.officer.split()),
            recorded_at=now(),
            **sanctioned,
        )
        try:
            with db.begin() as conn:
                current = conn.scalar(
                    sa.select(cases.c.revision).where(cases.c.id == cid)
                )
                if decision.revision != current or current != latest["number"]:
                    raise HTTPException(
                        409,
                        "The assessment changed. Refresh and review the latest revision.",
                    )
                conn.execute(decisions.insert().values(**record))
        except sa.exc.IntegrityError as exc:
            raise HTTPException(
                409, "A decision is already recorded for this revision. It cannot be changed."
            ) from exc
        with db.connect() as conn:
            return with_decisions(case, conn)

    @app.post("/api/cases/{cid}/simulate")
    def simulate(cid: str, scenario: Scenario):
        case = load_case(cid)
        terms = {**case["terms"], **scenario.model_dump(exclude={"policy_version"})}
        try:
            return assess(
                case["documents"],
                case["versions"][-1]["labels"],
                terms,
                scenario.policy_version,
            )
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    frontend = ROOT / "frontend" / "dist"
    if frontend.is_dir():
        app.mount("/", StaticFiles(directory=frontend, html=True))
    return app
