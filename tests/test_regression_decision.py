"""ENG-2 (inclusive return window) and ENG-3 (verified rejections decide)."""

from calendar import monthrange

from backend.engine import assess


def build(net=60000, emi_amount=5000, balance=5000, principal=120000, months=24,
          application_date="2026-10-01"):
    terms = {
        "principal": principal,
        "annual_rate": 0,
        "months": months,
        "application_date": application_date,
    }
    records, labels = [], {}
    for month in (7, 8, 9):
        prefix = f"2026-{month:02}"
        common = {"applicant": "Sample", "month": prefix}
        records.append(
            {**common, "kind": "slip", "net": net, "sources": {"net": prefix + "-net"}}
        )
        rows, running = [], balance
        for day, key, text, value, kind in (
            (3, "salary", "NEFT CREDIT EMPLOYER", net, "salary"),
            (5, "emi", "NACH EMI CAR LOAN", -emi_amount, "emi"),
            (8, "sweep", "TRANSFER TO OWN SAVINGS", emi_amount - net, "transfer"),
        ):
            running += value
            row_id = f"{prefix}-{key}"
            labels[row_id] = kind
            rows.append(
                {"id": row_id, "date": f"{prefix}-{day:02}", "description": text,
                 "amount": value, "balance": running}
            )
        records.append(
            {
                **common,
                "kind": "statement",
                "start": prefix + "-01",
                "end": f"{prefix}-{monthrange(2026, month)[1]}",
                "opening": balance,
                "closing": balance,
                "rows": rows,
                "sources": {"opening": prefix + "-open", "closing": prefix + "-close"},
            }
        )
    ids = list(labels) + [ref for r in records for ref in r["sources"].values()]
    return [{"records": records, "spans": [{"id": k} for k in ids]}], labels, terms


def rule(result, key):
    return next(r for r in result["rules"] if r["id"] == key)


def october(docs, labels, end_day, bounce_day=None, balance=5000):
    rows = []
    if bounce_day:
        rows.append({"id": "oct-return", "date": f"2026-10-{bounce_day:02}",
                     "description": "NACH RETURN CHARGE", "amount": -100,
                     "balance": balance - 100})
        labels["oct-return"] = "bounce"
    docs[0]["records"].append(
        {"kind": "statement", "applicant": "Sample", "month": "2026-10",
         "start": "2026-10-01", "end": f"2026-10-{end_day:02}",
         "opening": balance, "closing": balance - (100 if bounce_day else 0),
         "rows": rows, "sources": {"opening": "oct-open", "closing": "oct-close"}}
    )
    docs[0]["spans"].extend({"id": k} for k in ("oct-open", "oct-close", "oct-return"))


# ENG-2 ------------------------------------------------------------------

def test_first_of_month_window_is_covered_by_three_months():
    result = assess(*build())
    assert result["decision"] == "Approve"
    assert "2026-07-04" in result["facts"]["bounces"]["formula"]


def test_mid_month_needs_days_before_application():
    docs, labels, terms = build(application_date="2026-10-15")
    referred = assess(docs, labels, terms)
    assert rule(referred, "POL-003")["status"] == "unknown"
    assert referred["decision"] == "Refer"
    assert any("2026-07-18 through 2026-10-14" in i for i in referred["issues"])
    october(docs, labels, end_day=14)
    assert assess(docs, labels, terms)["decision"] == "Approve"


def test_application_day_counts_when_a_statement_covers_it():
    docs, labels, terms = build(application_date="2026-10-15")
    october(docs, labels, end_day=15, bounce_day=15)
    result = assess(docs, labels, terms)
    assert result["facts"]["bounces"]["value"] == 1
    assert result["facts"]["bounces"]["sources"] == ["oct-return"]
    assert result["decision"] == "Approve"


# ENG-3 ------------------------------------------------------------------

def test_verified_low_income_rejects_despite_referral_failure():
    result = assess(*build(net=20000, emi_amount=1000, balance=1000, principal=24000))
    assert rule(result, "POL-001")["status"] == "fail"
    assert rule(result, "POL-004")["status"] == "fail"  # Refer effect
    assert result["decision"] == "Reject"
    assert "POL-004" in result["note"]


def test_unverified_scan_makes_failing_income_unknown():
    docs, labels, terms = build(net=20000, emi_amount=1000, principal=24000)
    for span in docs[0]["spans"]:
        if span["id"] == "2026-08-net":
            span["ocr"] = True
    result = assess(docs, labels, terms)
    assert rule(result, "POL-001")["status"] == "unknown"
    assert result["decision"] == "Refer"
    docs[0]["verified"] = ["2026-08-net"]
    assert assess(docs, labels, terms)["decision"] == "Reject"


def test_emi_from_month_with_balance_mismatch_disputes_foir():
    docs, labels, terms = build(emi_amount=30000, principal=240000)
    verified = assess(docs, labels, terms)
    assert rule(verified, "POL-002")["status"] == "fail"
    assert verified["decision"] == "Reject"
    # A printed balance elsewhere in August disputes August's EMI.
    docs[0]["records"][3]["rows"][2]["balance"] += 1
    disputed = assess(docs, labels, terms)
    assert rule(disputed, "POL-002")["status"] == "unknown"
    assert disputed["decision"] == "Refer"
    assert "Unknown: POL-002" in disputed["note"]


def test_tenure_comes_from_the_application_and_is_never_disputed():
    docs, labels, terms = build(months=72, principal=72000)
    for span in docs[0]["spans"]:
        if span["id"] == "2026-08-net":
            span["ocr"] = True
    result = assess(docs, labels, terms)
    assert rule(result, "POL-009")["status"] == "fail"
    assert result["decision"] == "Reject"
    assert "Unknown: POL-001" in result["note"] or rule(result, "POL-001")["status"] == "pass"


def test_reject_note_lists_unknowns():
    docs, labels, terms = build(application_date="2026-10-15", months=72, principal=72000)
    result = assess(docs, labels, terms)
    assert result["decision"] == "Reject"
    assert "POL-009" in result["note"]
    assert "Unknown: POL-003" in result["note"]
