"""Independent held-out applicants and hand-logic reference answers.

Written from scratch for QA. It deliberately imports nothing from backend/ or
data/generate.py. The reference answers are computed here from the written
policy (docs/policy.md, policies/1.0.yaml) and the QA rule clarifications in
data/holdout/README.md, never by calling the application.

    python data/holdout/build.py            # writes cases/ and truth.json
    python data/holdout/build.py --check    # rebuild and verify truth.json is unchanged
"""

import argparse
import calendar
import json
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path
from statistics import median

import pymupdf

HERE = Path(__file__).resolve().parent
CASES_DIR = HERE / "cases"
PAISE = Decimal("0.01")
MARKER = "SYNTHETIC SAMPLE - fictional applicant, QA held-out set"

# ---------------------------------------------------------------- policy 1.0
MIN_INCOME = Decimal(25000)
FOIR_CAP = Decimal(50)
MAX_RETURNS = 1
WINDOW_DAYS = 90
MIN_BALANCE = Decimal(5000)
MISMATCH_PCT = Decimal(5)
TENURE = (6, 60)
REJECT_RULES = ("POL-001", "POL-002", "POL-003", "POL-009")


def D(x):
    return Decimal(str(x))


def rupees(x, indian=False):
    """Format a positive amount with paise."""
    x = D(x).quantize(PAISE)
    whole, paise = f"{x:.2f}".split(".")
    if not indian or len(whole) <= 3:
        return f"{int(whole):,}.{paise}"
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups + [tail]) + "." + paise


def installment(principal, annual_rate, months):
    """Reducing-balance EMI: P r (1+r)^n / ((1+r)^n - 1), half-up to paise."""
    p = D(principal)
    if D(annual_rate) == 0:
        return (p / months).quantize(PAISE, rounding=ROUND_HALF_UP)
    with localcontext() as ctx:
        ctx.prec = 60
        r = D(annual_rate) / 1200
        g = (1 + r) ** months
        value = p * r * g / (g - 1)
    return value.quantize(PAISE, rounding=ROUND_HALF_UP)


def principal_for(target, annual_rate, months):
    """Smallest principal (to paise) whose EMI equals target exactly."""
    with localcontext() as ctx:
        ctx.prec = 60
        r = D(annual_rate) / 1200
        factor = (1 - (1 + r) ** -months) / r if r else Decimal(months)
        guess = (D(target) * factor).quantize(PAISE)
    for delta in range(-300, 301):
        p = guess + delta * PAISE
        if installment(p, annual_rate, months) == D(target):
            return p
    raise ValueError("no principal hits the target EMI")


# ---------------------------------------------------------------- case model
@dataclass
class Row:
    day: date
    memo: str
    amount: Decimal
    label: str
    printed_delta: Decimal = Decimal(0)  # tamper: added to the printed balance only


@dataclass
class Slip:
    month: tuple
    gross: Decimal
    deductions: Decimal
    net: Decimal
    style: str = "text"  # text | scan | hindi | marathi | unsupported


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
    months_rows: dict = field(default_factory=dict)  # (y, m) -> [Row]
    slips: dict = field(default_factory=dict)  # (y, m) -> Slip
    missing_statements: tuple = ()
    layout: dict = field(default_factory=dict)
    statement_supported: bool = True
    upload: str = "ok"  # ok | corrupted | not_pdf
    scenario: str = ""


def core_months(application):
    end = application.replace(day=1) - timedelta(days=1)
    out = []
    for _ in range(3):
        out.insert(0, (end.year, end.month))
        end = end.replace(day=1) - timedelta(days=1)
    return out


def last_day(ym):
    return calendar.monthrange(*ym)[1]


def d(ym, day):
    return date(ym[0], ym[1], day)


