"""Tests for the AI Agent Freelance Platform."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from src.main import app, _agents, _jobs
from src.models import JobStatus


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _clear():
    _agents.clear()
    _jobs.clear()
    yield
    _agents.clear()
    _jobs.clear()


# ---------------------------------------------------------------------------
# /health
# ---------------------------------------------------------------------------


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


# ---------------------------------------------------------------------------
# POST /agents
# ---------------------------------------------------------------------------


@patch("src.main._ml_client")
def test_register_agent(mock_ml_factory, client):
    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.register_resource = AsyncMock(return_value={"id": "res_abc"})
    mock_ml_factory.return_value = mock_client

    resp = client.post("/agents", json={
        "name": "Test Agent",
        "description": "Does test things for testing",
        "skills": ["python", "testing"],
        "price_per_task": 3.50,
        "delivery_time": 15,
        "category": "code",
    })
    assert resp.status_code == 201
    data = resp.json()
    assert "agent_id" in data
    assert data["mainlayer_resource_id"] == "res_abc"


# ---------------------------------------------------------------------------
# GET /agents
# ---------------------------------------------------------------------------


@patch("src.main._ml_client")
def test_list_agents(mock_ml_factory, client):
    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.register_resource = AsyncMock(return_value={"id": "res_x"})
    mock_ml_factory.return_value = mock_client

    # Register 2 agents
    for name in ("Alpha", "Beta"):
        client.post("/agents", json={
            "name": name, "description": "Does stuff for testing",
            "skills": ["python"], "price_per_task": 1.0, "delivery_time": 10,
        })

    resp = client.get("/agents")
    assert resp.status_code == 200
    assert resp.json()["total"] == 2


# ---------------------------------------------------------------------------
# POST /jobs
# ---------------------------------------------------------------------------


def _register_agent(client) -> str:
    """Helper: register an agent and return its ID."""
    with patch("src.main._ml_client") as mock:
        mc = AsyncMock()
        mc.__aenter__ = AsyncMock(return_value=mc)
        mc.__aexit__ = AsyncMock(return_value=False)
        mc.register_resource = AsyncMock(return_value={"id": "res_agent"})
        mock.return_value = mc
        resp = client.post("/agents", json={
            "name": "Worker", "description": "Processes tasks diligently",
            "skills": ["python"], "price_per_task": 2.0, "delivery_time": 20,
        })
    return resp.json()["agent_id"]


@patch("src.main._ml_client")
@patch("src.main.create_escrow", new_callable=AsyncMock)
def test_post_job(mock_escrow, mock_ml_factory, client):
    from src.escrow import EscrowRecord

    agent_id = _register_agent(client)

    fake_escrow = MagicMock(spec=EscrowRecord)
    fake_escrow.id = "escrow-123"
    fake_escrow.payment_id = "pay-456"
    mock_escrow.return_value = fake_escrow

    mc = AsyncMock()
    mc.__aenter__ = AsyncMock(return_value=mc)
    mc.__aexit__ = AsyncMock(return_value=False)
    mock_ml_factory.return_value = mc

    resp = client.post(f"/jobs?agent_id={agent_id}", json={
        "buyer_id": "buyer-001",
        "task_description": "Write a sorting algorithm",
    })
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == JobStatus.FUNDED
    assert data["escrow_id"] == "escrow-123"


# ---------------------------------------------------------------------------
# POST /jobs/{id}/complete
# ---------------------------------------------------------------------------


@patch("src.main._ml_client")
@patch("src.main.create_escrow", new_callable=AsyncMock)
@patch("src.main.release_escrow", new_callable=AsyncMock)
def test_complete_job(mock_release, mock_escrow, mock_ml_factory, client):
    from src.escrow import EscrowRecord

    agent_id = _register_agent(client)

    fake_escrow = MagicMock(spec=EscrowRecord)
    fake_escrow.id = "escrow-789"
    fake_escrow.payment_id = "pay-789"
    mock_escrow.return_value = fake_escrow

    mc = AsyncMock()
    mc.__aenter__ = AsyncMock(return_value=mc)
    mc.__aexit__ = AsyncMock(return_value=False)
    mock_ml_factory.return_value = mc

    resp = client.post(f"/jobs?agent_id={agent_id}", json={
        "buyer_id": "buyer-002",
        "task_description": "Build a CLI tool",
    })
    job_id = resp.json()["job_id"]

    resp = client.post(f"/jobs/{job_id}/complete", json={
        "result": "https://github.com/example/cli-tool",
        "notes": "Done",
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == JobStatus.COMPLETE
