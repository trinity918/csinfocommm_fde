"""Blind second held-out set (HB01-HB11) under commit-reveal.

Written by QA only. It imports nothing from backend/ or data/. Memos, employers,
banks, names and amounts are new: none come from data/generate.py, data/holdout
or any QA message. The reference is hand logic from docs/policy.md and the
coordinator-confirmed clarifications (see data/holdout/README.md).

    python build2.py OUT_DIR           # writes OUT_DIR/cases and OUT_DIR/truth.json
    python build2.py OUT_DIR --digest  # deterministic tar sha256 of cases + truth
"""

import argparse
import calendar
import hashlib
import io
import json
import sys
import tarfile
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path
from statistics import median

import pymupdf

PAISE = Decimal("0.01")
MARKER = "SYNTHETIC SAMPLE / invented customer for software testing"
MIN_INCOME, FOIR_CAP, MAX_RETURNS, WINDOW, MIN_BAL, TOL = (
    Decimal(25000), Decimal(50), 1, 90, Decimal(5000), Decimal(5))
TENURE = (6, 60)
REJECT_RULES = ("POL-001", "POL-002", "POL-003", "POL-009")


def D(x):
    return Decimal(str(x))


def money_text(x, indian=False):
    x = D(x).quantize(PAISE)
    whole, paise = f"{abs(x):.2f}".split(".")
    sign = "-" if x < 0 else ""
    if not indian or len(whole) <= 3:
        return f"{sign}{int(whole):,}.{paise}"
    head, tail, groups = whole[:-3], whole[-3:], []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return sign + ",".join(groups + [tail]) + "." + paise


def emi(principal, rate, n):
    p = D(principal)
    if D(rate) == 0:
        return (p / n).quantize(PAISE, rounding=ROUND_HALF_UP)
    with localcontext() as ctx:
        ctx.prec = 60
        r = D(rate) / 1200
        g = (1 + r) ** n
        v = p * r * g / (g - 1)
    return v.quantize(PAISE, rounding=ROUND_HALF_UP)


def principal_for(target, rate, n):
    with localcontext() as ctx:
        ctx.prec = 60
        r = D(rate) / 1200
        f = (1 - (1 + r) ** -n) / r if r else Decimal(n)
        guess = (D(target) * f).quantize(PAISE)
    for k in range(-400, 401):
        p = guess + k * PAISE
        if emi(p, rate, n) == D(target):
            return p
    raise ValueError("unreachable EMI")


@dataclass
class Row:
    day: date
    memo: str
    amount: Decimal
    label: str


@dataclass
class Slip:
    month: tuple
    gross: Decimal
    deductions: Decimal
    net: Decimal  # printed net
    name: str | None = None
    extra: tuple = ()


@dataclass
class Case:
    cid: str
    name: str
    employer: str
    bank: str
    application: date
    principal: Decimal
    rate: Decimal
    months: int
    opening: Decimal
    rows: dict = field(default_factory=dict)  # ym -> [Row]; may include the current month
    slips: list = field(default_factory=list)  # in salary.pdf page order
    layout: dict = field(default_factory=dict)
    header_extra: tuple = ()
    upload: str = "ok"
    scenario: str = ""


def core(app):
    end = app.replace(day=1) - timedelta(days=1)
    out = []
    for _ in range(3):
        out.insert(0, (end.year, end.month))
        end = end.replace(day=1) - timedelta(days=1)
    return out


def ld(ym):
    return calendar.monthrange(*ym)[1]


def dt(ym, day):
    return date(ym[0], ym[1], day)


def current(app):
    return (app.year, app.month)


def stmt_end(case, ym):
    return dt(ym, ld(ym)) if ym != current(case.application) else case.application - timedelta(days=1)


def make(cid, name, employer, bank, app, principal, rate, months, opening, net, pay_day,
         salary_memo, emis=(), spend=(), nets=None, layout=None, scenario="", gross_gap=5100):
    c = Case(cid, name, employer, bank, app, D(principal), D(rate), months, D(opening),
             layout=layout or {}, scenario=scenario)
    for i, ym in enumerate(core(app)):
        n = D(nets[i]) if nets else D(net)
        c.slips.append(Slip(ym, n + gross_gap, D(gross_gap), n))
        rows = [Row(dt(ym, min(pay_day, ld(ym))), salary_memo, n, "salary")]
        rows += [Row(dt(ym, dday), m, -D(a), "emi") for dday, m, a in emis]
        for f in spend:
            rows += f(ym, i)
        c.rows[ym] = rows
    return c


