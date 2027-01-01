"""Deterministic underwriting for the synthetic CreditLens policies."""

from decimal import Decimal, InvalidOperation, ROUND_DOWN, ROUND_HALF_UP, localcontext
from pathlib import Path

import yaml

PAISE = Decimal("0.01")
ZERO = Decimal(0)
POLICIES = Path(__file__).resolve().parents[1] / "policies"


def load_policy(version: str) -> dict:
    if version not in ("1.0", "2.0"):
        raise ValueError("Unsupported policy version")
    policy = yaml.safe_load((POLICIES / f"{version}.yaml").read_text(encoding="utf-8"))
    if policy["version"] != version or set(policy["rules"]) != {f"POL-{n:03}" for n in range(1, 10)}:
        raise ValueError("Policy version or rule set does not match")
    return policy["rules"]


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


def affordability(income, existing_emi, proposed_emi, annual_rate, months, cap_pct) -> tuple:
    """Return the unrounded FOIR percentage and conservative principal ceiling."""
    income, existing, proposed = map(_money, (income, existing_emi, proposed_emi))
    cap = _number(cap_pct)
    if income <= 0 or min(existing, proposed) < 0 or not 0 < cap <= 100:
        raise ValueError("Invalid affordability inputs")
    foir = (existing + proposed) * 100 / income
    budget = max(ZERO, income * cap / 100 - existing).quantize(PAISE, rounding=ROUND_DOWN)
    ceiling = (budget * _factor(annual_rate, months)).quantize(PAISE, rounding=ROUND_DOWN)
    return foir, ceiling