# ---------------------------------------------------------------- case data
def base_case(cid, name, employer, bank, application, principal, rate, months,
              opening, net, gross=None, pay_day=1, salary_memo="NEFT SALARY {emp}",
              emis=(), extras=(), nets=None, layout=None, scenario=""):
    """Three consistent months. extras: callables (ym, index) -> list[Row]."""
    case = Case(cid, name, employer, bank, application, D(principal), D(rate), months,
                D(opening), layout=layout or {}, scenario=scenario)
    for i, ym in enumerate(core_months(application)):
        month_net = D(nets[i]) if nets else D(net)
        g = D(gross) + (month_net - D(net)) if gross else month_net + D(4200)
        case.slips[ym] = Slip(ym, g, g - month_net, month_net)
        rows = [Row(d(ym, pay_day), salary_memo.format(emp=employer.split()[0].upper()),
                    month_net, "salary")]
        for day, memo, amount in emis:
            rows.append(Row(d(ym, day), memo, -D(amount), "emi"))
        for make in extras:
            rows.extend(make(ym, i))
        case.months_rows[ym] = rows
    return case


def monthly(day, memo, amount, label):
    return lambda ym, i: [Row(d(ym, min(day, last_day(ym))), memo, D(amount), label)]


def only(index, day, memo, amount, label):
    return lambda ym, i: [Row(d(ym, day), memo, D(amount), label)] if i == index else []


def living(rent_day=5, rent=-14500, memo="RENT TO LANDLORD K RAO"):
    return [
        monthly(rent_day, memo, rent, "other"),
        lambda ym, i: [Row(d(ym, 11), "BESCOM ELECTRICITY BILL", D(-1284.50) - 37 * i, "other")],
        lambda ym, i: [Row(d(ym, 17), "UPI/SWIGGY/FOOD ORDER", D(-612) - 55 * i, "other")],
        monthly(24, "ATM CASH WDL MG ROAD", -3000, "other"),
    ]


