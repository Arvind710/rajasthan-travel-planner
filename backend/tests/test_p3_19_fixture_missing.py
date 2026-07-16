"""EV-P3-07 / EC-F-05: LLM_MODE=replay with no recorded fixture for the exact
(prompt_id, version, payload, tier) key must raise FixtureMissing loudly --
never a silent fallthrough to a live call. (The zero-network half of this eval
-- a socket-blocking guard around a real replay run -- lives in
test_p3_01_replay_zero_network.py.)
"""

import pytest

from app.llm.client import LLMGateway
from app.llm.fixtures import FixtureStore
from app.llm.stub_schemas import StubEchoResult
from app.llm.types import FixtureMissing, ModelTier


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-05")
async def test_p3_19_replay_with_no_recorded_fixture_raises_fixture_missing(tmp_path):
    gw = LLMGateway(
        mode="replay",
        adapter_factories={},  # replay must never construct a real adapter
        budgeters={},
        fixture_store=FixtureStore(tmp_path),  # empty -- nothing recorded here
        log_call=None,
    )

    with pytest.raises(FixtureMissing) as exc_info:
        await gw.call(
            agent="intake",
            prompt_id="stub",
            payload={"state": "INTAKE", "message": "a payload never recorded"},
            output_schema=StubEchoResult,
            tier=ModelTier.GROQ_70B,
            max_output_tokens=100,
        )

    assert "no fixture for" in str(exc_info.value)
    assert "intake" in str(exc_info.value)


@pytest.mark.phase3
@pytest.mark.ec("EC-F-05")
def test_p3_19_fixture_store_load_returns_none_not_an_exception_on_miss(tmp_path):
    store = FixtureStore(tmp_path)
    assert store.load("intake", "nonexistent-key") is None
