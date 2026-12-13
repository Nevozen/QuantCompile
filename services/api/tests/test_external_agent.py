"""Real SDK stdio transport, local grants and a disposable loopback server. No model access."""

from __future__ import annotations

import json
import secrets
import socket
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any

import anyio
import pytest
import uvicorn
from fastapi.testclient import TestClient
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from quantcompile.agents import access, codex
from quantcompile.api.app import create_app
from quantcompile.api.security import AccessPolicy
from quantcompile.application.bootstrap import open_application
from quantcompile.config import Settings
from quantcompile.persistence.types import utc_now
from quantcompile.workspace import Workspace


@contextmanager
def _server(settings: Settings) -> Iterator[tuple[TestClient, int]]:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        key = secrets.token_urlsafe(32)
        policy = AccessPolicy.for_local(token=key, host="127.0.0.1", port=port)
        workspace = open_application(settings)
        app = create_app(workspace, policy)
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                log_config=None,
                access_log=False,
                proxy_headers=False,
                ws="none",
                lifespan="off",
                loop="asyncio",
            )
        )
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        try:
            with TestClient(
                app, base_url=f"http://127.0.0.1:{port}", headers={"Authorization": f"Bearer {key}"}
            ) as client:
                thread.start()
                deadline = time.monotonic() + 8
                while not server.started and time.monotonic() < deadline:
                    time.sleep(0.01)
                assert server.started
                yield client, port
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            workspace.close()


async def _exercise(client: TestClient, port: int, project: str) -> None:
    root = f"/api/v1/projects/{project}"
    [paper] = client.get(root + "/papers").json()["items"]
    [dataset] = client.get(root + "/datasets").json()["items"]
    [spec] = client.get(root + "/specifications").json()["items"]
    doc = client.get(f"/api/v1/specifications/{spec['id']}/revisions/1").json()["content"]
    params = StdioServerParameters(command=sys.executable, args=codex.mcp_args(port))
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as mcp:
        await mcp.initialize()
        tools = await mcp.list_tools()
        assert {tool.name for tool in tools.tools} == {
            "get_pairing_code",
            "get_project_context",
            "get_contract",
            "read_paper_pages",
            "get_strategy_spec",
            "get_dataset_metadata",
            "get_backtest_results",
            "propose_analysis",
            "propose_strategy_spec",
            "submit_strategy_spec",
            "propose_strategy_code",
        }
        assert (await mcp.call_tool("get_project_context", {})).is_error
        pair = await mcp.call_tool("get_pairing_code", {})
        assert pair.structured_content
        response = client.post(
            root + "/connections",
            json={
                "fingerprint": pair.structured_content["fingerprint"],
                "approved_by": "Tester",
                "scope": {
                    "paper_id": paper["id"],
                    "first_page": 2,
                    "last_page": 3,
                    "dataset_id": dataset["id"],
                    "allow_proposals": True,
                },
            },
        )
        assert response.status_code == 201, response.text
        context = await mcp.call_tool("get_project_context", {})
        assert context.structured_content
        assert context.structured_content["project_id"] == project
        assert "fingerprint" not in response.json()
        denied = await mcp.call_tool("read_paper_pages", {"first_page": 1, "last_page": 2})
        assert denied.is_error
        pages = await mcp.call_tool("read_paper_pages", {"first_page": 2, "last_page": 2})
        assert pages.structured_content
        assert pages.structured_content["untrusted_content"] is True
        assert "SMA(20, t)" in pages.structured_content["pages"][0]["text"]
        metadata = await mcp.call_tool("get_dataset_metadata", {})
        assert metadata.structured_content
        assert metadata.structured_content["coverage"]["rows"] == 731
        assert "preview" not in metadata.structured_content["coverage"]
        assert (await mcp.call_tool("get_strategy_spec", {})).is_error
        assert (await mcp.call_tool("get_backtest_results", {})).is_error
        assert (await mcp.call_tool("propose_strategy_code", {"source": "unreviewed"})).is_error
        args = {"document_json": json.dumps(doc)}
        checked = await mcp.call_tool("propose_strategy_spec", args)
        assert checked.structured_content
        assert checked.structured_content["status"] == "validated_only"
        assert client.get(root + "/agents").json()["items"] == []
        result = await mcp.call_tool("submit_strategy_spec", args)
        assert result.structured_content
        assert result.structured_content["status"] == "pending_review"
        assert len(client.get(root + "/specifications").json()["items"]) == 1
        assert len(client.get(root + "/agents").json()["items"]) == 1
        assert client.delete(root + "/connections/" + response.json()["id"]).status_code == 204
        assert (await mcp.call_tool("get_project_context", {})).is_error
        events = client.get(root + "/agents/events").json()["items"]
        assert any(event["kind"] == "tool_refused" for event in events)
        assert "SMA(20," not in str(events)
        assert pair.structured_content["fingerprint"] not in str(events)


def test_stdio_client_has_only_the_granted_scope(settings: Settings) -> None:
    with _server(settings) as (client, port):
        project = client.post("/api/v1/projects/sample").json()["id"]
        anyio.run(_exercise, client, port, project)


def test_key_separation_limits_and_rejected_inputs(
    client: TestClient,
    workspace: Workspace,
    approved_example: tuple[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, revision = approved_example
    key = secrets.token_urlsafe(32)
    headers = {"Authorization": f"MCP {key}"}
    root = f"/api/v1/projects/{project}"
    other = client.post("/api/v1/projects", json={"name": "Other"}).json()["id"]
    pairing: dict[str, Any] = {
        "fingerprint": access.fingerprint(key),
        "approved_by": "Tester",
        "scope": {"revision_id": revision},
    }
    call = access.MCP_PATH
    read = {"tool": "get_strategy_spec"}
    assert client.post(f"/api/v1/projects/{other}/connections", json=pairing).status_code == 404
    assert client.post(call, headers=headers, json=read).status_code == 401
    assert client.post(root + "/connections", json=pairing).status_code == 201
    assert client.post(root + "/connections", json=pairing).status_code == 409
    assert client.get(root + "/strategies", headers=headers).status_code == 401
    assert client.post(call, json=read).status_code == 401
    assert client.post(call, headers=headers, json={**read, "project_id": other}).status_code == 422
    assert client.post(call, headers=headers, json={"tool": "approve"}).status_code == 422
    result = client.post(call, headers=headers, json=read)
    assert result.status_code == 200
    assert "approved_by" not in result.text
    proposal = {"tool": "propose_strategy_code", "text": "# sample"}
    assert client.post(call, headers=headers, json=proposal).status_code == 422
    later = utc_now() + timedelta(minutes=16)
    with monkeypatch.context() as patch:
        patch.setattr(access, "utc_now", lambda: later)
        assert client.post(call, headers=headers, json=read).status_code == 401
    pairing["scope"]["allow_proposals"] = True
    assert client.post(root + "/connections", json=pairing).status_code == 201
    sensitive = "sk-" + "z" * 42
    blocked = client.post(call, headers=headers, json={**proposal, "text": sensitive})
    assert blocked.json()["error"]["code"] == "sensitive_material"
    assert sensitive not in client.get(root + "/agents/events").text
    assert sensitive.encode() not in workspace.settings.database_path.read_bytes()
    accepted = client.post(call, headers=headers, json=proposal)
    assert accepted.json()["status"] == "pending_review"
    assert client.get(root + "/strategies").json()["items"] == []
    assert client.get(root + "/runs").json()["total"] == 0
    assert client.get(root + "/connections").json()["items"][0]["remaining"] == 62