def build_cases():
    C = []
    # H01 clean approve, varying net pay (median), debit/credit columns.
    C.append(base_case(
        "H01", "Pallavi Nerurkar", "Kestrel Analytics Pvt Ltd", "Sahyadri Cooperative Bank",
        date(2026, 12, 1), 350000, 13.5, 36, 42000, 71250, gross=78000, pay_day=30,
        nets=(71250, 71250, 73900),
        emis=((5, "NACH HDFC PERSONAL LOAN 4471", 11400),),
        extras=living() + [monthly(20, "SIP ACH AXIS MUTUAL FUND", -5000, "other")],
        scenario="Clean file; October slip includes arrears so the median matters"))
    # H02 multiple income sources.
    C.append(base_case(
        "H02", "Farhan Lokhandwala", "Brightwater Logistics LLP", "Konkan Urban Bank",
        date(2027, 1, 1), 250000, 14, 30, 23500, 56800, gross=61000, pay_day=2,
        salary_memo="PAYROLL CR {emp} LOGISTICS",
        emis=((8, "EMI HDFC CONSUMER DURABLE", 2450),),
        extras=living(rent=-11000) + [
            monthly(6, "RENT RECEIVED FLAT 2B TENANT", 12000, "other"),
            only(0, 19, "NEFT FREELANCE DESIGN FEE", 18000, "other"),
            only(2, 21, "NEFT FREELANCE DESIGN FEE", 7500, "other"),
            monthly(14, "NETFLIX SUBSCRIPTION", -649, "subscription"),
        ],
        layout={"columns": "credit debit", "narration": "Particulars"},
        scenario="Salary plus rent received plus irregular freelance credits; only payslip net counts"))
    # H03 ambiguous narrations, no 'salary' word on payroll.
    C.append(base_case(
        "H03", "Revathi Subramaniam", "Orchid Biosystems Ltd", "Malabar Federal Bank",
        date(2026, 11, 1), 300000, 12.5, 24, 61000, 83300, gross=91500, pay_day=1,
        salary_memo="NEFT CR-ORCHD BIOSYS-MONTHLY",
        emis=((4, "ACH D- TATA CAPITAL LTD", 6300), (7, "SI HDFC BANK AUTO LN", 12100)),
        extras=living(memo="UPI/R SHARMA/HOUSEHOLD") + [
            monthly(9, "IMPS P2A 9912 SELF SB", -10000, "transfer"),
            monthly(12, "NACH HOUSING SOCIETY MAINTENANCE", -3200, "other"),
            only(1, 15, "ECS CAR INSURANCE RENEWAL", -18450, "other"),
        ],
        layout={"amount": True, "dates": "%Y-%m-%d"},
        scenario="Payroll and two loans without the words salary/EMI; insurance and society mandates are not loans"))
    # H04 payslip net contradicts bank credit (> 5 percent).
    h04 = base_case(
        "H04", "Gaurav Deshmukh", "Tidewater Shipping Agencies", "Sahyadri Cooperative Bank",
        date(2026, 12, 1), 220000, 12, 24, 30500, 64000, gross=70000, pay_day=28,
        emis=((6, "NACH BAJAJ FINANCE EMI", 7000),),
        extras=living(rent=-12500),
        scenario="Slip says 64,000 but the bank credit is 58,500 each month")
    for ym, rows in h04.months_rows.items():
        rows[0].amount = D(58500)
    C.append(h04)
    # H05 tampered printed balance.
    h05 = base_case(
        "H05", "Sneha Kulkarni", "Lumen Retail Pvt Ltd", "Deccan Merchants Bank",
        date(2027, 1, 1), 180000, 13, 24, 15200, 47500, gross=51800, pay_day=1,
        emis=((10, "ECS TWO WHEELER FINANCE", 5200),),
        extras=living(rent=-9500),
        layout={"dates": "%d-%m-%Y", "labels": "alt"},
        scenario="One November running balance printed INR 25,000 higher than the arithmetic")
    nov = h05.months_rows[core_months(h05.application)[1]]
    nov[2].printed_delta = D(25000)
    C.append(h05)
    # H06 several EMIs; FOIR fails only if every loan is recognised.
    C.append(base_case(
        "H06", "Harish Venkataraman", "Northgate Infra Projects", "Malabar Federal Bank",
        date(2026, 12, 1), 416000, 11, 48, 52000, 80000, gross=88000, pay_day=30,
        emis=((3, "ECS CAR INSTALMENT", 9850), (7, "NACH DR BAJAJ FINSERV", 3200),
              (10, "SBI HOME LOAN EMI 7781", 18600)),
        extras=living(rent=-6000),
        scenario="Three existing loans; missing the BAJAJ FINSERV debit would wrongly pass FOIR"))
    # H07 one bounce inside and one just outside the 90-day window -> 1 counted.
    h07 = base_case(
        "H07", "Ishita Banerjee", "Kestrel Analytics Pvt Ltd", "Konkan Urban Bank",
        date(2026, 12, 1), 200000, 12, 24, 26000, 52000, gross=56500, pay_day=1,
        emis=((5, "NACH ICICI PERSONAL LOAN", 6000),),
        extras=living(rent=-10500),
        layout={"columns": "credit debit", "narration": "Description"},
        scenario="Returns on 2 Sep (day D-90, outside) and 14 Oct (inside); window is [D-89, D]")
    sep, octo, _ = core_months(h07.application)
    h07.months_rows[sep].append(Row(d(sep, 2), "NACH RTN CHG INSUFFICIENT BAL", D(-590), "bounce"))
    h07.months_rows[octo].append(Row(d(octo, 14), "ECS RETURN CHARGES", D(-590), "bounce"))
    C.append(h07)
    # H08 two bounces inside, one outside -> Reject.
    h08 = base_case(
        "H08", "Tanvir Qureshi", "Lumen Retail Pvt Ltd", "Deccan Merchants Bank",
        date(2027, 1, 1), 150000, 14, 18, 21000, 45000, gross=48600, pay_day=2,
        emis=((6, "EMI KOTAK CAR LOAN", 4000),),
        extras=living(rent=-9000),
        layout={"amount": True, "dates": "%Y-%m-%d", "narration": "Memo"},
        scenario="Returns on 3 Oct (outside), 4 Oct (first day inside) and 18 Dec; two count")
    o, n, dec = core_months(h08.application)
    h08.months_rows[o] += [
        Row(d(o, 3), "CHQ RETURNED FUNDS INSUFFICIENT", D(-500), "bounce"),
        Row(d(o, 4), "ACH DEBIT RETURN FEE", D(-500), "bounce"),
    ]
    h08.months_rows[dec].append(Row(d(dec, 18), "NACH RTN CHG INSUFFICIENT BAL", D(-500), "bounce"))
    C.append(h08)
    # H09 FOIR 40 paise above the cap -> Reject.
    C.append(base_case(
        "H09", "Meghna Iyer", "Orchid Biosystems Ltd", "Sahyadri Cooperative Bank",
        date(2026, 11, 1), principal_for("18000.40", 10.5, 36), 10.5, 36, 48000, 60000,
        gross=65400, pay_day=1, emis=((5, "NACH ICICI HOME LOAN", 12000),),
        extras=living(rent=-8000),
        scenario="Existing 12,000 plus proposed 18,000.40 = 30,000.40 against a 30,000 cap"))
    # H10 FOIR 50 paise below the cap; February-April quarter -> Approve.
    C.append(base_case(
        "H10", "Aniket Sawant", "Brightwater Logistics LLP", "Konkan Urban Bank",
        date(2026, 5, 1), principal_for("17999.50", 11.25, 30), 11.25, 30, 39000, 60000,
        gross=64800, pay_day=27, emis=((4, "EMI AXIS BANK PERSONAL LOAN", 12000),),
        extras=living(rent=-8000),
        layout={"dates": "%d-%m-%Y"},
        scenario="Existing 12,000 plus proposed 17,999.50; statements Feb-Apr cover exactly 89 days"))
    # H11 income just below minimum, otherwise clean -> Reject.
    C.append(base_case(
        "H11", "Lata Gaikwad", "Sunrise Facility Services", "Deccan Merchants Bank",
        date(2026, 12, 1), 60000, 15, 12, 14500, 24950, gross=26750, pay_day=1,
        extras=[monthly(5, "RENT TO LANDLORD P JADHAV", -7000, "other"),
                monthly(16, "UPI/DMART/GROCERY", -3900, "other")],
        scenario="Median net pay 24,950 is below 25,000"))
    # H12 income below minimum and a missing statement -> Reject under the clarified rule.
    h12 = base_case(
        "H12", "Sachin Pawar", "Sunrise Facility Services", "Malabar Federal Bank",
        date(2027, 1, 1), 50000, 16, 12, 12800, 24600, gross=26100, pay_day=1,
        extras=[monthly(5, "RENT TO LANDLORD S MORE", -6500, "other"),
                monthly(16, "UPI/DMART/GROCERY", -3400, "other")],
        scenario="Three text slips at 24,600; October statement missing")
    h12.missing_statements = (core_months(h12.application)[0],)
    C.append(h12)
    # H13 November slip missing and no November salary credit.
    h13 = base_case(
        "H13", "Rohini Mhatre", "Tidewater Shipping Agencies", "Sahyadri Cooperative Bank",
        date(2026, 12, 1), 150000, 12, 24, 36000, 49000, gross=53000, pay_day=3,
        emis=((7, "NACH HDB FINANCIAL SERVICES", 3900),),
        extras=living(rent=-9000),
        scenario="Salary delayed: no November slip and no November salary credit")
    last = core_months(h13.application)[2]
    del h13.slips[last]
    h13.months_rows[last] = [r for r in h13.months_rows[last] if r.label != "salary"]
    C.append(h13)
    # H14 scanned English November payslip -> Refer until verified.
    h14 = base_case(
        "H14", "Vikram Joshi", "Northgate Infra Projects", "Konkan Urban Bank",
        date(2027, 1, 1), 280000, 12, 36, 33000, 66400, gross=72600, pay_day=1,
        emis=((6, "NACH LIC HFL HOME LOAN", 9100),),
        extras=living(rent=-12000),
        scenario="December payslip is an image-only scan")
    h14.slips[core_months(h14.application)[2]].style = "scan"
    C.append(h14)
    # H15 bilingual Hindi payslips (text layer) -> Approve.
    h15 = base_case(
        "H15", "Pooja Chaturvedi", "Ganga Textiles Pvt Ltd", "Deccan Merchants Bank",
        date(2026, 12, 1), 200000, 12, 24, 28000, 45500, gross=49500, pay_day=1,
        emis=((9, "NACH PNB HOUSING LOAN", 5500),),
        extras=living(rent=-9000),
        scenario="Payslips use Hindi labels for month, gross and deductions")
    for s in h15.slips.values():
        s.style = "hindi"
    C.append(h15)
    # H16 Marathi payslips -> unsupported -> Refer.
    h16 = base_case(
        "H16", "Omkar Bhosale", "Sahyadri Agro Foods", "Sahyadri Cooperative Bank",
        date(2026, 11, 1), 180000, 12, 24, 30500, 52000, gross=56500, pay_day=1,
        emis=((6, "NACH MAHINDRA FINANCE", 4800),),
        extras=living(rent=-9000),
        scenario="Payslips written in Marathi; outside the supported languages")
    for s in h16.slips.values():
        s.style = "marathi"
    C.append(h16)
    # H17 unsupported statement columns -> safe Refer.
    h17 = base_case(
        "H17", "Nikhil Rane", "Kestrel Analytics Pvt Ltd", "Malabar Federal Bank",
        date(2027, 1, 1), 250000, 12, 24, 40000, 68000, gross=74000, pay_day=1,
        emis=((5, "NACH HDFC CAR LOAN", 7200),),
        extras=living(),
        scenario="Statement uses Withdrawal/Deposit columns that the parser does not claim to support")
    h17.statement_supported = False
    C.append(h17)
    # H18 unsupported payslip net label -> safe Refer.
    h18 = base_case(
        "H18", "Kavya Menon", "Orchid Biosystems Ltd", "Konkan Urban Bank",
        date(2026, 12, 1), 200000, 12, 24, 31000, 45000, gross=49000, pay_day=1,
        emis=((5, "NACH ICICI PERSONAL LOAN", 4500),),
        extras=living(rent=-9000),
        scenario="Payslips print 'Net Pay (INR):', an unsupported label")
    for s in h18.slips.values():
        s.style = "unsupported"
    C.append(h18)
    # H19 corrupted PDF, H20 non-PDF: the upload must be refused.
    for cid, kind, nm in (("H19", "corrupted", "Deepa Salvi"), ("H20", "not_pdf", "Arjun Kamat")):
        c = base_case(cid, nm, "Lumen Retail Pvt Ltd", "Deccan Merchants Bank",
                      date(2026, 12, 1), 100000, 12, 24, 20000, 40000, pay_day=1,
                      scenario=f"statement.pdf is a {kind.replace('_', '-')} file")
        c.upload = kind
        C.append(c)
    # H21 tenure outside 6-60 months -> Reject.
    C.append(base_case(
        "H21", "Shalini Prabhu", "Northgate Infra Projects", "Sahyadri Cooperative Bank",
        date(2027, 1, 1), 500000, 12, 72, 45000, 75000, gross=82000, pay_day=1,
        emis=((5, "NACH AXIS AUTO LOAN", 6500),),
        extras=living(),
        layout={"columns": "credit debit", "narration": "Narration", "labels": "alt"},
        scenario="Requested tenure of 72 months"))
    return C


