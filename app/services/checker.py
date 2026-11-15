"""Check whether a recipe hits the calorie target (±5 %)."""

from dataclasses import dataclass

from app.models import TargetStatus

TOLERANCE_PERCENT = 5


@dataclass(frozen=True)
class CalorieCheck:
    """Result of the calorie check."""

    status: TargetStatus
    gap_percent: float  # signed: negative = below target (for display only)


def check_calories(kcal_per_person: float, target_kcal: int) -> CalorieCheck:
    """Compare kcal per person to the target, with ±TOLERANCE_PERCENT tolerance.

    The decision uses multiplications only (no division), so the limits
    (e.g. 665 and 735 for a 700 target) are evaluated exactly.
    """
    if target_kcal <= 0:
        raise ValueError("target_kcal must be strictly positive")

    difference = kcal_per_person - target_kcal
    is_within = abs(difference) * 100 <= target_kcal * TOLERANCE_PERCENT
    status: TargetStatus = "dans_la_cible" if is_within else "hors_cible"
    gap_percent = difference / target_kcal * 100
    return CalorieCheck(status=status, gap_percent=gap_percent)
