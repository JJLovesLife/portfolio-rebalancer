"""Allocation drift for the invested (non-cash) part of a portfolio.

Inputs are asset-class allocations, already merged using the portfolio's rules.
This is a monitoring calculation, not a filter on the calculator's trade plan.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Mapping


ABSOLUTE_THRESHOLD_PP = Decimal("5")
RELATIVE_THRESHOLD_PCT = Decimal("25")
# bank is an account-transfer instruction, not an additional asset allocation.
NON_INVESTMENT_ASSETS = frozenset({"cash", "cashPos", "bank"})


@dataclass(frozen=True)
class AllocationDrift:
    asset: str
    current_value: Decimal
    current_pct: Decimal | None
    target_pct: Decimal
    drift_pp: Decimal | None
    relative_drift_pct: Decimal | None
    status: str


def calculate_allocation_drift(
    current_allocation: Mapping[str, Decimal | int],
    target_percentages: Mapping[str, Decimal | int],
) -> tuple[Decimal, list[AllocationDrift]]:
    """Return the non-cash denominator and signed current-vs-target drifts.

    Targets use the existing configuration's non-cash, 100% allocation basis.
    Thresholds are inclusive and combined with OR, using unrounded values.
    A held asset with no target is flagged for review; its relative drift is
    undefined. With no positive invested total, all drift metrics are undefined.
    """
    invested_value = sum(
        (Decimal(value) for asset, value in current_allocation.items()
         if asset not in NON_INVESTMENT_ASSETS),
        Decimal(0),
    )
    assets = sorted(
        (set(current_allocation) | set(target_percentages)) - NON_INVESTMENT_ASSETS
    )
    rows = []
    for asset in assets:
        current_value = Decimal(current_allocation.get(asset, 0))
        target_pct = Decimal(target_percentages.get(asset, 0))
        current_pct = drift_pp = relative_drift_pct = None
        status = "N/A"
        if invested_value > 0:
            current_pct = current_value / invested_value * 100
            drift_pp = current_pct - target_pct
            if target_pct > 0:
                relative_drift_pct = drift_pp / target_pct * 100

            if target_pct == 0 and current_value != 0:
                status = "Review: no target"
            elif abs(drift_pp) >= ABSOLUTE_THRESHOLD_PP or (
                relative_drift_pct is not None
                and abs(relative_drift_pct) >= RELATIVE_THRESHOLD_PCT
            ):
                status = "Review"
            else:
                status = "Within band"

        rows.append(AllocationDrift(
            asset=asset,
            current_value=current_value,
            current_pct=current_pct,
            target_pct=target_pct,
            drift_pp=drift_pp,
            relative_drift_pct=relative_drift_pct,
            status=status,
        ))
    return invested_value, rows
