import pytest

from agentflow.llm.models import MODELS, ModelTier, chain_for, spec_for
from agentflow.llm.tokens import count_tokens


# --- model registry ----------------------------------------------------------

def test_strong_chain_order():
    assert [m.id for m in chain_for(ModelTier.STRONG)] == [
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
        "qwen/qwen3.8-27b",
    ]


def test_fast_chain_order_prefers_the_small_model():
    assert [m.id for m in chain_for(ModelTier.FAST)] == [
        "openai/gpt-oss-20b",
        "qwen/qwen3.8-27b",
        "openai/gpt-oss-120b",
    ]


def test_guard_chain_is_the_prompt_guard_classifiers():
    assert [m.id for m in chain_for(ModelTier.GUARD)] == [
        "meta-llama/llama-prompt-guard-2-86m",
        "meta-llama/llama-prompt-guard-2-22m",
    ]


def test_registry_carries_the_verified_context_windows():
    assert spec_for("openai/gpt-oss-120b").context_window == 131072
    assert spec_for("openai/gpt-oss-120b").max_output == 65536
    assert spec_for("qwen/qwen3.8-27b").max_output == 16384
    assert spec_for("meta-llama/llama-prompt-guard-2-86m").context_window == 512


def test_registry_contains_no_llama_chat_models():
    # Verified 2026-11-12: this account has no llama-3.x chat models.
    assert not any("llama-3" in m.id for m in MODELS)


def test_spec_for_unknown_model_raises():
    with pytest.raises(KeyError):
        spec_for("openai/does-not-exist")


# --- token counting ----------------------------------------------------------

def test_count_tokens_monotonic():
    assert count_tokens("a b c d e") > count_tokens("a b")


def test_count_tokens_of_empty_string_is_zero():
    assert count_tokens("") == 0


def test_count_tokens_falls_back_when_encoding_unavailable(monkeypatch):
    monkeypatch.setattr("agentflow.llm.tokens._get_encoding", lambda: None)
    assert count_tokens("a b c d e") > count_tokens("a b")
    assert count_tokens("hello world") > 0
