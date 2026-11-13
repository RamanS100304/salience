"""The provider registry, ``AI_PROVIDER``, and failing fast at startup."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.ai.pipeline import ProviderBundle
from app.ai.registry import (
    BUILTIN_PROVIDERS,
    ProviderRegistry,
    UnknownProviderError,
    build_pipeline,
    registry,
)
from app.core.config import Settings
from app.main import create_app
from tests.factories.analysis_fakes import ScriptedProvider


def settings(**overrides: object) -> Settings:
    return Settings(
        DATABASE_URL="postgresql+asyncpg://u:p@localhost/db",
        DIRECT_DATABASE_URL="postgresql+psycopg://u:p@localhost/db",
        JWT_SECRET_KEY="test-only-secret-value-not-used-in-any-real-environment",
        **overrides,  # type: ignore[arg-type]
    )


def scripted(_: Settings) -> ProviderBundle:
    return ScriptedProvider().bundle()


class TestTheRegistry:
    def test_the_build_ships_with_the_mock_and_the_trained_models(self) -> None:
        """The trained models arrived as one entry here (ADR-078) — never as a stub."""
        assert set(BUILTIN_PROVIDERS) == {"mock", "bert"}
        assert registry.is_registered("mock")
        assert registry.is_registered("bert")

    def test_the_default_setting_builds_the_mock(self) -> None:
        assert build_pipeline(settings()).identity.provider == "mock"

    def test_an_unknown_provider_names_what_is_available(self) -> None:
        with pytest.raises(UnknownProviderError) as caught:
            ProviderRegistry({"mock": scripted, "other": scripted}).build("absent", settings())
        assert "Registered: mock, other" in str(caught.value)

    def test_a_provider_cannot_be_replaced_by_accident(self) -> None:
        local = ProviderRegistry({"mock": scripted})
        with pytest.raises(ValueError, match="already registered"):
            local.register("mock", scripted)

    @pytest.mark.parametrize("name", ["", "Mock", "has space", "9lives", "x" * 40, "semi;colon"])
    def test_a_name_that_could_not_be_configured_is_refused(self, name: str) -> None:
        with pytest.raises(ValueError, match="must match"):
            ProviderRegistry().register(name, scripted)

    def test_register_and_unregister_round_trip(self) -> None:
        local = ProviderRegistry()
        local.register("scripted", scripted)
        assert local.names() == ("scripted",)
        assert local.build("scripted", settings()).identity.distress.name == "scripted-distress"
        local.unregister("scripted")
        local.unregister("scripted")
        assert local.names() == ()


class TestTheSetting:
    def test_any_well_formed_name_is_accepted_by_config(self) -> None:
        """Config validates the *shape*; the registry decides what exists."""
        assert settings(AI_PROVIDER="mentalbert").AI_PROVIDER == "mentalbert"
        assert settings(AI_PROVIDER="a-b_c2").AI_PROVIDER == "a-b_c2"

    @pytest.mark.parametrize("value", ["", "MOCK", "mock provider", "../etc"])
    def test_a_malformed_name_is_refused_by_config(self, value: str) -> None:
        with pytest.raises(ValidationError):
            settings(AI_PROVIDER=value)


class TestStartup:
    def test_an_unregistered_provider_stops_the_process_at_startup(self) -> None:
        """Not a 503 on the first analysis an hour later: the lifespan builds the
        pipeline, so a typo in AI_PROVIDER fails the deploy."""
        app = create_app(settings(AI_PROVIDER="mentalbert"))
        with pytest.raises(UnknownProviderError, match="mentalbert"), TestClient(app):
            pass

    def test_the_lifespan_leaves_the_pipeline_built(self) -> None:
        app = create_app(settings())
        with TestClient(app):
            assert app.state.analysis_pipeline.identity.provider == "mock"
