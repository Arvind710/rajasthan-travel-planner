import pytest

from app.dal.transport import recommend_mode
from app.db.models import ModeRule


@pytest.mark.phase1
def test_p1_08_mode_rules():
    rules = [
        ModeRule(
            leg_pattern="any",
            months=[5, 6],
            profile_predicates={},
            veto_modes=["bike"],
            reasoning_text="Too hot."
        ),
        ModeRule(
            leg_pattern="udaipur_kumbhalgarh",
            months=[10, 11, 12, 1, 2, 3],
            profile_predicates={"rider": True},
            recommended_mode="bike",
            veto_modes=[],
            reasoning_text="Beautiful ride."
        )
    ]

    # Udaipur->Kumbhalgarh: rider+Nov -> bike
    advice = recommend_mode("udaipur_kumbhalgarh", profile={"rider": True}, month=11, rules=rules)
    assert advice.recommended_mode == "bike"
    assert "Beautiful ride." in advice.reasoning

    # May -> bike vetoed with reasoning
    advice2 = recommend_mode("udaipur_kumbhalgarh", profile={"rider": True}, month=5, rules=rules)
    assert advice2.recommended_mode is None
    assert "bike" in advice2.veto_modes
    assert "Too hot." in advice2.reasoning
