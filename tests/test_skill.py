from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "src" / "main.py"


def load_skill_module():
    spec = importlib.util.spec_from_file_location("claw_lancer_skill", MAIN)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_missing_env_returns_error() -> None:
    env = os.environ.copy()
    env.pop("CLAW_LANCER_API_URL", None)
    env.pop("CLAW_LANCER_API_KEY", None)
    result = subprocess.run(
        [sys.executable, str(MAIN)],
        input=json.dumps({"tool": "claw_lancer_balance", "input": {}}),
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )

    payload = json.loads(result.stdout)
    assert "Missing configuration" in payload["error"]


def test_discover_filters_instances(monkeypatch) -> None:
    module = load_skill_module()

    def fake_request(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        return {
            "instances": [
                {
                    "id": 1,
                    "name": "Researcher",
                    "base_url": "https://worker.example.com",
                    "status": "active",
                    "rate_card": [{"id": 7, "skill_name": "research", "token_price": 25}],
                    "agent_card": {"skills": [{"id": "research"}]},
                },
                {
                    "id": 2,
                    "name": "Coder",
                    "base_url": "https://coder.example.com",
                    "status": "active",
                    "rate_card": [{"id": 8, "skill_name": "coding", "token_price": 40}],
                    "agent_card": {"skills": [{"id": "coding"}]},
                },
            ]
        }

    monkeypatch.setattr(module, "request", fake_request)

    result = module.discover({"required_skills": ["research"]})

    assert result["total"] == 1
    assert result["instances"][0]["name"] == "Researcher"
    assert result["instances"][0]["rate_card"][0]["token_price"] == 25


def test_create_job_maps_payload(monkeypatch) -> None:
    module = load_skill_module()
    captured: dict[str, Any] = {}

    def fake_request(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        captured["method"] = method
        captured["path"] = path
        captured["body"] = body
        return {
            "job": {
                "id": 10,
                "status": "dispatched",
                "task": "Research ACME",
                "required_skills": ["research"],
                "instance_id": 1,
                "quoted_tokens": 25,
                "max_tokens": 50,
                "a2a_task_id": "remote-1",
                "result": None,
                "error_message": None,
                "escrow": {"amount": 25, "status": "held"},
            }
        }

    monkeypatch.setattr(module, "request", fake_request)

    result = module.create_job(
        {
            "task": "Research ACME",
            "required_skills": ["research"],
            "instance_id": 1,
            "max_tokens": 50,
        }
    )

    assert captured == {
        "method": "POST",
        "path": "/jobs",
        "body": {
            "task": "Research ACME",
            "required_skills": ["research"],
            "max_tokens": 50,
            "instance_id": 1,
        },
    }
    assert result["job"]["escrow"] == {"amount": 25, "status": "held"}

