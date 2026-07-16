from pydantic import BaseModel


class ModeAdvice(BaseModel):
    recommended_mode: str | None
    veto_modes: list[str]
    reasoning: str

def recommend_mode(leg: str, profile: dict, month: int, rules: list) -> ModeAdvice:
    """
    Evaluates transport mode rules.
    `rules` is a list of ModeRule objects from the database.
    """
    recommended = None
    vetoes = set()
    reasoning_parts = []

    # Sort rules: specific over general.
    # Heuristic: 'any' is least specific, then rank by number of predicates.
    sorted_rules = sorted(
        rules,
        key=lambda r: (r.leg_pattern != 'any', len(r.profile_predicates)),
        reverse=True
    )

    for rule in sorted_rules:
        # Match leg
        if rule.leg_pattern != 'any' and rule.leg_pattern != leg:
            continue

        # Match month
        if rule.months and month not in rule.months:
            continue

        # Match profile predicates
        match_profile = True
        for k, v in rule.profile_predicates.items():
            if profile.get(k) != v:
                match_profile = False
                break

        if not match_profile:
            continue

        # Rule matches! Apply it
        if rule.recommended_mode and not recommended:
            recommended = rule.recommended_mode

        if rule.veto_modes:
            vetoes.update(rule.veto_modes)

        if rule.reasoning_text:
            reasoning_parts.append(rule.reasoning_text)

    # Check if recommended is in vetoes
    if recommended in vetoes:
        recommended = None

    reasoning = " ".join(reasoning_parts)
    return ModeAdvice(recommended_mode=recommended, veto_modes=list(vetoes), reasoning=reasoning)