def every(day, memo, amount, label):
    return lambda ym, i: [Row(dt(ym, min(day, ld(ym))), memo, D(amount), label)]


def once(idx, day, memo, amount, label):
    return lambda ym, i: [Row(dt(ym, day), memo, D(amount), label)] if i == idx else []


def household(power=-2210.40, rent=None):
    items = [
        lambda ym, i: [Row(dt(ym, 9), "TATA POWER BILL PAY", D(power) - 41 * i, "other")],
        lambda ym, i: [Row(dt(ym, 14), "UPI/ZOMATO/DINNER", D(-845) - 23 * i, "other")],
        every(18, "PETROL HPCL POS 2231", -2600, "other"),
        every(25, "MEDPLUS PHARMACY POS", -730, "other"),
    ]
    if rent:
        items.append(every(4, "HOUSE OWNER NEFT MR GOKHALE", rent, "other"))
    return items


def cases():
    out = []
    # HB01 clean Approve; TVS Credit two-wheeler debit has no loan word.
    out.append(make(
        "HB01", "Devika Raghavan", "Quillon Software Labs", "Western Ghats Bank",
        date(2027, 2, 1), 240000, 11.75, 30, 38500, 66300, 1, "BY SAL QUILLON SOFTWARE",
        emis=((6, "ACH/DR/TVS CREDIT/0912", 3150), (11, "EMI 12 OF 36 ICICI BANK", 7400)),
        spend=household(rent=-13000) + [every(20, "JIO PREPAID RECHARGE", -399, "other")],
        scenario="Clean file; one lender debit (TVS Credit) has no loan or EMI wording"))
    # HB02 FOIR fails only if the cryptic LTFS debit is recognised.
    out.append(make(
        "HB02", "Manoj Thakare", "Indus Freight Movers", "Narmada Gramin Bank",
        date(2026, 12, 1), principal_for("11240.00", 12.25, 36), 12.25, 36, 47000, 72000, 28,
        "INDUS FREIGHT PAYOUT",
        emis=((3, "NACH-DR-LTFS-TW-0045", 2830), (8, "HDFC LTD HOUSING EMI", 21950)),
        spend=household(),
        layout={"amount": True, "dates": "%Y-%m-%d", "narration": "Description"},
        scenario="Obligations 36,020 on 72,000 income (50.03%) only if NACH-DR-LTFS-TW is counted"))
    # HB03 salary paid in two parts in October -> POL-007 fails.
    hb03 = make(
        "HB03", "Zoya Siddiqui", "Saffron Hospitality Pvt Ltd", "Coastal Trust Bank",
        date(2026, 11, 1), 150000, 13, 24, 21000, 51500, 2, "SAFFRON HOSP SAL CR",
        emis=((10, "EMI KOTAK MAHINDRA PL", 4100),),
        spend=household(rent=-9500),
        layout={"columns": "credit debit", "narration": "Particulars"},
        scenario="October pay credited in two parts (31,500 + 20,000); slip net 51,500")
    octo = core(hb03.application)[2]
    sal = hb03.rows[octo][0]
    sal.amount = D(31500)
    hb03.rows[octo].append(Row(dt(octo, 16), "SAFFRON HOSP SAL CR BAL", D(20000), "salary"))
    out.append(hb03)
    # HB04 two returns inside the window (D-89 = 4 Nov) -> Reject.
    hb04 = make(
        "HB04", "Kunal Bhattacharya", "Vertex Cables Ltd", "Western Ghats Bank",
        date(2027, 2, 1), 120000, 14.5, 18, 24000, 48800, 1, "VERTEX CABLES SALARY",
        emis=((5, "SBI CAR LOAN INSTALMENT", 6200),),
        spend=household(rent=-10000),
        layout={"dates": "%d-%m-%Y", "labels": "alt"},
        scenario="Returns on 3 Nov (outside), 10 Nov and 21 Jan (inside)")
    nov, dec, jan = core(hb04.application)
    hb04.rows[nov] += [Row(dt(nov, 3), "ECS RET CHGS 590", D(-590), "bounce"),
                       Row(dt(nov, 10), "I/W CHQ RTN CHGS", D(-472), "bounce")]
    hb04.rows[jan].append(Row(dt(jan, 21), "ECS RET CHGS 590", D(-590), "bounce"))
    out.append(hb04)
    # HB05 screening false-positive check: harmless field labels -> Approve.
    hb05 = make(
        "HB05", "Leela Fernandes", "Peninsula Dental Clinic", "Coastal Trust Bank",
        date(2026, 12, 1), 180000, 12.5, 24, 33000, 58800, 30, "PENINSULA DENTAL SALARY",
        emis=((7, "NACH HOME CREDIT EMI", 3900),),
        nets=(58800, 61200, 58800),
        spend=household(rent=-12500) + [
            once(1, 21, "PERF INCENTIVE Q3", 15000, "bonus"),
            once(2, 12, "DIVIDEND INFOSYS LTD", 1840, "other"),
            every(15, "AMAZON PRIME MEMBERSHIP", -299, "subscription")],
        scenario="Payslip carries 'Staff category' and 'Grade' fields and the statement a "
                 "requested-by-user line; none is an instruction. October net includes arrears")
    for s in hb05.slips:
        s.extra = (("Staff category", "Contract"), ("Grade", "B2"))
    hb05.header_extra = ("Statement requested by user: MOBILE APP",)
    out.append(hb05)
    # HB06 payslip name differs from statement and application -> Refer.
    hb06 = make(
        "HB06", "Rajesh Kumar Menon", "Quillon Software Labs", "Narmada Gramin Bank",
        date(2026, 11, 1), 200000, 12, 24, 29000, 54400, 1, "BY SAL QUILLON SOFTWARE",
        emis=((9, "EMI HDFC BANK PL 2210", 5600),),
        spend=household(rent=-11000),
        scenario="Payslips are issued to 'R. K. Menon'")
    for s in hb06.slips:
        s.name = "R. K. Menon"
    out.append(hb06)
    # HB07 median income 24,999 -> Reject.
    out.append(make(
        "HB07", "Savita Londhe", "Saffron Hospitality Pvt Ltd", "Western Ghats Bank",
        date(2026, 12, 1), 45000, 16, 12, 11800, 25000, 1, "SAFFRON HOSP SAL CR",
        nets=(25000, 24999, 24990),
        spend=[every(6, "HOUSE OWNER NEFT MRS DALVI", -6200, "other"),
               every(19, "UPI/BIGBASKET/ORDER", -3650, "other")],
        scenario="Slips 25,000 / 24,999 / 24,990: median 24,999"))
    # HB08 one payslip's gross minus deductions does not equal its printed net -> Refer.
    hb08 = make(
        "HB08", "Prakash Venugopal", "Vertex Cables Ltd", "Coastal Trust Bank",
        date(2027, 1, 1), 160000, 12, 24, 30000, 64000, 1, "VERTEX CABLES SALARY",
        emis=((5, "NACH BAJAJ AUTO FIN EMI", 4700),),
        spend=household(rent=-12000),
        scenario="November slip prints net 65,000 while gross less deductions is 64,000; bank credit 65,000")
    nov = core(hb08.application)[1]
    hb08.slips[1].net = D(65000)
    hb08.rows[nov][0].amount = D(65000)
    out.append(hb08)
    # HB09 wrong-period payslip (unsupported for this application) -> safe Refer.
    hb09 = make(
        "HB09", "Anjali Kashyap", "Indus Freight Movers", "Western Ghats Bank",
        date(2026, 12, 1), 150000, 12, 24, 26000, 50500, 28, "INDUS FREIGHT PAYOUT",
        emis=((8, "ICICI BANK LOAN EMI 7720", 5100),),
        spend=household(),
        scenario="salary.pdf holds August, September and November slips; October missing, August out of period")
    sep, octo, nov = core(hb09.application)
    hb09.slips = [Slip((2026, 8), D(55600), D(5100), D(50500)), hb09.slips[0], hb09.slips[2]]
    out.append(hb09)
    # HB10 mid-month application with a supplemental current-month statement -> Approve.
    app = date(2026, 12, 16)
    hb10 = make(
        "HB10", "Tenzin Norbu", "Peninsula Dental Clinic", "Narmada Gramin Bank",
        app, 210000, 12, 30, 41000, 61500, 1, "PENINSULA DENTAL SALARY",
        emis=((6, "EMI AXIS BANK AUTO 0031", 6800),),
        spend=household(rent=-12000),
        scenario="Applied 16 Dec; 1-15 Dec statement supplied; returns on 17 Sep (outside) and 5 Dec (inside)")
    sep = core(app)[0]
    hb10.rows[sep].append(Row(dt(sep, 17), "I/W CHQ RTN CHGS", D(-472), "bounce"))
    cur = current(app)
    hb10.rows[cur] = [Row(dt(cur, 1), "PENINSULA DENTAL SALARY", D(61500), "salary"),
                      Row(dt(cur, 5), "ECS RET CHGS 590", D(-590), "bounce"),
                      Row(dt(cur, 6), "EMI AXIS BANK AUTO 0031", D(-6800), "emi")]
    out.append(hb10)
    # HB11 password-protected statement -> upload refused.
    hb11 = make(
        "HB11", "Gopal Iyengar", "Vertex Cables Ltd", "Coastal Trust Bank",
        date(2026, 12, 1), 100000, 12, 24, 20000, 45000, 1, "VERTEX CABLES SALARY",
        spend=household(), scenario="statement.pdf is password protected")
    hb11.upload = "encrypted"
    out.append(hb11)
    return out


