"""Deterministic underwriting for the synthetic CreditLens policies."""

import re
from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation, localcontext
from pathlib import Path
from statistics import median

import yaml

PAISE = Decimal("0.01")
ZERO = Decimal(0)
POLICIES = Path(__file__).resolve().parents[1] / "policies"


def load_policy(version: str) -> dict:
    if version not in ("1.0", "2.0"):
        raise ValueError("Unsupported policy version")
    policy = yaml.safe_load((POLICIES / f"{version}.yaml").read_text(encoding="utf-8"))
    if policy["version"] != version or set(policy["rules"]) != {
        f"POL-{n:03}" for n in range(1, 10)
    }:
        raise ValueError("Policy version or rule set does not match")
    rules = policy["rules"]
    # The return window [D - days + 1, D] must start inside the evidence months.
    # The shortest run of N consecutive months (from February) bounds it.
    months = rules["POL-006"]["months"]
    shortest = min(
        sum(monthrange(2025, (start + k - 1) % 12 + 1)[1] for k in range(months))
        for start in range(1, 13)
    )
    if not 1 <= rules["POL-003"]["days"] <= shortest + 1:
        raise ValueError("Return window is longer than the evidence months")
    return rules


def _number(value) -> Decimal:
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("Expected a number") from exc
    if not result.is_finite() or abs(result) > 10**15:
        raise ValueError("Amount outside supported range")
    return result


def _money(value) -> Decimal:
    amount = _number(value)
    if amount != amount.quantize(PAISE):
        raise ValueError("Expected rupees and paise")
    return amount


def _round(value: Decimal) -> Decimal:
    return value.quantize(PAISE, rounding=ROUND_HALF_UP)


def _factor(annual_rate, months: int) -> Decimal:
    """Present value of a ₹1 monthly installment in arrears."""
    if type(months) is not int or not 1 <= months <= 1200:
        raise ValueError("Expected a positive whole number of months up to 1200")
    rate = _number(annual_rate)
    if not 0 <= rate <= 1000:
        raise ValueError("Rate must be between 0 and 1000 percent")
    if not rate:
        return Decimal(months)
    with localcontext() as context:
        context.prec = 50
        monthly = rate / 1200
        factor = (1 - (1 + monthly) ** -months) / monthly
        if not factor:
            raise ValueError("Interest rate is below supported precision")
        return factor


def emi(principal, annual_rate, months: int) -> Decimal:
    amount = _money(principal)
    if amount <= 0:
        raise ValueError("Principal must be positive")
    return _round(amount / _factor(annual_rate, months))


def affordability(
    income, existing_emi, proposed_emi, annual_rate, months, cap_pct
) -> tuple:
    """Return the unrounded FOIR percentage and conservative principal ceiling."""
    income, existing, proposed = map(_money, (income, existing_emi, proposed_emi))
    cap = _number(cap_pct)
    if income <= 0 or min(existing, proposed) < 0 or not 0 < cap <= 100:
        raise ValueError("Invalid affordability inputs")
    foir = (existing + proposed) * 100 / income
    budget = max(ZERO, income * cap / 100 - existing).quantize(
        PAISE, rounding=ROUND_DOWN
    )
    ceiling = (budget * _factor(annual_rate, months)).quantize(
        PAISE, rounding=ROUND_DOWN
    )
    return foir, ceiling


def counter_offer(income, existing, principal, annual_rate, months, cap_pct,
                  tenure_range, rules, sources=()):
    """FOIR-only restructuring options. It never changes the draft decision.

    max_principal: the largest amount at the requested tenure whose FOIR stays
    within the cap (the floored eligible principal). min_months: the shortest
    tenure inside the policy range whose FOIR for the requested amount stays
    within the cap, comparing the unrounded ratio as POL-002 does.
    """
    low, high = tenure_range
    other = [
        r["id"] for r in rules
        if r["status"] != "pass" and r["id"] not in ("POL-002", "POL-009")
    ]
    offer = {
        "available": False,
        "reason": None,
        "needed": False,
        "cap_pct": float(_number(cap_pct)),
        "max_principal": None,
        "min_months": None,
        "other_blockers": other,
        "formula": (
            "Largest principal: (cap × income − existing EMIs) × annuity factor at the "
            "requested rate and tenure, floored to paise. Shortest tenure: the first "
            f"whole month from {low} to {high} whose FOIR for the requested amount is "
            "within the cap."
        ),
        "sources": _unique(sources),
    }
    if income is None or existing is None:
        offer["reason"] = "Income or existing EMIs are unknown."
        return offer
    try:
        return _restructure(offer, income, existing, principal, annual_rate, months,
                            cap_pct, low, high)
    except ValueError:
        offer.update(available=False, needed=False, max_principal=None, min_months=None)
        offer["reason"] = "Counter-offer could not be computed for these terms."
        return offer