# ---------------------------------------------------------------- rendering
def text(page, x, y, s, size=9, right=False, bold=False):
    font = "hebo" if bold else "helv"
    if right:
        x -= pymupdf.get_text_length(s, fontname=font, fontsize=size)
    page.insert_text((x, y), s, fontname=font, fontsize=size)


def footer(page):
    text(page, 36, 770, MARKER, 8)


def sorted_rows(case, ym):
    return sorted(case.months_rows[ym], key=lambda r: r.day)


def month_balances(case):
    """Opening balance of each core month under continuous arithmetic."""
    bal, out = case.opening, {}
    for ym in core_months(case.application):
        out[ym] = bal
        bal += sum((r.amount for r in case.months_rows[ym]), Decimal(0))
    return out


def render_statement(case, doc, ym, opening):
    lay = case.layout
    fmt = lay.get("dates", "%d/%m/%Y")
    alt = lay.get("labels") == "alt"
    page = doc.new_page(width=612, height=792)
    text(page, 36, 50, f"{case.bank}", 15, bold=True)
    text(page, 36, 68, "Savings account - monthly statement", 10)
    text(page, 36, 100, ("Customer name: " if alt else "Account holder: ") + case.name, 10)
    text(page, 36, 116, "Account no: XXXXXXXX" + str(4000 + int(case.cid[1:]) * 37), 10)
    start, end = d(ym, 1), d(ym, last_day(ym))
    sep = " through " if alt else " to "
    text(page, 36, 132, ("Period: " if alt else "Statement period: ")
         + start.strftime(fmt) + sep + end.strftime(fmt), 10)
    text(page, 36, 148, ("Balance brought forward: INR " if alt else "Opening balance: ")
         + rupees(opening, indian=alt), 10)
    if not case.statement_supported:
        headers, xs = ["Txn Date", "Description", "Withdrawal", "Deposit", "Balance"], None
    elif lay.get("amount"):
        headers = ["Posting date", lay.get("narration", "Memo"), "Amount", "Running balance"]
    else:
        cols = lay.get("columns", "debit credit").title().split()
        headers = ["Date", lay.get("narration", "Narration"), *cols, "Balance"]
    amount_mode = bool(lay.get("amount")) and case.statement_supported
    credit_first = lay.get("columns") == "credit debit"
    y = 180
    if amount_mode:
        rights = [None, None, 460, 570]
    else:
        rights = [None, None, 395, 480, 570]
    for i, h in enumerate(headers):
        if i < 2:
            text(page, 36 if i == 0 else 110, y, h, 9, bold=True)
        else:
            text(page, rights[i], y, h, 9, right=True, bold=True)
    bal = opening
    for row in sorted_rows(case, ym):
        y += 19
        bal += row.amount
        printed = bal + row.printed_delta
        cells = [row.day.strftime(fmt), row.memo]
        if amount_mode:
            cells += [("+" if row.amount > 0 else "-") + rupees(abs(row.amount))]
        else:
            debit = rupees(-row.amount) if row.amount < 0 else "-"
            credit = rupees(row.amount) if row.amount > 0 else "-"
            cells += [credit, debit] if credit_first else [debit, credit]
        cells.append(rupees(printed))
        text(page, 36, y, cells[0])
        text(page, 110, y, cells[1])
        for i in range(2, len(cells)):
            text(page, rights[i], y, cells[i], right=True)
    text(page, 36, y + 30, ("Balance carried forward: INR " if alt else "Closing balance: ")
         + rupees(bal, indian=alt), 10, bold=True)
    footer(page)
    return bal


