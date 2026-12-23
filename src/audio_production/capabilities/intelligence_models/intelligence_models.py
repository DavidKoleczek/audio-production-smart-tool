from audio_production.intelligence.interface import installed
from audio_production.schemas import (
    AGENT_PROVIDERS,
    DEFAULT_INTELLIGENCE_MODELS,
    DEFAULT_REASONING_EFFORTS,
    INTELLIGENCE_MODELS,
    IntelligenceChoice,
    IntelligenceModels,
)


def list_intelligence_models() -> IntelligenceModels:
    """The models of the installed agent providers, and the default."""
    # The one `resolve_agent_provider` picks when given none, or the first in order when none is installed.
    provider = next((candidate for candidate in AGENT_PROVIDERS if installed(candidate)), AGENT_PROVIDERS[0])
    return IntelligenceModels(
        models=[model for model in INTELLIGENCE_MODELS if installed(model.agent_provider)],
        default=IntelligenceChoice(
            agent_provider=provider,
            model=DEFAULT_INTELLIGENCE_MODELS[provider],
            reasoning_effort=DEFAULT_REASONING_EFFORTS[provider],
        ),
        default_reasoning_efforts=DEFAULT_REASONING_EFFORTS,
    )
