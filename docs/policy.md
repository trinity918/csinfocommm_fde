# CreditLens synthetic personal-loan policy

This invented exercise is for a credit officer reviewing synthetic documents.
Every recommendation is a draft. No funds are disbursed and no applicant is
contacted. Policy 1.0 is the reference case. Policy 2.0 lowers the FOIR ceiling
to 45% to illustrate how an officer can compare policy changes.

## How to read the result

| Rule | Required evidence or test | Failure |
|---|---|---|
| POL-001 | Median net pay from three monthly slips at least ₹25,000 | Reject |
| POL-002 | Existing monthly EMIs plus proposed EMI at most 50% of income under 1.0 | Reject |
| POL-003 | At most one payment return during the 90 days ending before the application date | Reject |
| POL-004 | Mean daily closing balance of at least ₹5,000 | Refer |
| POL-005 | Each salary credit differs from that month's slip by at most 5% of slip net | Refer |
| POL-006 | One complete statement and one slip for each of the three preceding calendar months | Refer |
| POL-007 | Exactly one positive salary credit in each month | Refer |
| POL-008 | Names agree, balances reconcile, and all classifications and document checks are resolved | Refer |
| POL-009 | Requested tenure from 6 through 60 months | Reject |

Unknown evidence or a failed referral rule takes precedence over a rejection.
With complete evidence, any failed rejection rule gives a draft Reject. Only a
full pass gives a draft Approve. A displayed value can be provisional when
another rule identifies inconsistent evidence. Check the findings before relying
on the figures. A corrected label triggers a fresh calculation on the same
source records. It cannot erase a balance discrepancy.

## Reproducible calculations

- All amounts are INR. The annual percentage rate divided by 1,200 gives
  monthly rate *r*. For *n* months, the annuity factor is
  `(1 − (1 + r)^(-n)) / r`, or *n* for zero interest. Divide principal by
  the factor and round half up to paise to obtain the proposed installment.
- Fixed obligations to income ratio (FOIR) is
  `100 × (existing EMIs + proposed EMI) / median net income`. Compare the
  unrounded ratio to the cap. Display rounding never changes a policy finding.
- Subtract existing EMIs from the permitted monthly obligation. Floor the
  nonnegative remainder to paise, multiply by the annuity factor and floor to
  paise again. This is a conservative principal ceiling based on FOIR alone.
  It does not imply approval.
- Reconstruct each day's final balance from the opening balance and signed
  movements in printed order. Include days without activity at the previous
  balance. Compare every printed running and closing balance, including the
  carry between statements.
- The synthetic statements represent an active EMI with one equal debit per
  month. Compare the multiset of EMI amounts across months. A changed series
  needs review. A return charge represents one return in this format.
  Production data would require lender identifiers, reversal pairing and
  separate events for charges and failed payments.
- The return window requires full statement coverage. For example, a
  mid-month application with statements only through the previous month
  cannot establish a zero count for the intervening days. Supply a supplemental
  statement from the first of the current month through the day before the
  application. When three months cover only 89 days, include the preceding
  month's statement or its final day. Supplemental statements are reconciled
  and checked for returns. They do not change the three-month average,
  recurring EMI pattern or salary history.
- Explicit loan, salary or return language that conflicts with a proposed
  label requires human review. Resolving that conflict through a documented
  correction does not bypass direction, balance or completeness checks.
  On scans, check every monetary field against the image. On payslips, gross
  earnings less deductions must equal net pay.

## Worked example

At ₹30,000 monthly net income, ₹5,000 existing EMIs, and a ₹240,000 request
over 24 months at zero interest, the installment is ₹10,000. FOIR equals
50%. Policy 1.0 passes POL-002 at equality. Policy 2.0 fails it and reduces
the principal ceiling from ₹240,000 to ₹204,000. If a statement is missing,
both policies instead require referral.