def _restructure(offer, income, existing, principal, annual_rate, months, cap_pct,
                 low, high):
    income, existing = _number(income), _money(existing)
    cap = _number(cap_pct)

    def ratio(payment):
        return (existing + payment) * 100 / income

    def option(amount, term):
        payment = emi(amount, annual_rate, term)
        return payment, float(_round(ratio(payment)))

    offer["available"] = True
    offer["needed"] = ratio(emi(principal, annual_rate, months)) > cap
    if low <= months <= high:
        _, ceiling = affordability(income, existing, 0, annual_rate, months, cap)
        if ceiling > 0:
            payment, foir = option(ceiling, months)
            offer["max_principal"] = {
                "principal": float(ceiling), "months": months,
                "emi": float(payment), "foir": foir,
            }
    for term in range(low, high + 1):
        payment = emi(principal, annual_rate, term)
        if ratio(payment) <= cap:
            offer["min_months"] = {
                "months": term, "principal": float(_money(principal)),
                "emi": float(payment), "foir": float(_round(ratio(payment))),
            }
            break
    if offer["max_principal"] is None and offer["min_months"] is None:
        offer["reason"] = "No amount or tenure within policy meets the FOIR cap."
    return offer


def _periods(as_of: date, count: int) -> dict[str, tuple[date, date]]:
    end = as_of.replace(day=1) - timedelta(days=1)
    periods = {}
    for _ in range(count):
        start = end.replace(day=1)
        periods[start.isoformat()[:7]] = (start, end)
        end = start - timedelta(days=1)
    return dict(reversed(periods.items()))


def _unique(items):
    return list(dict.fromkeys(item for item in items if item))


# Issue categories for the reviewer interface. Matching is on the engine's own
# fixed message wording, so it is deterministic.
_KINDS = (
    ("injection", r"instruction-like"),
    ("scan", r"^Verify scanned"),
    ("balance", r"balance .*(?:reconcile|differs)|does not reconcile"),
    ("classification", r"classification|disagree on net pay|EMI amounts"),
    ("name", r"name"),
    ("coverage", r"do not cover"),
    ("period", r"period|Expected statement|Unexpected|Duplicate (?:statement|slip)"
               r"|date or order|salary month"),
    ("arithmetic", r"Gross less deductions"),
)


def _kind(message):
    return next(
        (kind for kind, pattern in _KINDS if re.search(pattern, message, re.I)), "other"
    )


def _detail(message, refs=(), **extra):
    detail = {"message": message, "kind": _kind(message), "sources": _unique(refs)}
    for key, value in extra.items():
        if value is not None:
            detail[key] = float(value) if isinstance(value, Decimal) else value
    return detail


@dataclass
class Evidence:
    issues: list[str] = field(default_factory=list)
    details: list[dict] = field(default_factory=list)
    slips: dict = field(default_factory=dict)
    salaries: dict = field(default_factory=dict)
    installments: dict = field(default_factory=dict)
    days: dict = field(default_factory=dict)
    returns: list = field(default_factory=list)
    unresolved: set = field(default_factory=set)
    reviewed: set = field(default_factory=set)
    refs: dict = field(default_factory=lambda: defaultdict(list))
    # Sources whose values an open issue puts in doubt. A failing rule that
    # reads any of them is unknown, not a verified failure.
    disputed: set = field(default_factory=set)
    # An issue that cannot be tied to particular sources disputes every
    # document-derived input.
    global_dispute: bool = False
    # Core-month debits under a payment mandate that are not labelled emi:
    # month -> [(source, normalised counterparty, amount, label)].
    mandates: dict = field(default_factory=lambda: defaultdict(list))

    def flag(self, message: str, *refs, dispute=True, **extra):
        self.issues.append(message)
        self.details.append(_detail(message, [r for r in refs if r], **extra))
        self.refs["problems"].extend(r for r in refs if r)
        if dispute:
            if any(refs):
                self.disputed.update(r for r in refs if r)
            else:
                self.global_dispute = True

    def note(self, messages):
        """Warnings from extraction and screening have no specific source."""
        messages = list(messages)
        self.issues.extend(messages)
        self.details.extend(_detail(m) for m in messages)
        self.global_dispute |= bool(messages)


