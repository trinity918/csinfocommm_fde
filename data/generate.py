"""Regenerate fictional PDFs. No policy, labels or test outcomes are used here."""

import calendar
from dataclasses import dataclass
import json
from pathlib import Path

import pymupdf as pdf


@dataclass(frozen=True)
class File:
    name: str
    pay: int
    emi: int
    principal: int
    reserve: int
    layout: str = "A"
    rate: int = 12
    credit: int | None = None
    returns: tuple = ()
    missing: int | None = None
    discrepancy: bool = False
    sweep: int = 0
    scanned: bool = False
    payroll_ref: str = ""
    loan_ref: str = ""
    extras: tuple = ()


FILES = (
    File("Ira Dev", 68000, 8500, 300000, 18000),
    File("Nayan Roe", 44000, 16500, 220000, 11500, "B"),
    File("Mili Vora", 55000, 7000, 200000, 12700, credit=46000),
    File("Kiran Dhar", 48000, 4500, 185000, 16300, "B", sweep=17500),
    File("Asha Tej", 30000, 5000, 240000, 7000, rate=0),
    File("Ravi Naik", 23000, 2500, 90000, 8100, "B"),
    File(
        "Diya Pai",
        62000,
        9200,
        290000,
        14100,
        returns=(8, 9),
        payroll_ref="SAL CREDIT SOLA",
        loan_ref="ECS CAR INSTALMENT",
        extras=((7, 11, "QUARTERLY BONUS SOLA", 9500),),
    ),
    File(
        "Arun Kale",
        73000,
        6000,
        320000,
        17800,
        "B",
        missing=8,
        payroll_ref="SALARY CR / SOLA",
    ),
    File(
        "Tara Rai",
        51000,
        3100,
        295000,
        9500,
        discrepancy=True,
        loan_ref="LOAN REPAYMENT / VEHICLE",
        extras=((8, 18, "SHOP REFUND", 780),),
    ),
    File("Neel Das", 35000, 6500, 130000, 920, "B"),
    File(
        "Meera Jog",
        53000,
        7600,
        320000,
        13500,
        "B",
        returns=(7,),
        payroll_ref="NEFT MONTHLY WAGES",
        loan_ref="AUTO LOAN EMI",
        extras=tuple((m, 14, "STREAMING SUBSCRIPTION", -199) for m in (7, 8, 9)),
    ),
    File("Rina Shah", 58000, 8100, 260000, 18500, scanned=True),
)
MONTHS = (7, 8, 9)
# One-line descriptions for the sample catalogue. Written from the inputs
# above, not from any expected outcome.
SCENARIOS = {
    "Ira Dev": "Salaried applicant with one car-loan EMI and steady balances.",
    "Nayan Roe": "Large existing EMI alongside the new loan request.",
    "Mili Vora": "Salary credit lower than the payslip's net pay.",
    "Kiran Dhar": "Monthly savings sweep that is not a loan repayment.",
    "Asha Tej": "Zero-interest request with a high obligation ratio.",
    "Ravi Naik": "Modest salary with a small existing EMI.",
    "Diya Pai": "Returned NACH payments, a bonus credit and instalment wording.",
    "Arun Kale": "One month of bank statement is missing.",
    "Tara Rai": "A printed running balance that does not add up, plus a refund.",
    "Neel Das": "Salary swept out the day it arrives, leaving a very low balance.",
    "Meera Jog": "One returned payment, a streaming subscription and wages wording.",
    "Rina Shah": "Scanned Hindi payslip that needs officer verification.",
}
BLUE, INK = (0.02, 0.27, 0.36), (0.11, 0.16, 0.21)


def entries(case, month):
    credit = case.credit or case.pay
    # A low-reserve account moves funds to savings as soon as salary arrives.
    if case.reserve < 1000:
        return [
            (2, "PAYROLL / SOLA WORKS", credit),
            (2, "EMI CAR LOAN", -case.emi),
            (2, "TRANSFER TO OWN SAVINGS", case.emi - credit),
        ]
    rows = [
        (
            2,
            case.payroll_ref
            or (
                "NEFT SALARY SOLA WORKS"
                if case.layout == "A"
                else "PAYROLL / SOLA WORKS"
            ),
            credit,
        ),
        (5, case.loan_ref or "NACH EMI CAR LOAN 053", -case.emi),
        (7, "HOUSE RENT", -8000),
        (13, "POS GROCERY MARKET", -1740 - 35 * month),
    ]
    if case.sweep:
        rows.append((16, "AUTO DEBIT / SAVINGS SWEEP", -case.sweep))
    if month in case.returns:
        rows.append((19, "NACH RETURN CHARGE - INSUFFICIENT FUNDS", -350))
    rows.extend(
        (day, memo, amount) for m, day, memo, amount in case.extras if m == month
    )
    rows.sort()
    rows.append((22, "TRANSFER TO OWN SAVINGS", -sum(r[2] for r in rows)))
    return rows


def line(page, y, text, x=36, size=11, bold=False, right=False):
    font = "hebo" if bold else "helv"
    if right:
        x -= pdf.get_text_length(text, fontname=font, fontsize=size)
    page.insert_text(
        (x, y), text, fontname=font, fontsize=size, color=BLUE if bold else INK
    )


