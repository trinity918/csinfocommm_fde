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
| POL-003 | Returned payments on at most one distinct day in the 90 calendar days ending on, and including, the application date | Reject |
| POL-004 | Mean daily closing balance of at least ₹5,000 | Refer |
| POL-005 | Each salary credit differs from that month's slip by at most 5% of slip net | Refer |
| POL-006 | One complete statement and one slip for each of the three preceding calendar months | Refer |
| POL-007 | Exactly one positive salary credit in each month | Refer |
| POL-008 | Names agree, balances reconcile, and all classifications and document checks are resolved | Refer |
| POL-009 | Requested tenure from 6 through 60 months | Reject |

### How the draft decision is reached

1. A Reject-effect rule (POL-001, POL-002, POL-003, POL-009) that **fails on
   verified, undisputed inputs** gives a draft **Reject**, even when other rules
   are unknown or have failed with a Refer effect. The note lists the failed
   rules first, then every unknown rule, so the officer sees what is still open.
2. A failing rule's inputs are **disputed** when an open issue touches them:
   an unconfirmed scanned amount, an unresolved or contradicted transaction
   classification, a gross-less-deductions mismatch, or a balance that does
   not reconcile. Every EMI, salary credit and return taken from a statement
   month with a printed-balance mismatch is disputed. Warnings that cannot be
   tied to a source (a page that could not be read, instruction-like text, a
   model and parser disagreement, duplicate identifiers) dispute every
   document-derived input. A disputed failing rule is reported as **unknown**
   and the draft becomes **Refer**. Tenure (POL-009) comes from the
   application and is never disputed.
3. Otherwise, any unknown rule or failed Refer-effect rule gives a draft
   **Refer**.
4. Only a full pass gives a draft **Approve**.

A displayed value can be provisional when another rule identifies
inconsistent evidence. A corrected label triggers a fresh calculation on the
same source records. It cannot erase a balance discrepancy. The credit officer
records the final decision.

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
  needs review. Returns are counted by **distinct day**: a failed payment and
  its return charge on the same date count as one return. Production data
  would require lender identifiers and reversal pairing.
- The return window (POL-003) is the 90 calendar days **[D − 89, D]**, where
  D is the application date. Coverage is complete when the supplied statements
  cover every day from D − 89 through D − 1. Day D counts when a supplied
  statement covers it. With less coverage the return count is unknown, so
  POL-003 is unknown and the draft is Refer. Examples:
  - Application on 2026-10-01: the window is 2026-07-04 to 2026-10-01. The
    July–September statements cover it.
  - Application on 2026-05-01: the window is 2026-02-01 to 2026-05-01. The
    February–April statements cover it without an earlier month.
  - Application on 2026-10-15: the window is 2026-07-18 to 2026-10-15. Supply
    a statement from 2026-10-01 through 2026-10-14 (or 2026-10-15).
  Supplemental current-month statements are reconciled and checked for
  returns. They do not change the three-month average, recurring EMI pattern
  or salary history.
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

### Counter-offer

Each assessment also carries a FOIR-only counter-offer. It never changes the
draft decision or any rule, and the officer decides whether to offer it.

- **Largest principal at the requested tenure**: the principal ceiling above
  (cap × income − existing EMIs, floored, × annuity factor, floored).
- **Shortest tenure for the requested principal**: the first whole month in
  the POL-009 range (6–60) whose unrounded FOIR is within the cap.
- Rules that a restructure cannot fix (for example income, returns or open
  issues) are listed as other blockers. With unknown income or existing EMIs
  there is no counter-offer.

In the worked example under policy 2.0 (45% cap), the largest principal at
24 months is ₹204,000 (EMI ₹8,500, FOIR 45.00%). The shortest tenure for the
₹240,000 request is 29 months (EMI ₹8,275.86, FOIR 44.25%). At 28 months the
EMI of ₹8,571.43 would give 45.24%. Under policy 1.0 no counter-offer is
needed.

## Officer decisions, approved terms and deviations

The draft is a recommendation. A credit officer records the final decision,
which is immutable for that assessment version.

- **Approved terms.** An approval records the sanctioned principal, rate and
  tenure: the requested terms, a counter-offer option or terms the officer
  enters. The server re-assesses the case at those terms with the same engine
  call as Simulate, under the case's policy version, and stores the EMI, the
  FOIR and the policy draft at those terms.
- **Override.** The final decision differs from the policy draft *at the
  decided terms*: the approved terms for an approval, the requested terms for
  Refer or Reject. An override needs a rationale of at least 20 characters
  and three different words. Approving at compliant counter-offer or revised
  terms, where the draft at those terms is Approve, is not an override. It
  needs only the normal rationale, and the record says "Approved at revised
  terms" with the requested-terms draft.
- **Policy deviation.** An approval where any Reject-effect rule (POL-001,
  POL-002, POL-003, POL-009) still fails at the approved terms. The officer
  must tick an explicit acknowledgement. The record, the queue and the
  printed note flag it. Deviations are recorded, not independently approved:
  this version has no second approver.
- **Open items.** Approving while unresolved issues, unconfirmed scans or
  missing documents remain also needs a separate reason.