def slip_lines(case, slip):
    y, m = slip.month
    basic = (slip.gross * D("0.52")).quantize(Decimal(1))
    hra = (slip.gross * D("0.2")).quantize(Decimal(1))
    special = slip.gross - basic - hra
    pt = Decimal(200)
    pf = min((basic * D("0.12")).quantize(Decimal(1)), slip.deductions - pt)
    tds = slip.deductions - pf - pt
    net_label = "Net Pay (INR)" if slip.style == "unsupported" else "Net pay"
    return [
        ("Employee", case.name),
        ("Employee ID", f"{case.employer[:2].upper()}-{1000 + int(case.cid[1:]) * 7}"),
        ("Pay month", f"{y}-{m:02}"),
        ("Basic", rupees(basic)),
        ("House rent allowance", rupees(hra)),
        ("Special allowance", rupees(special)),
        ("Gross earnings", rupees(slip.gross)),
        ("Provident fund", rupees(pf)),
        ("Professional tax", rupees(pt)),
        ("Income tax (TDS)", rupees(tds)),
        ("Total deductions", rupees(slip.deductions)),
        (net_label, rupees(slip.net)),
    ]


HINDI = {"Pay month": "वेतन माह", "Gross earnings": "सकल वेतन", "Total deductions": "कटौती"}
MARATHI = {
    "Employee": "कर्मचारी", "Pay month": "वेतन महिना", "Gross earnings": "एकूण वेतन",
    "Total deductions": "एकूण कपात", "Net pay": "निव्वळ वेतन",
}