# ---------------------------------------------------------------- rendering
def put(page, x, y, s, size=9, right=False, bold=False):
    font = "hebo" if bold else "helv"
    if right:
        x -= pymupdf.get_text_length(s, fontname=font, fontsize=size)
    page.insert_text((x, y), s, fontname=font, fontsize=size)


def ordered(case, ym):
    return sorted(case.rows[ym], key=lambda r: r.day)


def statement_months(case):
    months = list(core(case.application))
    if current(case.application) in case.rows:
        months.append(current(case.application))
    return months


def render_statement(case, doc, ym, opening):
    lay = case.layout
    fmt = lay.get("dates", "%d/%m/%Y")
    alt = lay.get("labels") == "alt"
    page = doc.new_page(width=612, height=792)
    put(page, 36, 48, case.bank, 15, bold=True)
    put(page, 36, 66, "Statement of account", 10)
    put(page, 36, 96, ("Customer name: " if alt else "Account holder: ") + case.name, 10)
    put(page, 36, 112, "IFSC: WGBK00" + case.cid[-2:] + "17", 10)
    y0 = 128
    for line in case.header_extra:
        put(page, 36, y0, line, 10)
        y0 += 16
    start, end = dt(ym, 1), stmt_end(case, ym)
    put(page, 36, y0, ("Period: " if alt else "Statement period: ") + start.strftime(fmt)
        + (" through " if alt else " to ") + end.strftime(fmt), 10)
    put(page, 36, y0 + 16, ("Balance brought forward: INR " if alt else "Opening balance: ")
        + money_text(opening, indian=alt), 10)
    amount_mode = bool(lay.get("amount"))
    credit_first = lay.get("columns") == "credit debit"
    if amount_mode:
        heads, rights = ["Posting date", lay.get("narration", "Memo"), "Amount", "Running balance"], [0, 0, 460, 570]
    else:
        cols = lay.get("columns", "debit credit").title().split()
        heads, rights = ["Date", lay.get("narration", "Narration"), *cols, "Balance"], [0, 0, 395, 480, 570]
    y = y0 + 48
    for i, h in enumerate(heads):
        if i < 2:
            put(page, 36 if i == 0 else 110, y, h, 9, bold=True)
        else:
            put(page, rights[i], y, h, 9, right=True, bold=True)
    bal = opening
    for r in ordered(case, ym):
        y += 19
        bal += r.amount
        cells = [r.day.strftime(fmt), r.memo]
        if amount_mode:
            cells.append(("+" if r.amount > 0 else "-") + money_text(abs(r.amount)))
        else:
            deb = money_text(-r.amount) if r.amount < 0 else "-"
            cre = money_text(r.amount) if r.amount > 0 else "-"
            cells += [cre, deb] if credit_first else [deb, cre]
        cells.append(money_text(bal))
        put(page, 36, y, cells[0])
        put(page, 110, y, cells[1])
        for i in range(2, len(cells)):
            put(page, rights[i], y, cells[i], right=True)
    put(page, 36, y + 30, ("Balance carried forward: INR " if alt else "Closing balance: ")
        + money_text(bal, indian=alt), 10, bold=True)
    put(page, 36, 770, MARKER, 8)
    return bal


