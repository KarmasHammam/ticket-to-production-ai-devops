"""Use a fake transport and override credentials even when a local key exists."""

import asyncio
import json

import httpx
import pytest

from hackshield_agent import deepseek


@pytest.mark.parametrize(
    "mode", ["valid", "missing", "invalid", "invented", "timeout", "unauthorized"]
)
def test_extraction(monkeypatch, mode):
    monkeypatch.setenv("AZURE_FOUNDRY_API_KEY", "test-only")

    def reply(request):
        assert (
            str(request.url)
            == "https://ai-hackshield-shared.services.ai.azure.com/openai/v1/chat/completions"
        )
        assert request.headers["api-key"] == "test-only"
        assert json.loads(request.content)["model"] == "DeepSeek-V4-Flash"
        if mode == "timeout":
            raise httpx.ReadTimeout("test")
        if mode == "unauthorized":
            return httpx.Response(401)
        data = {"application": "Inventaire", "team": "Achats", "region": "Italy North"}
        if mode == "missing":
            data["region"] = None
        content = "broken" if mode == "invalid" else json.dumps(data)
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"content": content}}]
            },
        )

    text = "Inventaire pour Achats"
    if mode == "valid":
        text += " en Italy North"
    source, state = asyncio.run(
        deepseek.analyze(42, text, transport=httpx.MockTransport(reply))
    )
    assert (source == "DeepSeek") == (mode in {"valid", "missing"})
    assert (state.parameters is not None) == (mode == "valid")
    if mode == "missing":
        assert state.request.team == "Achats" and "région" in state.message


def test_local_config(monkeypatch, tmp_path):
    path = tmp_path / "azure-agent.env"
    monkeypatch.setattr(deepseek, "KEY_FILE", path)
    monkeypatch.delenv("AZURE_FOUNDRY_API_KEY", raising=False)
    path.write_text("AZURE_FOUNDRY_API_KEY=test-only\n")
    assert deepseek.load_key() == "test-only"
    path.write_text("AZURE_FOUNDRY_API_KEY=\n")
    source, state = asyncio.run(
        deepseek.analyze(43, "Application: Inventaire\nÉquipe: Achats")
    )
    assert source.startswith("Fallback")
    assert state.request.team == "Achats" and state.status == "WAITING_FOR_INFO"


@pytest.mark.parametrize("region", ["Italy North", None])
def test_demo_trace(monkeypatch, capsys, region):
    # A diagnostic must never expose credentials or arbitrary response metadata.
    monkeypatch.setenv("AZURE_FOUNDRY_API_KEY", "private-test-marker")
    fields = {"application": "Inventaire", "team": "Achats", "region": region}

    def reply(request):
        return httpx.Response(
            200,
            json={
                "usage": {"total_tokens": 125},
                "private": "hidden-metadata",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps(fields)},
                    }
                ],
            },
        )

    asyncio.run(deepseek.demo(transport=httpx.MockTransport(reply)))
    output = capsys.readouterr().out
    assert "private-test-marker" not in output and "hidden-metadata" not in output
    assert "HTTP 200" in output and "125 tokens" in output
    assert "RECEIVED" in output
    if region:
        assert output.index("READY") < output.index("SIMULATED")
        assert "inv-t42" in output
    else:
        assert "WAITING_FOR_INFO" in output and "inv-t42" not in output