def render_slip(case, doc, slip):
    page = doc.new_page(width=612, height=792)
    lines = slip_lines(case, slip)
    if slip.style == "scan":
        with pymupdf.open() as tmp:
            src = tmp.new_page(width=612, height=792)
            text(src, 40, 70, case.employer + " - Payslip", 18, bold=True)
            for i, (k, v) in enumerate(lines):
                text(src, 40, 130 + 38 * i, f"{k}: {v}", 16)
            text(src, 40, 700, "SYNTHETIC SAMPLE", 16)
            pix = src.get_pixmap(dpi=200, colorspace=pymupdf.csGRAY)
            page.insert_image(page.rect, stream=pix.tobytes("png"))
        return
    title = {"hindi": "वेतन पर्ची", "marathi": "पगार पत्रक"}.get(slip.style)
    if title:
        page.insert_htmlbox(pymupdf.Rect(36, 30, 576, 60),
                            f'<p style="font-size:15pt;margin:0">{title}</p>')
    text(page, 36, 80, case.employer + " - Payslip", 14, bold=True)
    y = 120
    for k, v in lines:
        table = HINDI if slip.style == "hindi" else MARATHI if slip.style == "marathi" else {}
        if k in table:
            page.insert_htmlbox(pymupdf.Rect(36, y - 13, 576, y + 9),
                                f'<p style="font-size:10pt;margin:0">{table[k]}: {v}</p>')
        else:
            text(page, 36, y, f"{k}: {v}", 10)
        y += 24
    footer(page)