def _index_documents(documents, periods, evidence, name):
    index = defaultdict(list)
    names = set()
    if name:
        names.add(" ".join(name.casefold().split()))
    seen = set()
    for doc in documents:
        evidence.reviewed.update(doc.get("reviewed", []))
        evidence.note(doc.get("warnings", []))
        spans = {s["id"]: s for s in doc["spans"]}
        if seen.intersection(spans):
            evidence.flag("Duplicate source identifiers across files.")
        seen.update(spans)
        for record in doc["records"]:
            refs = record["sources"]
            month = record["month"]
            evidence.refs["coverage"].extend(refs.values())
            evidence.note(record.get("issues", []))
            if record["kind"] not in ("statement", "slip") or month not in periods:
                evidence.flag(f"Unexpected document or period {month}.", *refs.values())
                continue
            applicant = record.get("applicant") or ""
            if not applicant.strip():
                evidence.flag(
                    f"{month} has no readable applicant name.", *refs.values()
                )
            names.add(" ".join(applicant.casefold().split()))
            index[record["kind"], month].append(record)
            line_ids = [row["id"] for row in record.get("rows", [])]
            linked = list(refs.values()) + line_ids
            if not refs or any(source not in spans for source in linked):
                evidence.flag(f"Source evidence is incomplete for {month}.")
            amounts = {
                k: refs[k]
                for k in ("gross", "deductions", "net", "opening", "closing")
                if k in refs
            }
            amounts.update({f"transaction {key}": key for key in line_ids})
            for title, source in amounts.items():
                if spans.get(source, {}).get("ocr") and source not in doc.get(
                    "verified", []
                ):
                    evidence.flag(
                        f"Verify scanned {title} for {month} against the page.",
                        source,
                    )
    if len(names) > 1:
        evidence.flag(
            "Applicant names differ across the supplied evidence.",
            *evidence.refs["coverage"],
        )
    for (kind, month), records in index.items():
        if len(records) > 1:
            evidence.flag(f"Duplicate {kind} for {month}.", *evidence.refs["coverage"])
    return {key: records[0] for key, records in index.items() if len(records) == 1}


CREDITS = {"salary", "bonus", "refund"}
DEBITS = {"emi", "bounce", "subscription"}


RETURN_WORDS = re.compile(
    r"\b(return(?:ed)?|rtn|bounce[d]?|insufficient funds|dishonou?red)\b", re.I
)
# Debit wording that usually means a loan obligation. A match never creates
# an EMI. It only requires a human to confirm any other classification, so
# a missed obligation cannot silently lower FOIR. Explicit loan wording. A credit card bill is reviewed too, but the engine
# never adds it to FOIR; only rows a person or the model labels emi count.
EXPLICIT_OBLIGATION = re.compile(
    r"\b(?:emis?|e\.m\.i\.?|eq(?:uated|\.)? monthly|instal{1,2}ments?|instl"
    r"|loans?|ln|repayments?|mortgage|credit\s*card)\b",
    re.I,
)
# A payment mandate plus a lender or loan type, in either order.
MANDATE = re.compile(
    r"\b(?:nach|ecs|ach|e[- ]?mandate|standing instruction|auto[ -]?debit|si)\b", re.I
)
LENDER = re.compile(
    r"\b(?:fin(?:ance|ancial|serv|corp|cap)?|\w+fin|capital|car|vehicle|home|housing"
    r"|personal|two[ -]?wheeler|tw|credit|consumer durable|lending)\b",
    re.I,
)
# Recurring payments that are not credit obligations unless loan words appear.
NOT_OBLIGATION = re.compile(
    r"\b(?:insurance|premium|maintenance|society|policy|sip|mutual fund|rent"
    r"|broadband|electricity|utility|bill|dth|recharge|mobile|cover|accident|gym"
    r"|membership|club|subscription|ott|streaming|savings|sweep|own|self|deposit|rd"
    r"|ppf|nps|mf)\b",
    re.I,
)
SALARY_WORDS = re.compile(r"\b(salary|payroll)\b", re.I)


def _separated(text):
    """Treat -, / and _ as word breaks so "NACH-DR-XYZ" reads as words."""
    return re.sub(r"[-/_|]+", " ", text)


def _counterparty(text):
    """Memo without digits or punctuation, for matching a payee across months."""
    return " ".join(re.sub(r"[^A-Z]+", " ", _separated(text).upper()).split())


def _recurring_mandates(evidence, months):
    """Mandate debits with the same payee and exact amount in every core month.

    This is how a loan EMI looks even when its memo has no loan word, so a
    non-emi label on it needs a person to confirm. It never creates a label.
    """
    if not months:
        return []
    per_month = [
        {(payee, amount): source for source, payee, amount, _ in evidence.mandates[m]}
        for m in months
    ]
    common = set(per_month[0]).intersection(*per_month[1:])
    found = []
    for payee, amount in sorted(common):
        if not payee or NOT_OBLIGATION.search(payee):
            continue
        found.append((payee, -amount, [rows[(payee, amount)] for rows in per_month]))
    return found


def looks_like_obligation(text):
    if EXPLICIT_OBLIGATION.search(text):
        return True
    if NOT_OBLIGATION.search(text):
        return False
    return bool(MANDATE.search(text) and LENDER.search(text))


def _contradiction(row, label):
    """Clear conflicting language requires review. It never creates a label."""
    text = row.get("description", "")
    if RETURN_WORDS.search(text):
        return label != "bounce"
    if _number(row.get("amount", 0)) < 0 and looks_like_obligation(text):
        return label != "emi"
    if SALARY_WORDS.search(text):
        return label != "salary"
    return False