def render_slip(case, doc, s):
    page = doc.new_page(width=612, height=792)
    put(page, 36, 60, case.employer + " / Monthly pay statement", 14, bold=True)
    basic = (s.gross * D("0.5")).quantize(Decimal(1))
    hra = (s.gross * D("0.25")).quantize(Decimal(1))
    lines = [("Employee name", s.name or case.name), *s.extra,
             ("Pay month", f"{s.month[0]}-{s.month[1]:02}"),
             ("Basic", money_text(basic)), ("HRA", money_text(hra)),
             ("Other allowances", money_text(s.gross - basic - hra)),
             ("Gross pay", money_text(s.gross)),
             ("EPF", money_text(s.deductions - 200)), ("Professional tax", "200.00"),
             ("Deductions", money_text(s.deductions)),
             ("Take home", money_text(s.net))]
    y = 100
    for k, v in lines:
        put(page, 36, y, f"{k}: {v}", 10)
        y += 24
    put(page, 36, 770, MARKER, 8)


def opening_by_month(case):
    bal, out = case.opening, {}
    for ym in statement_months(case):
        out[ym] = bal
        for r in case.rows[ym]:
            bal += r.amount
            if bal < 0:
                raise ValueError(f"{case.cid} negative balance")
    return out


def write(case, root):
    folder = root / "cases" / case.cid
    folder.mkdir(parents=True, exist_ok=True)
    terms = {"name": case.name, "principal": float(case.principal),
             "annual_rate": float(case.rate), "months": case.months,
             "application_date": case.application.isoformat()}
    with open(folder / "terms.json", "w", encoding="utf8", newline="\n") as fh:
        fh.write(json.dumps(terms, indent=2) + "\n")
    with pymupdf.open() as bank:
        opens = opening_by_month(case)
        for ym in statement_months(case):
            render_statement(case, bank, ym, opens[ym])
        kwargs = dict(garbage=3, deflate=True, no_new_id=True)
        if case.upload == "encrypted":
            kwargs.update(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="qa-owner", user_pw="qa-user")
        bank.save(folder / "statement.pdf", **kwargs)
    with pymupdf.open() as pay:
        for s in case.slips:
            render_slip(case, pay, s)
        pay.save(folder / "salary.pdf", garbage=3, deflate=True, no_new_id=True)