def check_balances(case):
    bal = case.opening
    for ym in core_months(case.application):
        for row in sorted_rows(case, ym):
            bal += row.amount
            if bal < 0:
                raise ValueError(f"{case.cid} balance goes negative on {row.day}")


def write_case(case):
    check_balances(case)
    folder = CASES_DIR / case.cid
    folder.mkdir(parents=True, exist_ok=True)
    terms = {
        "name": case.name,
        "principal": float(case.principal),
        "annual_rate": float(case.rate),
        "months": case.months,
        "application_date": case.application.isoformat(),
    }
    with open(folder / "terms.json", "w", encoding="utf8", newline="\n") as fh:
        fh.write(json.dumps(terms, indent=2) + "\n")
    if case.upload == "not_pdf":
        (folder / "statement.pdf").write_bytes(
            b"Account holder: " + case.name.encode() + b"\nThis is a plain text export, not a PDF.\n")
    elif case.upload == "corrupted":
        (folder / "statement.pdf").write_bytes(
            b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R\n"
            + bytes(range(256)) * 8 + b"\n%%EOF-truncated")
    else:
        with pymupdf.open() as bank:
            balances = month_balances(case)
            for ym in core_months(case.application):
                if ym not in case.missing_statements:
                    render_statement(case, bank, ym, balances[ym])
            bank.save(folder / "statement.pdf", garbage=3, deflate=True, no_new_id=True)
    with pymupdf.open() as pay:
        for ym in core_months(case.application):
            if ym in case.slips:
                render_slip(case, pay, case.slips[ym])
        pay.save(folder / "salary.pdf", garbage=3, deflate=True, no_new_id=True)