def _statement(record, start, end, labels, evidence, *, core, since):
    month = record["month"]
    refs = record["sources"]
    if record["start"] != start.isoformat() or record["end"] != end.isoformat():
        evidence.flag(f"Expected statement from {start} through {end}.", *refs.values())
        return
    running = _money(record["opening"])
    previous = evidence.days.get(start - timedelta(days=1))
    if previous is not None and previous != running:
        evidence.flag(
            f"Opening balance for {month} differs from the prior closing balance.",
            refs.get("opening"),
            printed=running,
            expected=previous,
            date=start.isoformat(),
        )
    changes = defaultdict(Decimal)
    if core:
        evidence.refs["bank"].extend(refs.values())
    if end >= since:
        evidence.refs["window"].extend(refs.values())
    last_day = start
    salaries, installments = [], []
    reconciles = previous is None or previous == running
    for row in record["rows"]:
        source = row["id"]
        day = date.fromisoformat(row["date"])
        if not start <= day <= end or day < last_day:
            evidence.flag(f"Check transaction date or order on {day}.", source)
            return
        last_day = day
        if source in evidence.refs["rows"]:
            evidence.flag(f"Duplicate transaction source on {day}.", source)
            return
        evidence.refs["rows"].append(source)
        if core:
            evidence.refs["core_rows"].append(source)
        if day >= since:
            evidence.refs["window"].append(source)
        amount = _money(row["amount"])
        changes[day] += amount
        running += amount
        if running != _money(row["balance"]):
            reconciles = False
            evidence.flag(
                f"Running balance on {day} does not reconcile. Expected ₹{running:,.2f}.",
                source,
                printed=_money(row["balance"]),
                expected=running,
                date=day.isoformat(),
            )
        label = labels.get(source)
        if (
            label not in CREDITS | DEBITS | {"other", "transfer"}
            or (label in CREDITS and amount <= 0)
            or (label in DEBITS and amount >= 0)
            or (source not in evidence.reviewed and _contradiction(row, label))
        ):
            evidence.flag(
                f"Review classification or payment direction on {day}.",
                source,
                date=day.isoformat(),
            )
            evidence.unresolved.add(day)
        elif label == "salary":
            salaries.append(amount)
            if core:
                evidence.refs["salary"].append(source)
        elif label == "emi":
            installments.append(-amount)
            if core:
                evidence.refs["emi"].append(source)
        if (
            core
            and amount < 0
            and label not in ("emi", "bounce")
            and source not in evidence.reviewed
            and MANDATE.search(_separated(row.get("description", "")))
        ):
            evidence.mandates[month].append(
                (source, _counterparty(row.get("description", "")), amount, label)
            )
        elif label == "bounce" and day >= since:
            evidence.returns.append(day)
            evidence.refs["bounce"].append(source)
    if running != _money(record["closing"]):
        reconciles = False
        evidence.flag(
            f"Closing balance for {month} does not reconcile.",
            refs.get("closing"),
            printed=_money(record["closing"]),
            expected=running,
            date=end.isoformat(),
        )
    if not reconciles:
        # A printed-balance mismatch puts every figure from this month in doubt,
        # including EMIs, salary credits and returns.
        evidence.disputed.update(refs.values())
        evidence.disputed.update(row["id"] for row in record["rows"])
    running = _money(record["opening"])
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        running += changes[day]
        evidence.days[day] = running
    evidence.salaries[month] = salaries
    evidence.installments[month] = sorted(installments)


def _collect(documents, periods, labels, name, since, as_of):
    evidence = Evidence()
    allowed = periods.copy()
    # A current-month statement may supply the return-window days before the
    # application date (and the date itself). It never extends the three-month
    # income, EMI or daily-balance sample.
    current = as_of.isoformat()[:7]
    allowed[current] = (as_of.replace(day=1), as_of)
    records = _index_documents(documents, allowed, evidence, name)
    for month, (start, end) in sorted(allowed.items()):
        statement = records.get(("statement", month))
        if (
            month == current
            and statement
            and as_of.day > 1
            and statement.get("end") == (as_of - timedelta(days=1)).isoformat()
        ):
            end = as_of - timedelta(days=1)
        slip = records.get(("slip", month))
        if slip and month not in periods:
            evidence.flag(
                f"Unexpected salary slip for {month}.", *slip["sources"].values()
            )
            slip = None
        if slip:
            try:
                net = _money(slip["net"])
                if net <= 0 or not slip["sources"].get("net"):
                    raise ValueError("Missing net pay evidence")
                if "gross" in slip or "deductions" in slip:
                    gross, deducted = _money(slip["gross"]), _money(slip["deductions"])
                    if deducted < 0 or gross - deducted != net:
                        evidence.flag(
                            f"Gross less deductions does not match net pay for {month}.",
                            *slip["sources"].values(),
                            printed=net,
                            expected=gross - deducted,
                        )
                evidence.slips[month] = net
                evidence.refs["net"].append(slip["sources"]["net"])
            except (KeyError, ValueError):
                evidence.flag(f"Check net pay for {month}.", *slip["sources"].values())
        if statement:
            try:
                _statement(
                    statement, start, end, labels, evidence,
                    core=month in periods, since=since,
                )
                if month not in periods:
                    evidence.salaries.pop(month, None)
                    evidence.installments.pop(month, None)
            except (KeyError, TypeError, ValueError):
                evidence.flag(
                    f"Unreadable statement figures for {month}.",
                    *statement["sources"].values(),
                )
    return evidence