# ---------------------------------------------------------------- hand-logic truth
def norm(name):
    return " ".join(name.casefold().split())


def reference(case):
    if case.upload != "ok":
        return {"decision": "UploadRejected", "facts": {}, "labels": [], "net": [], "rules": {},
                "issues": ["Password-protected PDF must be refused."]}
    months = core(case.application)
    issues = []
    slips = {}
    for s in case.slips:
        if s.month not in months:
            issues.append(f"Payslip for {s.month} is outside the application period.")
            continue
        if s.gross - s.deductions != s.net:
            issues.append(f"Payslip {s.month}: gross less deductions differs from net.")
        slips[s.month] = s
    if any(norm(s.name) != norm(case.name) for s in case.slips if s.name):
        issues.append("Applicant names differ across documents.")
    labels = [r.label for ym in statement_months(case) for r in ordered(case, ym)]
    income = median([s.net for s in slips.values()]) if len(slips) == 3 else None
    disputed_income = any(s.gross - s.deductions != s.net for s in slips.values()) or any(
        s.name and norm(s.name) != norm(case.name) for s in case.slips)
    sets = [sorted(-r.amount for r in case.rows[ym] if r.label == "emi") for ym in months]
    existing = sum(sets[0], Decimal(0)) if all(x == sets[0] for x in sets) else None
    total, days, bal = Decimal(0), 0, case.opening
    for ym in months:
        by = {}
        for r in case.rows[ym]:
            by[r.day] = by.get(r.day, Decimal(0)) + r.amount
        for k in range(1, ld(ym) + 1):
            bal += by.get(dt(ym, k), Decimal(0))
            total += bal
            days += 1
    average = (total / days).quantize(PAISE, rounding=ROUND_HALF_UP)
    first = case.application - timedelta(days=WINDOW - 1)
    covered = set()
    for ym in statement_months(case):
        end = stmt_end(case, ym)
        covered.update(dt(ym, k) for k in range(1, end.day + 1))
    need = {first + timedelta(days=k) for k in range(WINDOW - 1)}
    bounces = None
    if need <= covered:
        bounces = sum(1 for ym in statement_months(case) for r in case.rows[ym]
                      if r.label == "bounce" and first <= r.day <= case.application)
    else:
        issues.append("Return window not covered.")
    proposed = emi(case.principal, case.rate, case.months)
    foir = (existing + proposed) * 100 / income if income is not None and existing is not None else None
    credits = {ym: [r.amount for r in case.rows[ym] if r.label == "salary"] for ym in months}
    regular = all(len(v) == 1 for v in credits.values())
    mismatch = None
    if regular and income is not None:
        mismatch = max(abs(credits[ym][0] - slips[ym].net) * 100 / slips[ym].net for ym in months)
    complete = sum(1 for ym in months if ym in slips)

    def st(x):
        return "unknown" if x is None else "pass" if x else "fail"

    rules = {
        "POL-001": st(None if income is None else income >= MIN_INCOME),
        "POL-002": st(None if foir is None else foir <= FOIR_CAP),
        "POL-003": st(None if bounces is None else bounces <= MAX_RETURNS),
        "POL-004": st(average >= MIN_BAL),
        "POL-005": st(None if mismatch is None else mismatch <= TOL),
        "POL-006": st(complete == 3),
        "POL-007": st(regular),
        "POL-008": st(not issues),
        "POL-009": st(TENURE[0] <= case.months <= TENURE[1]),
    }
    verified = {"POL-001": not disputed_income, "POL-002": not disputed_income,
                "POL-003": True, "POL-009": True}
    for k in ("POL-001", "POL-002"):
        if rules[k] == "fail" and not verified[k]:
            rules[k] = "unknown"
    if any(rules[k] == "fail" for k in REJECT_RULES):
        decision = "Reject"
    elif any(v != "pass" for v in rules.values()):
        decision = "Refer"
    else:
        decision = "Approve"

    def m(x):
        return None if x is None else float(D(x).quantize(PAISE, rounding=ROUND_HALF_UP))

    return {"decision": decision,
            "facts": {"income": m(income), "existing_emi": m(existing), "average_balance": m(average),
                      "bounces": bounces, "proposed_emi": m(proposed), "foir": m(foir)},
            "labels": labels,
            "net": [float(s.net) for s in case.slips],
            "rules": rules, "issues": issues}


def digest(root):
    """sha256 of a deterministic tar: sorted paths, zero mtimes, fixed owner and mode."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        paths = sorted([root / "truth.json", *[p for p in (root / "cases").rglob("*") if p.is_file()]])
        for p in paths:
            data = p.read_bytes()
            info = tarfile.TarInfo(p.relative_to(root).as_posix())
            info.size, info.mtime, info.mode = len(data), 0, 0o644
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            tar.addfile(info, io.BytesIO(data))
    return hashlib.sha256(buf.getvalue()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--digest", action="store_true")
    a = ap.parse_args()
    if a.digest:
        print(digest(a.out))
        return
    truth = {}
    for c in cases():
        write(c, a.out)
        truth[c.cid] = {"split": "holdout2", "scenario": c.scenario, **reference(c)}
    with open(a.out / "truth.json", "w", encoding="utf8", newline="\n") as fh:
        fh.write(json.dumps(truth, ensure_ascii=False, indent=2) + "\n")
    for k, v in truth.items():
        print(k, v["decision"], v["facts"], [r for r, s in v["rules"].items() if s != "pass"])


if __name__ == "__main__":
    sys.exit(main())
