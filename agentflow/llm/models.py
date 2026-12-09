"""The models this Groq account can actually reach, and the fallback chains.

Every id and limit here was read from `GET /openai/v1/models` on 2026-11-12,
not from documentation. Published guides still recommend
`llama-3.3-70b-versatile`; it does not exist for self-serve accounts and a
design naming it fails on first call.

A model appears in more than one chain — the 120b is the strong tier's first
choice and the fast tier's last resort — so chain membership is declared
separately from each spec's primary tier.
"""

from dataclasses import dataclass
from enum import Enum


class ModelTier(str, Enum):
    STRONG = "strong"   # arranging the itinerary's days
    FAST = "fast"       # reading the trip request (intake)
    GUARD = "guard"     # prompt-injection classification


@dataclass(frozen=True)
class ModelSpec:
    id: str
    tier: ModelTier
    context_window: int
    max_output: int


GPT_OSS_120B = ModelSpec("openai/gpt-oss-120b", ModelTier.STRONG, 131_072, 65_536)
GPT_OSS_20B = ModelSpec("openai/gpt-oss-20b", ModelTier.FAST, 131_072, 65_536)
QWEN_27B = ModelSpec("qwen/qwen3.8-27b", ModelTier.FAST, 131_072, 16_384)
GUARD_86M = ModelSpec("meta-llama/llama-prompt-guard-2-86m", ModelTier.GUARD, 512, 512)
GUARD_22M = ModelSpec("meta-llama/llama-prompt-guard-2-22m", ModelTier.GUARD, 512, 512)

MODELS: list[ModelSpec] = [
    GPT_OSS_120B,
    GPT_OSS_20B,
    QWEN_27B,
    GUARD_86M,
    GUARD_22M,
]

_BY_ID: dict[str, ModelSpec] = {m.id: m for m in MODELS}

# qwen is third in the strong chain rather than second because its max output
# is a quarter of the gpt-oss models'; it also supplies vendor diversity, so an
# OpenAI-side outage does not take the whole platform down.
_CHAINS: dict[ModelTier, list[ModelSpec]] = {
    ModelTier.STRONG: [GPT_OSS_120B, GPT_OSS_20B, QWEN_27B],
    ModelTier.FAST: [GPT_OSS_20B, QWEN_27B, GPT_OSS_120B],
    ModelTier.GUARD: [GUARD_86M, GUARD_22M],
}

def chain_for(tier: ModelTier) -> list[ModelSpec]:
    """Models to try, in order, for this tier."""
    return list(_CHAINS[tier])


def spec_for(model_id: str) -> ModelSpec:
    """Look up one model. Raises KeyError for an unknown id."""
    return _BY_ID[model_id]
