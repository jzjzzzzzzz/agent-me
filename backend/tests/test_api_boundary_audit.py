"""Regressions for defects an independent audit of the public/private boundary confirmed."""

import asyncio

import httpx
import pytest

from app import provider
from app.config import Settings, get_settings
from app.main import app

TOKEN = "t" * 40


@pytest.fixture
def configure(tmp_path):
    (tmp_path / "public").mkdir()
    (tmp_path / "public" / "about.md").write_text("# About\n\nA fictional agent likes orchids.\n")

    def apply(**overrides):
        values = {
            "personal_enabled": True,
            "personal_token": TOKEN,
            "personal_data_dir": str(tmp_path / "private"),
            "knowledge_dir": str(tmp_path / "public"),
            **overrides,
        }
        config = Settings(_env_file=None, **values)
        app.dependency_overrides[get_settings] = lambda: config
        return config

    yield apply
    app.dependency_overrides.pop(get_settings, None)


def post(path, *, content, headers=None):
    async def send():
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(
                path,
                content=content,
                headers={"Content-Type": "application/json", **(headers or {})},
            )

    return asyncio.run(send())


@pytest.mark.parametrize(
    "body", [b'{"question":"\\ud800"}', b'{"question":"x","\\ud800":1}', b'{"question":NaN}']
)
def test_a_malformed_public_body_is_a_validation_error_without_its_value(configure, body):
    configure()

    response = post("/api/v1/chat", content=body)

    assert response.status_code == 422
    assert response.headers.get("x-request-id")
    assert all("input" not in item for item in response.json()["detail"])


def test_a_malformed_private_body_does_not_answer_before_the_token_check(configure):
    configure()
    path = "/api/v1/personal/entries"

    assert post(path, content=b"{bad").status_code == 401
    assert post(path, content=b"{bad", headers={"Authorization": "Bearer wrong"}).status_code == 401
    authorized = post(path, content=b"{bad", headers={"Authorization": f"Bearer {TOKEN}"})
    assert authorized.status_code == 422

    configure(personal_enabled=False)
    assert post(path, content=b"{bad").status_code == 404


def test_a_provider_answer_that_cannot_be_encoded_is_an_invalid_response():
    body = b'{"choices":[{"message":{"content":"bad \\ud800 text"}}]}'

    with pytest.raises(provider.ProviderError) as raised:
        provider._answer_content(body, 1000)

    assert raised.value.code == "provider_response_invalid"


@pytest.mark.parametrize(
    "overrides", [{"llm_base_url": "http://[::1"}, {"llm_api_key": "fixture-ключ"}]
)
def test_unusable_provider_settings_are_a_classified_failure(overrides):
    values = {
        "llm_base_url": "http://model.fixture.invalid/v1",
        "llm_api_key": "fixture-key",
        "llm_model": "fictional",
        **overrides,
    }
    settings = Settings(_env_file=None, **values)

    def never(request):
        raise httpx.ConnectError("stopped before any connection")

    with pytest.raises(provider.ProviderError) as raised:
        asyncio.run(
            provider.request_completion(
                messages=[{"role": "user", "content": "fictional"}],
                settings=settings,
                transport=httpx.MockTransport(never),
            )
        )

    assert raised.value.code == "provider_unavailable"


def test_a_validation_message_does_not_quote_a_submitted_tag(configure):
    configure()
    headers = {"Authorization": f"Bearer {TOKEN}"}
    tag = "FICTIONAL-TAG" * 400

    response = post(
        "/api/v1/personal/agent",
        content=('{"intent":{"kind":"' + tag + '"},"' + "k" * 500 + '":1}').encode(),
        headers=headers,
    )

    assert response.status_code == 422
    assert "FICTIONAL-TAG" not in response.text
    assert "k" * 101 not in response.text
