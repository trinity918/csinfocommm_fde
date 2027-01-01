# Synthetic document set

Run `python data/generate.py` to rebuild the 12 fictional folders in `data/samples`. Each contains application terms, monthly statements and payslips for July through September 2026. Every PDF is generated locally. No customer documents or downloaded bank templates are used.

| ID | Scenario | Policy 1.0 draft |
|---|---|---|
| C01 | Consistent account | Approve |
| C02 | Existing debt pushes FOIR above 50% | Reject |
| C03 | Reported net pay exceeds bank credits | Refer |
| C04 | Savings sweep repeats monthly alongside a real EMI | Approve if classified correctly |
| C05 | Zero interest and exactly 50% FOIR | Approve |
| C06 | Income below threshold | Reject |
| C07 | Two returned payments plus a one-time bonus | Reject |
| C08 | August statement absent | Refer |
| C09 | One printed balance is inflated by INR 500, unrelated shop refund | Refer |
| C10 | Pay immediately swept out after loan debit | Refer |
| C11 | Single returned payment, recurring subscription | Approve |
| C12 | September image-only payslip with Hindi financial labels | Refer until verified |

## Evaluation boundaries

The frozen reference file in `evaluation/truth.json` is written separately from document generation and runtime policy code. Each label follows the transaction order in the bank PDF. A return fee is evidence of one failed payment. Rent and grocery purchases are "other". Transfers between the applicant’s accounts are excluded from debt service. C09's average is the reconstruction from the signed amounts, with its integrity failure evaluated separately.

C01–C06 are development cases. C07–C12 are reserved for evaluation, with additional transaction descriptions and exception patterns. They share the two supported layouts with development. This measures generalization to new applicants and narrations within those layouts. It cannot measure accuracy on arbitrary bank templates. These small invented ledgers intentionally simplify real spending and repeat some descriptions.

The reference average is opening reserve plus the sum of each posting multiplied by its number of days outstanding until the sweep on day 22, divided by 92. In C01 the three months contribute 3 × (68000 × 20 − 8500 × 17 − 8000 × 15 − 2020 × 9) rupee-days. Dividing by 92 and adding 18000 gives 53130. Monthly grocery amounts vary around 2020. C10 has no overnight change. Missing evidence in C08 means the full-period bank aggregates are unknown.
