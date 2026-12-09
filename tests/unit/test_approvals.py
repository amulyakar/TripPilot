import asyncio

from agentflow.orchestrator.approvals import ApprovalRegistry


async def test_approve_resolves_true():
    registry = ApprovalRegistry(timeout_seconds=5)
    task = asyncio.create_task(
        registry.request("w1", "http_get", {"url": "https://example.test/x"})
    )
    await asyncio.sleep(0)
    pending = registry.pending("w1")
    assert len(pending) == 1
    registry.decide(pending[0].request_id, True)
    assert await task is True


async def test_deny_resolves_false():
    registry = ApprovalRegistry(timeout_seconds=5)
    task = asyncio.create_task(registry.request("w1", "http_get", {}))
    await asyncio.sleep(0)
    registry.decide(registry.pending("w1")[0].request_id, False)
    assert await task is False


async def test_timeout_defaults_to_deny():
    # Global constraint: approval times out after 5 minutes and denies. A
    # forgotten prompt must not park a workflow forever.
    registry = ApprovalRegistry(timeout_seconds=0.05)
    assert await registry.request("w1", "http_get", {}) is False


async def test_pending_is_cleared_after_a_decision():
    registry = ApprovalRegistry(timeout_seconds=5)
    task = asyncio.create_task(registry.request("w1", "http_get", {}))
    await asyncio.sleep(0)
    registry.decide(registry.pending("w1")[0].request_id, True)
    await task
    assert registry.pending("w1") == []


async def test_pending_is_cleared_after_a_timeout():
    registry = ApprovalRegistry(timeout_seconds=0.05)
    await registry.request("w1", "http_get", {})
    assert registry.pending("w1") == []


async def test_unknown_request_id_reports_that_it_did_nothing():
    # The return value is load-bearing: the route turns False into a 404.
    assert ApprovalRegistry().decide("does-not-exist", True) is False


async def test_a_decision_scoped_to_the_wrong_workflow_is_refused():
    # The security hole: a request id is handed out by the approvals endpoint
    # and appears in events, so it is not a secret. Without this check another
    # user could approve a stranger's outbound call by posting it under a
    # workflow of their own.
    registry = ApprovalRegistry(timeout_seconds=5)
    task = asyncio.create_task(
        registry.request("alice-workflow", "http_get", {"url": "https://x.test"})
    )
    await asyncio.sleep(0)
    request_id = registry.pending("alice-workflow")[0].request_id

    assert registry.decide(request_id, True, workflow_id="bob-workflow") is False
    assert registry.pending("alice-workflow")  # still waiting

    assert registry.decide(request_id, False, workflow_id="alice-workflow") is True
    assert await task is False


async def test_an_unscoped_decision_still_works_for_internal_callers():
    registry = ApprovalRegistry(timeout_seconds=5)
    task = asyncio.create_task(registry.request("w1", "http_get", {}))
    await asyncio.sleep(0)
    assert registry.decide(registry.pending("w1")[0].request_id, True) is True
    assert await task is True


async def test_pending_is_scoped_per_workflow():
    registry = ApprovalRegistry(timeout_seconds=5)
    first = asyncio.create_task(registry.request("w1", "http_get", {}))
    second = asyncio.create_task(registry.request("w2", "http_get", {}))
    await asyncio.sleep(0)
    assert len(registry.pending("w1")) == 1
    assert len(registry.pending("w2")) == 1
    registry.decide(registry.pending("w1")[0].request_id, True)
    registry.decide(registry.pending("w2")[0].request_id, False)
    assert await first is True
    assert await second is False


async def test_request_carries_the_tool_and_arguments():
    registry = ApprovalRegistry(timeout_seconds=5)
    task = asyncio.create_task(
        registry.request("w1", "http_get", {"url": "https://example.test/x"})
    )
    await asyncio.sleep(0)
    request = registry.pending("w1")[0]
    assert request.tool == "http_get"
    assert request.args["url"] == "https://example.test/x"
    registry.decide(request.request_id, False)
    await task


async def test_cancel_all_denies_everything_pending():
    registry = ApprovalRegistry(timeout_seconds=5)
    task = asyncio.create_task(registry.request("w1", "http_get", {}))
    await asyncio.sleep(0)
    registry.cancel_all("w1")
    assert await task is False