def sheet(doc, title):
    page = doc.new_page(width=612, height=792)
    page.draw_rect((36, 32, 576, 37), color=BLUE, fill=BLUE)
    line(page, 76, title, size=19, bold=True)
    line(
        page,
        750,
        "SYNTHETIC SAMPLE     /     All names and transactions are fictional.     /     INR",
        size=9,
    )
    return page


def statement(doc, case, month):
    alt = case.layout == "B"
    page = sheet(
        doc, "Monthly account activity" if alt else "Savings account statement"
    )
    last = calendar.monthrange(2026, month)[1]

    def date(day):
        return f"2026-{month:02}-{day:02}" if alt else f"{day:02}/{month:02}/2026"

    line(page, 122, ("Customer name: " if alt else "Account holder: ") + case.name)
    line(
        page,
        149,
        ("Period: " if alt else "Statement period: ") + f"{date(1)} to {date(last)}",
    )
    line(
        page,
        176,
        ("Balance brought forward: " if alt else "Opening balance: ")
        + f"{case.reserve:,.2f}",
    )
    cols = [36, 108, 467, 576] if alt else [36, 108, 396, 480, 576]
    titles = (
        ["Posting date", "Memo", "Amount", "Running balance"]
        if alt
        else ["Date", "Narration", "Debit", "Credit", "Balance"]
    )
    for i, title in enumerate(titles):
        line(page, 233, title, cols[i], 9, True, i >= 2)
    total = case.reserve
    for j, (day, note, amount) in enumerate(entries(case, month)):
        total += amount
        printed = total + (500 if case.discrepancy and month == 8 and day == 5 else 0)
        amounts = (
            [f"{amount:+,.2f}"]
            if alt
            else [
                f"{-amount:,.2f}" if amount < 0 else "-",
                f"{amount:,.2f}" if amount > 0 else "-",
            ]
        )
        cells = [date(day), note, *amounts, f"{printed:,.2f}"]
        y = 265 + 34 * j
        page.draw_line((36, y - 20), (576, y - 20), color=(0.82, 0.86, 0.88), width=0.5)
        for i, text in enumerate(cells):
            line(page, y, text, cols[i], 9, right=i >= 2)
    line(
        page,
        532,
        ("Balance carried forward: " if alt else "Closing balance: ") + f"{total:,.2f}",
        bold=True,
    )


def slip(doc, case, month):
    if case.scanned and month == 9:
        with pdf.open() as tmp:
            source = tmp.new_page(width=612, height=792)
            for y, text in [
                (65, "वेतन पर्ची"),
                (135, f"Employee: {case.name}"),
                (190, f"Pay month: 2026-{month:02}"),
                (262, f"सकल वेतन: {case.pay + 4000:,.2f}"),
                (320, "कटौती: 4,000.00"),
                (385, f"शुद्ध वेतन: {case.pay:,.2f}"),
                (665, "SYNTHETIC SAMPLE / INR"),
            ]:
                source.insert_htmlbox(
                    pdf.Rect(40, y, 572, y + 58),
                    f'<p style="font-size:20pt;margin:0">{text}</p>',
                )
            scan = source.get_pixmap(dpi=240, colorspace=pdf.csGRAY).tobytes()
            # Converting the image to a PDF page keeps resource names fixed,
            # so regeneration is byte-for-byte identical.
            with pdf.open(stream=scan, filetype="png") as image:
                with pdf.open(stream=image.convert_to_pdf(), filetype="pdf") as page:
                    doc.insert_pdf(page)
        return
    alt = case.layout == "B"
    page = sheet(
        doc,
        "Sola Works    /    Earnings statement"
        if alt
        else "Sola Works    /    Salary slip",
    )
    line(page, 132, ("Staff name: " if alt else "Employee: ") + case.name)
    line(page, 165, ("Salary month: " if alt else "Pay month: ") + f"2026-{month:02}")
    line(page, 244, f"Gross earnings: {case.pay + 4000:,.2f}")
    line(page, 282, "Total deductions: 4,000.00")
    line(
        page,
        341,
        ("Take home: " if alt else "Net pay: ") + f"{case.pay:,.2f}",
        size=14,
        bold=True,
    )


def generate(root):
    for index, case in enumerate(FILES, 1):
        folder = root / f"C{index:02}"
        folder.mkdir(parents=True, exist_ok=True)
        terms = dict(
            name=case.name,
            principal=case.principal,
            annual_rate=case.rate,
            months=24,
            application_date="2026-10-01",
        )
        # LF on every platform, matching .gitattributes, so samples stay byte-stable.
        (folder / "terms.json").write_bytes(
            (json.dumps(terms, indent=2) + "\n").encode("utf8")
        )
        with pdf.open() as bank, pdf.open() as payroll:
            for month in MONTHS:
                if month != case.missing:
                    statement(bank, case, month)
                slip(payroll, case, month)
            bank.save(folder / "statement.pdf", deflate=True, no_new_id=True)
            payroll.save(folder / "salary.pdf", deflate=True, no_new_id=True)


if __name__ == "__main__":
    generate(Path(__file__).resolve().parent / "samples")