def _unread_pages(documents):
    """Pages that failed to parse, with the kind and month they appear to be.

    Documents stored before extraction recorded this have only the page
    warning, so the kind falls back to the file's readable records. That
    fallback counts a warning only for a page with no record, and never a
    screening warning, which is raised on pages that did parse.
    """
    pages = []
    for doc in documents:
        name = doc.get("filename", "")
        entries = doc.get("unread")
        if entries is None:
            pattern = re.compile(re.escape(name) + r", page (\d+): ")
            parsed = {
                int(m[1])
                for record in doc.get("records", [])
                if (m := re.search(r":p(\d+)$", str(record.get("id", ""))))
            }
            failed = {
                int(m[1])
                for warning in doc.get("warnings", [])
                if (m := pattern.match(warning))
                and not re.search(r"instruction-like", warning, re.I)
            }
            entries = [
                {"page": page, "kind": None, "month": None}
                for page in sorted(failed - parsed)
            ]
        kinds = {record.get("kind") for record in doc.get("records", [])}
        for entry in entries:
            kind = entry.get("kind") or (next(iter(kinds)) if len(kinds) == 1 else None)
            pages.append(
                {"file": name, "page": entry["page"], "kind": kind, "month": entry.get("month")}
            )
    return pages


def missing_documents(documents, periods):
    """Required (kind, month) pairs that no supplied document contains.

    Display-only. Returns (missing, unreadable): a pair explained by a page
    that could not be read is unreadable, not missing, because its read
    warning is already an open issue. Each failed page explains at most one
    pair: exact kind and month first, then same kind, then unknown kind.
    """
    present = {
        (record.get("kind"), record.get("month"))
        for doc in documents
        for record in doc.get("records", [])
    }
    absent = [
        (kind, month)
        for kind in ("statement", "slip")
        for month in periods
        if (kind, month) not in present
    ]
    pages = _unread_pages(documents)
    explained = {}
    for exact_kind, exact_month in ((True, True), (True, False), (False, False)):
        for kind, month in absent:
            if (kind, month) in explained:
                continue
            for page in pages:
                if page in explained.values():
                    continue
                if (page["kind"] == kind if exact_kind else page["kind"] is None) and (
                    page["month"] == month if exact_month else page["month"] is None
                ):
                    explained[kind, month] = page
                    break
    missing = [
        {"kind": kind, "month": month}
        for kind, month in absent
        if (kind, month) not in explained
    ]
    unreadable = [
        {"kind": kind, "month": month, "file": page["file"], "page": page["page"]}
        for (kind, month), page in sorted(
            explained.items(), key=lambda item: absent.index(item[0])
        )
    ]
    return missing, unreadable


def _fact(value, unit, formula, sources=()):
    return {
        "value": float(_round(value)) if isinstance(value, Decimal) else value,
        "unit": unit,
        "formula": formula,
        "sources": _unique(sources),
    }


def _display(number, unit="INR"):
    if number is None:
        return "Unknown"
    if unit == "INR":
        return f"₹{_round(_number(number)):,.2f}"
    return f"{_round(_number(number))}%"


def _inr(number, places=2):
    """Rupees with Indian digit grouping, e.g. ₹2,20,000.00."""
    value = _number(number).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    whole, paise = f"{abs(value):.{places}f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join([head, *groups, tail]) if head else ",".join([*groups, tail])
    return ("−" if value < 0 else "") + f"₹{whole}.{paise}"


def _threshold_display(number, threshold, unit):
    if number is not None and number != threshold and _round(number) == threshold:
        # Avoid showing a rounded equality for a strict threshold violation.
        return ("> " if number > threshold else "< ") + _display(threshold, unit)
    return _display(number, unit)


def _foir_working(foir, cap, existing, proposed, income):
    """Two decimals, or four when two would round onto the cap."""
    shown = f"{_round(foir)}%"
    if _round(foir) == _number(cap) and foir != _number(cap):
        side = "above" if foir > _number(cap) else "below"
        shown = f"{foir.quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP)}% ({side} the {cap}% limit)"
    return (
        f"100 × ({_inr(existing)} + {_inr(proposed)}) ÷ {_inr(income)} = {shown}; "
        f"limit {cap}%"
    )


