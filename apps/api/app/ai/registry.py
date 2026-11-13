"""Provider registry — the table ``AI_PROVIDER`` selects from (ADR-005).

This is the only module that names a provider package. Everything outside
``app.ai`` asks for an ``AnalysisPipeline`` and receives whichever one the
environment selects; nothing upstream can tell, or needs to know, which it got.

**The Semester-2 swap** is one entry in ``BUILTIN_PROVIDERS``::

    BUILTIN_PROVIDERS = {
        "mock": create_mock_providers,
        "mentalbert": create_mentalbert_providers,
    }

then ``AI_PROVIDER=mentalbert``. No router, service, repository, schema or
migration changes. The new components register their own ``model_versions``
rows the first time they analyse anything, because a prediction is bound to the
name and version a component declares — not to anything configured by hand.

**The set is open.** ``AI_PROVIDER`` is validated against this registry, not
against a list in ``core/config.py``, so a provider added here — or registered at
runtime with ``register`` — needs no change anywhere else.
``tests/integration/test_ai_swap_seam.py`` proves it with a provider that exists
only inside the test.

A provider that needs its own configuration (a model directory, a device) reads
it in its factory, from its own settings class inside its own package. That
keeps the swap inside ``app/ai/`` even when the new provider has knobs the mock
never had.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Final

from app.ai.bert.provider import create_bert_providers
from app.ai.mock.provider import create_mock_providers
from app.ai.pipeline import AnalysisPipeline, ProviderBundle
from app.core.config import AI_PROVIDER_PATTERN, Settings

#: Builds one provider's three components from the application settings.
ProviderFactory = Callable[[Settings], ProviderBundle]

#: The shape of a provider name — the same rule ``AI_PROVIDER`` is validated by.
_PROVIDER_NAME = re.compile(AI_PROVIDER_PATTERN)

#: The providers this build ships with. One entry per provider.
BUILTIN_PROVIDERS: Final[Mapping[str, ProviderFactory]] = {
    "mock": create_mock_providers,
    # Raman's fine-tuned risk v3 and emotion v5 (ADR-078). Importing the factory
    # is cheap: PyTorch loads only when this entry is selected.
    "bert": create_bert_providers,
}


class UnknownProviderError(LookupError):
    """``AI_PROVIDER`` names a provider nobody registered."""

    def __init__(self, name: str, available: tuple[str, ...]) -> None:
        self.name = name
        self.available = available
        super().__init__(
            f"AI_PROVIDER={name!r} is not a registered provider. "
            f"Registered: {', '.join(available) or 'none'}."
        )


class ProviderRegistry:
    """Provider name → factory, with the pipeline built on request."""

    def __init__(self, factories: Mapping[str, ProviderFactory] | None = None) -> None:
        self._factories: dict[str, ProviderFactory] = {}
        for name, factory in (factories or {}).items():
            self.register(name, factory)

    def register(self, name: str, factory: ProviderFactory) -> None:
        """Add a provider. Refuses to silently replace one that already exists."""
        if not _PROVIDER_NAME.fullmatch(name):
            raise ValueError(
                f"provider name {name!r} must match {AI_PROVIDER_PATTERN} — it is stored on "
                "every model_versions row and selected through an environment variable"
            )
        if name in self._factories:
            raise ValueError(f"a provider named {name!r} is already registered")
        self._factories[name] = factory

    def unregister(self, name: str) -> None:
        """Remove a provider. A no-op for a name that was never registered."""
        self._factories.pop(name, None)

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._factories))

    def is_registered(self, name: str) -> bool:
        return name in self._factories

    def build(self, name: str, settings: Settings) -> AnalysisPipeline:
        """Construct the named provider's pipeline.

        Called once per process (the composition root keeps the result), so a
        provider that loads model weights in its factory pays for it once.
        """
        factory = self._factories.get(name)
        if factory is None:
            raise UnknownProviderError(name, self.names())
        return AnalysisPipeline(name, factory(settings))


#: The process-wide registry.
registry = ProviderRegistry(BUILTIN_PROVIDERS)


def build_pipeline(settings: Settings) -> AnalysisPipeline:
    """The pipeline ``settings.AI_PROVIDER`` selects."""
    return registry.build(settings.AI_PROVIDER, settings)
