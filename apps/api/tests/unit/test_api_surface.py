"""HTTP-level behaviour of the M0 surface.

These run entirely in-process against the ASGI app — no server, no database.
"""

from __future__ import annotations

from httpx import ASGITransport, AsyncClient

from app.ai.labels import EMOTIONS, RISK_LEVELS, TOKEN_TYPES
from app.core.config import Settings
from app.core.constants import API_V1_PREFIX, REQUEST_ID_HEADER
from app.main import create_app


async def test_root_advertises_the_service(client: AsyncClient) -> None:
    response = await client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["service"] == "Salience"
    assert body["api"] == API_V1_PREFIX
    assert "not a diagnosis" in body["disclaimer"]


async def test_liveness_probe(client: AsyncClient) -> None:
    response = await client.get(f"{API_V1_PREFIX}/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


async def test_every_response_carries_a_request_id(client: AsyncClient) -> None:
    response = await client.get(f"{API_V1_PREFIX}/health")
    assert response.headers[REQUEST_ID_HEADER]
    assert "Server-Timing" in response.headers


async def test_an_inbound_request_id_is_honoured(client: AsyncClient) -> None:
    """A trace started by the Next.js BFF must stay one trace."""
    response = await client.get(
        f"{API_V1_PREFIX}/health", headers={REQUEST_ID_HEADER: "trace-from-bff"}
    )
    assert response.headers[REQUEST_ID_HEADER] == "trace-from-bff"


async def test_security_headers_are_present(client: AsyncClient) -> None:
    response = await client.get(f"{API_V1_PREFIX}/health")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "Content-Security-Policy" in response.headers


async def test_vocabulary_endpoint_publishes_the_frozen_labels(client: AsyncClient) -> None:
    response = await client.get(f"{API_V1_PREFIX}/meta/vocabulary")
    assert response.status_code == 200

    body = response.json()
    assert body["emotions"] == list(EMOTIONS)
    assert body["risk_levels"] == list(RISK_LEVELS)
    assert body["token_types"] == list(TOKEN_TYPES)
    assert set(body["emotion_valence"]) == set(EMOTIONS)
    assert body["risk_scores"] == {"Low": 1, "Medium": 2, "High": 3}


async def test_unknown_route_returns_a_problem_document(client: AsyncClient) -> None:
    response = await client.get(f"{API_V1_PREFIX}/does-not-exist")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")

    problem = response.json()
    assert problem["code"] == "RESOURCE_NOT_FOUND"
    assert problem["status"] == 404
    assert problem["type"].endswith("/resource-not-found")
    assert problem["request_id"]


async def test_wrong_method_returns_a_problem_document(client: AsyncClient) -> None:
    response = await client.post(f"{API_V1_PREFIX}/health")
    assert response.status_code == 405
    assert response.json()["code"] == "METHOD_NOT_ALLOWED"


async def test_openapi_schema_pins_the_emotion_union(client: AsyncClient) -> None:
    """The generated TypeScript union is only as good as the schema behind it.

    Pydantic renders a ``Literal`` as an inline string enum, which
    openapi-typescript turns into a closed union. If this ever degrades to a
    bare ``string`` the frontend silently loses exhaustiveness checking on the
    emotion palette, so it is asserted rather than assumed.
    """
    response = await client.get("/openapi.json")
    assert response.status_code == 200
    schemas = response.json()["components"]["schemas"]

    def enum_values(schema: dict[str, object]) -> set[str]:
        items = schema["items"]
        assert isinstance(items, dict)
        if "$ref" in items:
            name = str(items["$ref"]).rsplit("/", 1)[-1]
            items = schemas[name]
        assert "enum" in items, "expected a closed enum, not an open string"
        return set(items["enum"])  # type: ignore[arg-type]

    properties = schemas["VocabularyResponse"]["properties"]
    assert enum_values(properties["emotions"]) == set(EMOTIONS)
    assert enum_values(properties["risk_levels"]) == set(RISK_LEVELS)
    assert enum_values(properties["token_types"]) == set(TOKEN_TYPES)


async def test_openapi_publishes_the_error_contract(client: AsyncClient) -> None:
    """RFC 9457 is only a contract if it is in the schema the frontend generates from."""
    response = await client.get("/openapi.json")
    schemas = response.json()["components"]["schemas"]

    assert "ProblemDetail" in schemas
    assert "ErrorDetail" in schemas
    required = set(schemas["ProblemDetail"]["required"])
    assert {"type", "title", "status", "detail", "code"} <= required


async def test_a_database_time_limit_is_a_503_not_a_500(settings: Settings) -> None:
    """asyncpg raises the built-in TimeoutError at its connect and statement
    limits, unwrapped by SQLAlchemy (ADR-083). The caller must be told the
    database did not answer, not that the server broke."""
    app = create_app(settings)

    @app.get("/__database-timeout")
    async def database_timeout() -> None:
        raise TimeoutError

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http:
        response = await http.get("/__database-timeout")

    assert response.status_code == 503
    body = response.json()
    assert body["code"] == "DATABASE_UNAVAILABLE"
    assert "did not answer in time" in body["detail"]