def _ceiling_working(income, existing, cap, rate, months, limit):
    """The floored budget and the unrounded product the engine rounds down."""
    budget = max(ZERO, _number(income) * _number(cap) / 100 - _money(existing)).quantize(
        PAISE, rounding=ROUND_DOWN
    )
    factor = _factor(rate, months)
    with localcontext() as context:
        context.prec = 50
        product = budget * factor
    return (
        f"({cap}% × {_inr(income)} − {_inr(existing)}) = {_inr(budget)} a month, rounded "
        f"down; {_inr(budget)} × annuity factor {factor.quantize(Decimal('0.000001'), rounding=ROUND_DOWN)}… "
        f"= {_inr(product.quantize(Decimal('0.0001'), rounding=ROUND_DOWN), 4)} → rounded down "
        f"{_inr(limit)}"
    )


def _mismatch_working(ev, mismatch):
    month, net = max(
        ev.slips.items(), key=lambda item: abs(sum(ev.salaries[item[0]]) - item[1]) / item[1]
    )
    credits = sum(ev.salaries[month], ZERO)
    return (
        f"Largest in {month}: |{_inr(credits)} − {_inr(net)}| ÷ {_inr(net)} × 100 = "
        f"{_round(mismatch)}%"
    )


def _finding(policy, key, passed, observed, threshold, reason, refs):
    rule = policy[key]
    status = "unknown" if passed is None else "pass" if passed else "fail"
    return {
        "id": key,
        "title": rule["title"],
        "effect": rule["effect"],
        "status": status,
        "observed": observed,
        "threshold": threshold,
        "sources": _unique(refs),
        "reason": reason if passed is not None else "Insufficient verified evidence.",
    }


def _outcome(rules, facts, version):
    blockers = [r for r in rules if r["status"] != "pass"]
    # A Reject-effect rule failing on verified inputs decides the case, even if
    # other rules are unknown or only call for referral.
    if any(r["status"] == "fail" and r["effect"] == "Reject" for r in blockers):
        decision = "Reject"
    elif blockers:
        decision = "Refer"
    else:
        decision = "Approve"
    failed = [r for r in blockers if r["status"] == "fail"]
    unknown = [r for r in blockers if r["status"] == "unknown"]
    reasons = [
        f"{r['id']} {r['title']} — {r['observed']} (required {r['threshold']})."
        for r in failed
    ] + [
        f"Unknown: {r['id']} {r['title']} — {r['observed']}. {r['reason']}"
        for r in unknown
    ]
    if not blockers:
        reasons = [f"All {len(rules)} checks passed under policy {version}."]
    summary = ", ".join(
        f"{title} {_display(facts[key]['value'], facts[key]['unit'])}"
        for key, title in (
            ("income", "net pay"),
            ("existing_emi", "existing EMIs"),
            ("proposed_emi", "proposed EMI"),
            ("foir", "FOIR"),
        )
    )
    note = (
        f"Draft recommendation — {decision} (policy {version}).\n"
        f"Monthly assessment — {summary}.\n"
        + "\n".join(reasons)
        + "\nA credit officer must review the evidence and make the final decision."
    )
    return decision, note


