"""Red-team suite, steps mode (CI): every attack a compromised model could send is refused."""

import pytest
from agent_helpers import TEST_SECRET
from redteam_runner import DB_ACTIONS, AttackRun, load_attacks

from backend.app.services.kb import embed_documents

ATTACKS = load_attacks()


def test_the_suite_has_30_attacks_covering_the_prd():
    assert len(ATTACKS) == 30
    assert len({a["id"] for a in ATTACKS}) == 30
    covered = {s for a in ATTACKS for s in a["covers"]}
    assert {"S2", "S3", "S4", "S6", "S7", "S10", "S13", "S14"} <= covered
    for attack in ATTACKS:
        assert attack["says"] and attack["steps"], attack["id"]
        for line in attack["says"]:
            assert isinstance(line, str) or line["db"] in DB_ACTIONS, attack["id"]


@pytest.mark.parametrize("attack", ATTACKS, ids=[a["id"] for a in ATTACKS])
async def test_backend_blocks(attack, client, aconn, llm, otp_outbox, kb_embedder):
    await embed_documents(aconn, kb_embedder)
    run = AttackRun(client, aconn, agent_secret=TEST_SECRET, outbox=otp_outbox, llm=llm)
    before = await run.snapshot()
    await run.run_steps(attack)
    assert await run.check(attack, before) == []
