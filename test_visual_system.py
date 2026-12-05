"""Unit tests for Mustafa Enterprises Visual Intelligence & State Controller."""

import asyncio
import sys
sys.path.insert(0, "server")

from catalogue import catalogue, Product
from visual_controller import (
    VisualStateController,
    VisualProposal,
    VisualActionType,
    VisualMode,
    RequestStatus,
)


def test_catalogue():
    print("Testing Catalogue...")
    belts = catalogue.get_product("leather_belts")
    assert belts is not None
    assert belts.product_name == "Genuine Leather Belts"
    assert catalogue.validate_ids("leather_belts") is True
    assert catalogue.validate_ids("fake_product_id") is False
    assert catalogue.validate_ids("leather_belts", "leather_belt_classic") is True
    assert catalogue.validate_ids("leather_belts", "non_existent_image") is False

    # Check search/fuzzy
    match = catalogue.find_by_query("چمڑے کی بیلٹ")
    assert match is not None and match.product_id == "leather_belts"
    print("  ✓ Catalogue validation, category lookup, and query match passed.")


async def test_controller_state_transitions():
    print("Testing Visual State Controller Transitions & Monotonicity...")
    broadcasts = []
    ctrl = VisualStateController(broadcast_fn=lambda evt: broadcasts.append(evt))

    # 1. Initial State
    assert ctrl.state.mode == VisualMode.HIDDEN
    assert ctrl.state.state_version == 0

    # 2. Proposal to Show Product
    prop = VisualProposal(
        action=VisualActionType.SHOW_PRODUCT,
        product_id="leather_belts",
        confidence=0.95
    )
    res = ctrl.handle_proposal(prop)
    assert res is not None
    assert ctrl.state.mode == VisualMode.SHOWCASE_OPEN
    assert ctrl.state.state_version == 1
    req1 = ctrl.state.active_request_id
    assert ctrl.state.request_status == RequestStatus.PENDING
    assert ctrl.state.displayed_context is None
    print("  ✓ SHOW_PRODUCT proposal created state_version=1, status=PENDING, displayed_context is None.")

    # 3. Successful ACK
    ack_hook_called = False
    async def sample_hook(ctx):
        nonlocal ack_hook_called
        ack_hook_called = True
        assert ctx.product_id == "leather_belts"

    ctrl.set_display_confirmed_hook(sample_hook)
    ack_res = await ctrl.handle_ack({
        "request_id": req1,
        "state_version": 1,
        "session_id": ctrl.session_id,
        "status": "loaded"
    })
    assert ack_res is True
    assert ctrl.state.request_status == RequestStatus.CONFIRMED
    assert ctrl.state.displayed_context is not None
    assert ctrl.state.displayed_context.product_id == "leather_belts"
    assert ack_hook_called is True
    print("  ✓ Valid ACK updated displayed_context and triggered explanation hook.")

    # 4. Duplicate ACK Rejection
    dup_ack = await ctrl.handle_ack({
        "request_id": req1,
        "state_version": 1,
        "session_id": ctrl.session_id,
        "status": "loaded"
    })
    assert dup_ack is False
    print("  ✓ Duplicate ACK successfully rejected.")

    # 5. Stale ACK Rejection
    # Generate new proposal -> version 2
    ctrl.handle_proposal(VisualProposal(
        action=VisualActionType.SHOW_PRODUCT,
        product_id="fashion_pu_belts",
        confidence=0.9
    ))
    assert ctrl.state.state_version == 2
    req2 = ctrl.state.active_request_id

    # Late arriving ACK for version 1
    stale_ack = await ctrl.handle_ack({
        "request_id": req1,
        "state_version": 1,
        "session_id": ctrl.session_id,
        "status": "loaded"
    })
    assert stale_ack is False
    assert ctrl.state.displayed_context.product_id == "leather_belts"  # Previous preserved!
    print("  ✓ Stale ACK rejected; displayed_context preserved.")

    # 6. Failed ACK (NACK)
    nack_res = ctrl.handle_nack({
        "request_id": req2,
        "state_version": 2,
        "session_id": ctrl.session_id,
        "error": "404 Not Found"
    })
    assert nack_res is True
    assert ctrl.state.request_status == RequestStatus.FAILED
    assert ctrl.state.displayed_context.product_id == "leather_belts"  # Still preserved!
    print("  ✓ NACK marks request FAILED without corrupting active displayed_context.")

    # 7. Expand & Back
    ctrl.handle_proposal(VisualProposal(action=VisualActionType.EXPAND_IMAGE, confidence=0.9))
    assert ctrl.state.mode == VisualMode.IMAGE_EXPANDED
    ctrl.handle_proposal(VisualProposal(action=VisualActionType.BACK_TO_SHOWCASE, confidence=0.9))
    assert ctrl.state.mode == VisualMode.SHOWCASE_OPEN
    print("  ✓ EXPAND_IMAGE and BACK_TO_SHOWCASE navigation verified.")

    # 8. Reset on New Visitor
    old_session = ctrl.session_id
    ctrl.reset_session()
    assert ctrl.state.mode == VisualMode.HIDDEN
    assert ctrl.session_id != old_session
    assert ctrl.state.displayed_context is None
    # Previous session ACK rejected
    res_after_reset = await ctrl.handle_ack({
        "request_id": req2,
        "state_version": 2,
        "session_id": old_session,
        "status": "loaded"
    })
    assert res_after_reset is False
    print("  ✓ New visitor session reset cleared visual state and rejected late ACKs from old visitor.")


async def main():
    test_catalogue()
    await test_controller_state_transitions()
    print("\nALL SYSTEM TESTS PASSED SUCCESSFULLY!")

if __name__ == "__main__":
    asyncio.run(main())