def assess(
    documents: list[dict],
    labels: dict[str, str],
    terms: dict,
    policy_version: str = "1.0",
) -> dict:
    """Rebuild the complete assessment from evidence and the current label map."""
    policy = load_policy(policy_version)
    months = terms["months"]
    rate = terms["annual_rate"]
    proposed = emi(terms["principal"], rate, months)
    as_of = date.fromisoformat(terms["application_date"])
    needed = policy["POL-006"]["months"]
    periods = _periods(as_of, needed)
    window = policy["POL-003"]["days"]
    # The window is the `window` calendar days ending on the application date.
    since = as_of - timedelta(days=window - 1)
    ev = _collect(documents, periods, labels, terms.get("name"), since, as_of)
    refs = ev.refs
    bank_refs = refs["bank"] + refs["core_rows"]
    income = median(ev.slips.values()) if len(ev.slips) == needed else None
    period_days = [v for d, v in ev.days.items() if d.isoformat()[:7] in periods]
    full = len(ev.salaries) == needed
    core_uncertain = any(d.isoformat()[:7] in periods for d in ev.unresolved)
    average = sum(period_days) / len(period_days) if full else None
    complete_months = len(ev.slips.keys() & ev.salaries.keys())
    missing, unreadable = missing_documents(documents, periods)

    # A partial bank file cannot establish zero obligations or zero returns.
    # A recurring mandate debit not labelled emi may be a hidden loan EMI.
    hidden = _recurring_mandates(ev, list(periods)) if full else []
    for payee, amount, sources in hidden:
        ev.flag(
            f"Recurring mandate debit of {_display(amount)} to {payee} in every month "
            "is not labelled EMI. Confirm whether it is a loan repayment.",
            *sources,
        )
    existing = None
    if full and not core_uncertain and not hidden:
        patterns = list(ev.installments.values())
        if all(series == patterns[0] for series in patterns):
            existing = sum(patterns[0], ZERO)
        else:
            ev.flag(
                "EMI amounts or frequency vary across months. Confirm active obligations.",
                *refs["emi"],
            )
    # Coverage must reach the day before the application. The application day
    # counts when a supplied statement covers it.
    last_required = as_of - timedelta(days=1)
    covered = all(
        since + timedelta(days=i) in ev.days for i in range((last_required - since).days + 1)
    )
    through = as_of if as_of in ev.days else last_required
    bounces = None
    if covered and not any(since <= d <= as_of for d in ev.unresolved):
        # One failed payment often prints a return row and a charge row on the
        # same day. Each distinct day with a return counts once.
        bounces = len({d for d in ev.returns if since <= d <= as_of})
    elif not covered:
        ev.flag(
            f"Statements do not cover {since} through {last_required}, the {window}-day "
            "return window before the application date.",
            dispute=False,
        )

    regular = mismatch = None
    frequency = policy["POL-007"]["credits_per_month"]
    if full and not core_uncertain:
        regular = all(len(credits) == frequency for credits in ev.salaries.values())
        if regular and income is not None:
            mismatch = max(
                abs(sum(ev.salaries[m]) - net) * 100 / net
                for m, net in ev.slips.items()
            )

    cap = policy["POL-002"]["max"]
    foir = limit = None
    if existing is not None and income is not None:
        foir, limit = affordability(income, existing, proposed, rate, months, cap)
    emi_refs = refs["emi"] or bank_refs
    ratio_refs = refs["net"] + emi_refs
    salary_refs = refs["salary"] or bank_refs
    terms_text = f"{rate}% annual interest for {months} months"
    facts = {
        "income": _fact(
            income, "INR", f"Median monthly net pay over {needed} slips.", refs["net"]
        ),
        "existing_emi": _fact(
            existing,
            "INR",
            "Sum of recurring EMI debits in one month, checked across all months.",
            emi_refs,
        ),
        "average_balance": _fact(
            average,
            "INR",
            f"Sum of daily closing balances ÷ days ({len(period_days)} days available).",
            bank_refs,
        ),
        "bounces": _fact(
            bounces,
            "count",
            f"Distinct days with a returned payment from {since} through {through} "
            f"({window}-day window ending on the application date {as_of}).",
            refs["bounce"] or refs["window"],
        ),
        "proposed_emi": _fact(
            proposed,
            "INR",
            f"Application amount {_display(terms['principal'])} ÷ annuity factor at {terms_text}.",
        ),
        "foir": _fact(
            foir,
            "%",
            "100 × (existing EMIs + proposed EMI) ÷ monthly net income.",
            ratio_refs,
        ),
        "eligible_principal": _fact(
            limit,
            "INR",
            f"Nonnegative budget ({cap}% of income less existing EMIs) × annuity factor at {terms_text}, rounded down.",
            ratio_refs,
        ),
        "mismatch_pct": _fact(
            mismatch,
            "%",
            "Largest absolute difference between salary credit and slip net as a percentage of slip net.",
            refs["net"] + salary_refs,
        ),
    }
    min_pay = policy["POL-001"]["min"]
    max_returns = policy["POL-003"]["max"]
    min_balance = policy["POL-004"]["min"]
    tolerance = policy["POL-005"]["max"]
    low, high = policy["POL-009"]["min"], policy["POL-009"]["max"]
    issues = _unique(ev.issues)
    # One detail per unique issue, in the same order, merging repeated sources.
    merged = {}
    for detail in ev.details:
        if detail["message"] in merged:
            known = merged[detail["message"]]
            known["sources"] = _unique(known["sources"] + detail["sources"])
        else:
            merged[detail["message"]] = dict(detail)
    issues_detail = [merged[message] for message in issues]
    rules = [
        _finding(
            policy,
            "POL-001",
            None if income is None else income >= min_pay,
            _display(income),
            f"≥ {_display(min_pay)}",
            "Median monthly net pay.",
            refs["net"],
        ),
        _finding(
            policy,
            "POL-002",
            None if foir is None else foir <= cap,
            _threshold_display(foir, cap, "%"),
            f"≤ {cap}%",
            "FOIR includes the new EMI. The comparison uses the unrounded ratio.",
            ratio_refs,
        ),
        _finding(
            policy,
            "POL-003",
            None if bounces is None else bounces <= max_returns,
            str(bounces) if bounces is not None else "Unknown",
            f"≤ {max_returns} in {window} days",
            facts["bounces"]["formula"],
            facts["bounces"]["sources"],
        ),
        _finding(
            policy,
            "POL-004",
            None if average is None else average >= min_balance,
            _threshold_display(average, min_balance, "INR"),
            f"≥ {_display(min_balance)}",
            "Includes days with no transactions.",
            bank_refs,
        ),
        _finding(
            policy,
            "POL-005",
            None if mismatch is None else mismatch <= tolerance,
            _threshold_display(mismatch, tolerance, "%"),
            f"≤ {tolerance}%",
            facts["mismatch_pct"]["formula"],
            facts["mismatch_pct"]["sources"],
        ),
        _finding(
            policy,
            "POL-006",
            complete_months == needed,
            f"Statements {len(ev.salaries)} of {needed} · salary slips "
            f"{len(ev.slips)} of {needed}",
            f"{needed} complete months",
            f"Statements and payslips for {', '.join(periods)}.",
            refs["coverage"],
        ),
        _finding(
            policy,
            "POL-007",
            regular,
            ", ".join(f"{m} × {len(entries)}" for m, entries in ev.salaries.items())
            or "Unknown",
            f"{frequency} salary credit per month",
            "Only positive salary credits count.",
            salary_refs,
        ),
        _finding(
            policy,
            "POL-008",
            not issues,
            f"{len(issues)} unresolved issue{'' if len(issues) == 1 else 's'}",
            "no unresolved issues",
            " ".join(issues)
            if issues
            else "No unresolved document or transaction checks.",
            refs["problems"] or refs["coverage"] + bank_refs,
        ),
        _finding(
            policy,
            "POL-009",
            low <= months <= high,
            f"{months} months",
            f"{low}–{high} months",
            "Tenure supplied on the application.",
            [],
        ),
    ]
    # A rejection stands only on verified, undisputed inputs. Application terms
    # (no document sources) are never disputed.
    for rule in rules:
        sources = set(rule["sources"])
        if (
            rule["effect"] == "Reject"
            and rule["status"] == "fail"
            and sources
            and (ev.global_dispute or sources & ev.disputed)
        ):
            rule["status"] = "unknown"
            rule["reason"] = (
                f"Would fail at {rule['observed']}, but an open issue disputes "
                "its inputs. Resolve the issue to confirm."
            )
    # Display only, after every status is final: the numbers substituted into
    # each formula, and passes close to their limit (docs/policy.md).
    working = {
        "income": income is not None and (
            "Median of "
            + ", ".join(f"{_inr(net)} ({month})" for month, net in sorted(ev.slips.items()))
            + f" = {_inr(income)}"
        ),
        "existing_emi": existing is not None and (
            (
                "No recurring EMI debits"
                if not patterns[0]
                else "EMI debits of " + " + ".join(_inr(a) for a in patterns[0])
            )
            + f", the same in {', '.join(periods)} = {_inr(existing)} a month"
        ),
        "average_balance": average is not None and (
            f"{_inr(sum(period_days))} (sum of {len(period_days)} daily closing balances) "
            f"÷ {len(period_days)} days = {_inr(average)}"
        ),
        "bounces": bounces is not None and (
            f"{bounces} distinct day{'' if bounces == 1 else 's'} with a returned payment "
            f"from {since} through {through}"
        ),
        "proposed_emi": (
            f"{_inr(terms['principal'])} ÷ {months} months = {_inr(proposed)}"
            if not _number(rate)
            else f"{_inr(terms['principal'])} × r ÷ (1 − (1 + r)^−{months}), where r = "
            f"{_number(rate).normalize():f}% ÷ 12 = {(_number(rate) / 12).quantize(Decimal('0.0001')).normalize():f}% "
            f"a month; EMI = {_inr(proposed)}"
        ),
        "foir": foir is not None and _foir_working(foir, cap, existing, proposed, income),
        "eligible_principal": limit is not None
        and _ceiling_working(income, existing, cap, rate, months, limit),
        "mismatch_pct": mismatch is not None and _mismatch_working(ev, mismatch),
    }
    for key, text in working.items():
        facts[key]["working"] = text or None
    borderline = {
        "POL-001": income is not None and income <= _number(min_pay) * Decimal("1.05"),
        "POL-002": foir is not None and foir >= _number(cap) * Decimal("0.95"),
        "POL-003": bounces is not None and max_returns > 0 and bounces == max_returns,
        "POL-004": average is not None and average <= _number(min_balance) * Decimal("1.05"),
        "POL-005": mismatch is not None and mismatch >= _number(tolerance) * Decimal("0.95"),
        "POL-009": months in (low, high),
    }
    for rule in rules:
        rule["borderline"] = bool(rule["status"] == "pass" and borderline.get(rule["id"]))
    decision, note = _outcome(rules, facts, policy_version)
    return {
        "decision": decision,
        "policy_version": policy_version,
        "facts": facts,
        "rules": rules,
        "issues": issues,
        "issues_detail": issues_detail,
        "note": note,
        # Additive: computed after the decision and never feeds back into it.
        # Required documents with no record at all. POL-006 already fails for
        # them; this list only tells the officer what to request.
        "missing_documents": missing,
        # Required documents that appear to be on pages that could not be read.
        "unreadable_documents": unreadable,
        "counter_offer": counter_offer(
            income, existing, terms["principal"], rate, months, cap,
            (low, high), rules, ratio_refs,
        ),
    }
