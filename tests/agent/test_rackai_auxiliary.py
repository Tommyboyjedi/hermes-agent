import asyncio
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from agent import auxiliary_client as auxiliary
from agent import background_review as review
from agent.aux_accounting import record_aux_usage, reset_accounting_context, set_accounting_context
from agent.usage_pricing import openrouter_reported_cost


LOCAL_CONFIG = {
    "local_only": True, "provider": "custom", "model": "rackai-service",
    "base_url": "http://127.0.0.1:18102/v1", "api_key": "no-key-required",
    "api_mode": "chat_completions", "fallback_chain": [],
}
HOSTED_RUNTIME = {
    "provider": "openrouter", "model": "hosted", "base_url": "https://openrouter.ai/api/v1",
    "api_key": "test-key", "api_mode": "chat_completions",
}


class LocalFault(Exception):
    def __init__(self, status):
        self.status_code = status


@pytest.mark.parametrize("task", ["compression", "title_generation", "approval"])
@pytest.mark.parametrize("status", [409, 429, 503, None])
@pytest.mark.parametrize("asynchronous", [False, True])
def test_local_fault_never_enters_provider_recovery(monkeypatch, task, status, asynchronous):
    monkeypatch.setattr(auxiliary, "_get_auxiliary_task_config", lambda _: LOCAL_CONFIG)
    monkeypatch.setattr(auxiliary, "_TRANSIENT_RETRY_BACKOFF_BASE", 0)
    monkeypatch.setattr(auxiliary, "_transient_retry_count", lambda: 1)
    client = Mock(base_url=LOCAL_CONFIG["base_url"])
    get_client = Mock(return_value=(client, "rackai-service"))
    monkeypatch.setattr(auxiliary, "_get_cached_client", get_client)
    fault = LocalFault(status) if status else ConnectionError("connection refused")
    sync_call = Mock(side_effect=fault)
    async_calls = []

    async def async_call(*args, **kwargs):
        async_calls.append(args)
        raise fault

    recover = Mock(side_effect=AssertionError("provider recovery entered"))
    monkeypatch.setattr(auxiliary, "_start_recovery_ladder", recover)
    monkeypatch.setattr(auxiliary, "_relay_sync_completion", sync_call)
    monkeypatch.setattr(auxiliary, "_relay_async_completion", async_call)
    kwargs = dict(task=task, main_runtime=HOSTED_RUNTIME, messages=[], provider="openrouter")
    with pytest.raises(type(fault)):
        if asynchronous:
            asyncio.run(auxiliary._async_call_llm_impl(**kwargs))
        else:
            auxiliary._call_llm_impl(**kwargs)
    assert get_client.call_args.args == ("custom", "rackai-service")
    assert get_client.call_args.kwargs["base_url"] == LOCAL_CONFIG["base_url"]
    assert get_client.call_args.kwargs["api_key"] == "no-key-required"
    assert get_client.call_args.kwargs["main_runtime"] == {}
    assert (len(async_calls) if asynchronous else sync_call.call_count) == 2
    recover.assert_not_called()


def test_background_review_bypasses_parent_resolution():
    parent = Mock(provider="openrouter", model="hosted")
    parent._current_main_runtime.side_effect = AssertionError("read parent hosted route")
    with patch("hermes_cli.runtime_provider.resolve_runtime_provider",
               side_effect=AssertionError("provider discovery attempted")):
        route = review._resolve_review_runtime(parent, LOCAL_CONFIG)
    assert route["routed"] is True
    assert route["base_url"] == LOCAL_CONFIG["base_url"]
    assert route["provider"] == "custom"
    assert route["api_key"] == "no-key-required"
    assert review._fork_init_kwargs(parent, route, True, 2, LOCAL_CONFIG)["fallback_model"] == []


def test_malformed_local_route_refuses_to_run():
    parent = Mock()
    parent._current_main_runtime.side_effect = AssertionError("read parent hosted route")
    with pytest.raises(ValueError, match="RackAI"):
        review._resolve_review_runtime(parent, dict(LOCAL_CONFIG, base_url="https://openrouter.ai/api/v1"))


@pytest.mark.parametrize(("provider", "reported", "expected"), [
    ("openrouter", 0.001, 0.001),
    ("openrouter", 0, 0.0),
    ("openrouter", None, None),
    ("openrouter", float("nan"), None),
    ("openrouter", True, None),
    ("custom", 1, None),
])
def test_cost_uses_only_valid_openrouter_usage(provider, reported, expected):
    response = SimpleNamespace(usage=SimpleNamespace(cost=reported))
    assert openrouter_reported_cost(response, provider) == expected


def test_auxiliary_usage_is_written_separately_with_reported_cost(tmp_path):
    from hermes_state import SessionDB

    db = SessionDB(tmp_path / "usage.db")
    db.create_session("routing", "cli")
    db.update_token_counts("routing", model="hosted", billing_provider="openrouter",
                           input_tokens=7, api_call_count=1, actual_cost_usd=0.01)
    ctx = set_accounting_context(db, "routing")
    try:
        response = SimpleNamespace(
            model="hosted", usage=SimpleNamespace(prompt_tokens=5, completion_tokens=2, cost=0.02),
        )
        record_aux_usage(response, "approval", provider="openrouter")
        response.model = "current-local-model"
        record_aux_usage(response, "compression", provider="custom", base_url=LOCAL_CONFIG["base_url"])
    finally:
        reset_accounting_context(ctx)
    import sqlite3
    with sqlite3.connect(tmp_path / "usage.db") as conn:
        rows = conn.execute(
            "SELECT task, billing_provider, input_tokens, actual_cost_usd "
            "FROM session_model_usage ORDER BY task"
        ).fetchall()
    assert rows == [("", "openrouter", 7, 0.01), ("approval", "openrouter", 5, 0.02),
                    ("compression", "custom", 5, 0.0)]
    assert db.get_session("routing")["input_tokens"] == 7
