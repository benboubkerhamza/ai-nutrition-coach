"""Nutritional objective (V2.1): prompt hint for the LLM + deterministic Python check.

A share is the part of the dish's energy brought by one macronutrient,
computed with the usual factors: 4 kcal/g protein, 4 kcal/g carbs, 9 kcal/g fat.

Thresholds (see SPEC_V2.md):
- "equilibre": ANSES 2016 adult references (protein 10-20 % checked on anses.fr;
  carbs 40-55 % and fat 35-40 % from a secondary source, TO CONFIRM). They are daily
  references applied to one meal. The fat minimum is not enforced (no "add oil" push).
- "proteine": 25 % minimum is a project choice, above the 20 % reference.
"""

from dataclasses import dataclass

from app.models import Macros, Objective

KCAL_PER_GRAM = {"proteines": 4, "glucides": 4, "lipides": 9}
# Shares are compared AND displayed rounded to the whole percent, so the check always
# matches the message (never "20 %, vise au plus 20 %"). It also absorbs float noise
# (55.00000000000001 for an exact 55 %). Thresholds are approximate anyway.
SHARE_DECIMALS = 0
NUTRIENT_LABELS = {"proteines": "Protéines", "glucides": "Glucides", "lipides": "Lipides"}


@dataclass(frozen=True)
class ShareRange:
    """Allowed share of energy, in %. None = no limit on that side."""

    low: float | None = None
    high: float | None = None


@dataclass(frozen=True)
class ObjectiveRule:
    label: str  # French, shown to the user
    prompt_hint: str  # French, sent to the LLM
    ranges: dict[str, ShareRange]  # nutrient -> allowed share; empty = no criterion


RULES: dict[Objective, ObjectiveRule] = {
    "equilibre": ObjectiveRule(
        label="Équilibré",
        prompt_hint="assiette équilibrée : une source de protéines, des légumes, "
                    "des féculents en quantité modérée",
        ranges={"proteines": ShareRange(10, 20), "glucides": ShareRange(40, 55),
                "lipides": ShareRange(high=40)},
    ),
    "proteine": ObjectiveRule(
        label="Riche en protéines",
        prompt_hint="riche en protéines : privilégie les sources de protéines, "
                    "limite les féculents",
        ranges={"proteines": ShareRange(low=25), "lipides": ShareRange(high=40)},
    ),
    "gourmand": ObjectiveRule(
        label="Gourmand",
        prompt_hint="gourmand : plat généreux et réconfortant",
        ranges={},
    ),
}


@dataclass(frozen=True)
class ObjectiveCheck:
    met: bool
    problems: list[str]  # French, e.g. "Protéines : 17 % des calories, vise au moins 25 %."


def energy_shares(macros: Macros) -> dict[str, float]:
    """Share of energy (%) of each macronutrient. All zeros if the dish has no energy."""
    energy = {name: getattr(macros, name) * factor for name, factor in KCAL_PER_GRAM.items()}
    total = sum(energy.values())
    if total == 0:
        return {name: 0.0 for name in energy}
    return {name: value / total * 100 for name, value in energy.items()}


def check_objective(macros: Macros, objective: Objective) -> ObjectiveCheck:
    """Compare the dish's energy shares to the objective's ranges."""
    shares = energy_shares(macros)
    problems = [
        message
        for name, allowed in RULES[objective].ranges.items()
        if (message := _range_problem(name, shares[name], allowed)) is not None
    ]
    return ObjectiveCheck(met=not problems, problems=problems)


def _range_problem(name: str, share: float, allowed: ShareRange) -> str | None:
    label = NUTRIENT_LABELS[name]
    share = round(share, SHARE_DECIMALS)  # the SAME value is compared and displayed
    shown = f"{share:.{SHARE_DECIMALS}f}"
    if allowed.low is not None and share < allowed.low:
        return f"{label} : {shown} % des calories, vise au moins {allowed.low:g} %."
    if allowed.high is not None and share > allowed.high:
        return f"{label} : {shown} % des calories, vise au plus {allowed.high:g} %."
    return None


def objective_feedback(check: ObjectiveCheck, objective: Objective) -> str:
    """Correction message for the LLM (empty if the objective is met)."""
    if check.met:
        return ""
    return (f"Objectif « {RULES[objective].label} » non atteint : " + " ".join(check.problems)
            + " Ajuste les quantités en gardant les mêmes calories totales.")
