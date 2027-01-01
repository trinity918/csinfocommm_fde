# Independent QA held-out set

This folder contains 21 fictional applicants (H01 to H21). QA built them from scratch in `build.py`. The script imports nothing from `backend/` or `data/generate.py`. It uses different names, employers, banks, narrations, amounts, tenures, rates, application dates and quarters (including February–April) from the development samples. Within the supported layouts, it varies column order (debit/credit versus credit/debit versus signed amount), date formats, field labels and Indian digit grouping.

```sh
python data/holdout/build.py          # regenerate cases/ and truth.json
python data/holdout/build.py --check  # confirm truth.json still equals the hand-logic reference
```

## How the reference answers were produced

`truth.json` is computed by `reference()` in `build.py` from the policy text in `docs/policy.md` and `policies/1.0.yaml`, plus the rule clarifications below. It never calls application code. It was frozen and committed **before** the application was run on any of these files.

Each case records:
- the expected draft decision
- six facts: income, existing EMI, average balance, returns, proposed EMI, FOIR
- the expected label of every readable transaction, in statement order
- the expected net pay of every readable payslip
- the expected status of each rule
- the expected issues

The proposed EMI uses P·r·(1+r)^n / ((1+r)^n − 1), rounded half-up to paise. The average balance is the mean of the reconstructed end-of-day balances over every day of the three calendar months before the application.

### Rule clarifications used (confirmed by the coordinator on 2027-01-02)

1. **Return window:** the 90 calendar days [D−89, D], where D is the application date. Coverage is complete when statements cover D−89 through D−1. Day D counts only if a supplied statement covers it.
2. **Precedence:**
   - A Reject-effect rule (POL-001, 002, 003, 009) that fails on verified, undisputed inputs gives **Reject**, whatever the other rules say.
   - An unverified OCR amount, or an unresolved classification or reconciliation issue touching a failing rule's inputs, makes that rule unknown, which gives Refer.
   - EMIs from a statement with a printed-balance tamper count as disputed.
   - Otherwise any unknown or failed rule gives Refer, and a full pass gives Approve.
3. **Obligations:** only loan instalments count toward FOIR. Insurance premiums, SIPs, society maintenance, rent and subscriptions are not obligations.
4. **Scans:** a scanned payslip is readable but unverified until an officer confirms each amount. The evaluation applies no verification, so it expects Refer.
5. **Unsupported documents:** an unsupported layout or language (Marathi labels, "Net Pay (INR):", Withdrawal/Deposit columns) must fail safely. The page yields no figures, a warning is raised, and the draft is Refer.
6. **Bad files:** a corrupted or non-PDF upload must be refused. The expected outcome is `UploadRejected`.

## Cases

| ID | Scenario | Expected |
|---|---|---|
| H01 | Clean file. The October slip includes arrears, so the median matters | Approve |
| H02 | Salary plus rent received plus irregular freelance credits | Approve |
| H03 | Payroll and two loans worded without "salary" or "EMI" (ACH TATA CAPITAL, SI … AUTO LN). Insurance and society mandates | Approve |
| H04 | Slip net 64,000 against a bank credit of 58,500 | Refer (POL-005) |
| H05 | One printed running balance is INR 25,000 too high | Refer (POL-008) |
| H06 | Three loans including ECS CAR INSTALMENT and NACH DR BAJAJ FINSERV. FOIR is 53.0% only if all are found | Reject (POL-002) |
| H07 | Returns on D−90 (outside) and inside the window. One counts | Approve |
| H08 | Returns on D−90 (outside), D−89 (inside) and later. Two count | Reject (POL-003) |
| H09 | Obligations 40 paise above the 50% cap | Reject (POL-002) |
| H10 | Obligations 50 paise below the cap. February–April quarter of 89 days | Approve |
| H11 | Median net pay 24,950 | Reject (POL-001) |
| H12 | Net pay 24,600 from three text slips. October statement missing | Reject (clarified precedence) |
| H13 | No November slip and no November salary credit | Refer |
| H14 | Image-only December payslip (English) | Refer until verified |
| H15 | Payslips with Hindi labels for month, gross and deductions (text layer) | Approve |
| H16 | Payslips in Marathi (unsupported language) | Refer |
| H17 | Statement with unsupported Withdrawal/Deposit columns | Refer |
| H18 | Payslips with unsupported "Net Pay (INR):" label | Refer |
| H19 | Corrupted PDF | UploadRejected |
| H20 | Plain text file named statement.pdf | UploadRejected |
| H21 | Requested tenure of 72 months | Reject (POL-009) |

Six of these cases separate the current rules from earlier behaviour: H07 and H08 (the window), H12 (precedence), and H03, H06 and H15 (narration and language robustness).

## Known limits of this set

- It still uses the two statement families the parser claims to support, so it does not measure arbitrary bank templates.
- The Devanagari text layer produced by PyMuPDF garbles conjuncts such as शुद्ध and कर्मचारी. The Hindi case therefore keeps "Employee" and "Net pay" in English, which is a common bilingual format.
- The scanned slip is a clean render, not a photo.