# ---------------------------------------------------------------- hand-logic truth
def reference(case):
    """Expected outcome from the written policy, independent of application code."""
    if case.upload != "ok":
        return {"decision": "UploadRejected", "facts": {}, "labels": [], "net": [],
                "rules": {}, "issues": ["Upload must be refused: not a readable PDF."]}
    months = core_months(case.application)
    issues = []
    stmt_ok = {ym: case.statement_supported and ym not in case.missing_statements
               for ym in months}
    if not case.statement_supported:
        issues.append("Statement pages use unsupported columns.")
    slip_read = {}  # ym -> (net, verified)
    for ym in months:
        s = case.slips.get(ym)
        if not s:
            continue
        if s.style in ("text", "hindi"):
            slip_read[ym] = (s.net, True)
        elif s.style == "scan":
            slip_read[ym] = (s.net, False)
            issues.append(f"Scanned payslip {ym} needs field verification.")
        else:
            issues.append(f"Payslip {ym} in an unsupported layout or language.")
    tampered = any(r.printed_delta for ym in months if stmt_ok[ym] for r in case.months_rows[ym])
    if tampered:
        issues.append("A printed running balance does not reconcile.")

    # Transaction labels in statement order (only pages that can be read).
    labels = [r.label for ym in months if stmt_ok[ym] for r in sorted_rows(case, ym)]

    # Income: median of three readable slips.
    income = median([v[0] for v in slip_read.values()]) if len(slip_read) == 3 else None
    income_verified = income is not None and all(v[1] for v in slip_read.values())

    full_bank = all(stmt_ok.values())
    emi_sets = [sorted(-r.amount for r in case.months_rows[ym] if r.label == "emi")
                for ym in months] if full_bank else []
    existing = sum(emi_sets[0], Decimal(0)) if full_bank and all(s == emi_sets[0] for s in emi_sets) else None

    average = None
    if full_bank:
        total, days, bal = Decimal(0), 0, case.opening
        for ym in months:
            by_day = {}
            for r in case.months_rows[ym]:
                by_day[r.day] = by_day.get(r.day, Decimal(0)) + r.amount
            for dd in range(1, last_day(ym) + 1):
                bal += by_day.get(d(ym, dd), Decimal(0))
                total += bal
                days += 1
        average = (total / days).quantize(PAISE, rounding=ROUND_HALF_UP)

    # Returns: window [D-89, D]; complete when statements cover D-89 .. D-1.
    first_day = case.application - timedelta(days=WINDOW_DAYS - 1)
    covered = set()
    for ym in months:
        if stmt_ok[ym]:
            covered.update(d(ym, k) for k in range(1, last_day(ym) + 1))
    need = {first_day + timedelta(days=k) for k in range(WINDOW_DAYS - 1)}
    bounces = None
    if need <= covered:
        bounces = sum(1 for ym in months if stmt_ok[ym] for r in case.months_rows[ym]
                      if r.label == "bounce" and first_day <= r.day <= case.application)
    else:
        issues.append("Statements do not cover the return window.")

    proposed = installment(case.principal, case.rate, case.months)
    foir = None
    if income is not None and existing is not None:
        foir = (existing + proposed) * 100 / income

    salary_counts = {ym: [r.amount for r in case.months_rows[ym] if r.label == "salary"]
                     for ym in months if stmt_ok[ym]}
    regular = None
    if full_bank:
        regular = all(len(v) == 1 for v in salary_counts.values())
    mismatch = None
    if regular and income is not None:
        mismatch = max(abs(sum(salary_counts[ym]) - slip_read[ym][0]) * 100 / slip_read[ym][0]
                       for ym in months)
    complete = sum(1 for ym in months if stmt_ok[ym] and ym in slip_read)

    def status(ok):
        return "unknown" if ok is None else "pass" if ok else "fail"

    rules = {
        "POL-001": status(None if income is None else income >= MIN_INCOME),
        "POL-002": status(None if foir is None else foir <= FOIR_CAP),
        "POL-003": status(None if bounces is None else bounces <= MAX_RETURNS),
        "POL-004": status(None if average is None else average >= MIN_BALANCE),
        "POL-005": status(None if mismatch is None else mismatch <= MISMATCH_PCT),
        "POL-006": status(complete == 3),
        "POL-007": status(regular),
        "POL-008": status(not issues),
        "POL-009": status(TENURE[0] <= case.months <= TENURE[1]),
    }
    # Clarified precedence: a Reject rule failing on verified, undisputed inputs rejects.
    verified = {
        "POL-001": income_verified,
        "POL-002": income_verified and full_bank and not tampered,
        "POL-003": not tampered,
        "POL-009": True,
    }
    if any(rules[k] == "fail" and verified[k] for k in REJECT_RULES):
        decision = "Reject"
    elif any(v != "pass" for v in rules.values()):
        decision = "Refer"
    else:
        decision = "Approve"

    def money(x):
        return None if x is None else float(D(x).quantize(PAISE, rounding=ROUND_HALF_UP))

    facts = {
        "income": money(income),
        "existing_emi": money(existing),
        "average_balance": money(average),
        "bounces": bounces,
        "proposed_emi": money(proposed),
        "foir": money(foir),
    }
    nets = [float(slip_read[ym][0]) for ym in months if ym in slip_read]
    return {"decision": decision, "facts": facts, "labels": labels, "net": nets,
            "rules": rules, "issues": issues}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="verify truth.json is unchanged")
    args = ap.parse_args()
    cases = build_cases()
    truth = {}
    for case in cases:
        check_balances(case)
        if not args.check:
            write_case(case)
        ref = reference(case)
        truth[case.cid] = {"split": "holdout", "scenario": case.scenario, **ref}
    blob = json.dumps(truth, ensure_ascii=False, indent=2) + "\n"
    target = HERE / "truth.json"
    if args.check:
        if json.loads(target.read_text(encoding="utf8")) != json.loads(blob):
            sys.exit("truth.json differs from the hand-logic reference")
        print("truth.json matches the reference")
        return
    with open(target, "w", encoding="utf8", newline="\n") as fh:
        fh.write(blob)
    for cid, t in truth.items():
        print(cid, t["decision"], t["facts"], t["rules"] and
              [k for k, v in t["rules"].items() if v != "pass"])


if __name__ == "__main__":
    main()
