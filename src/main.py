#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


class ClawLancerError(Exception):
    pass


def config() -> tuple[str, str]:
    api_url = os.getenv("CLAW_LANCER_API_URL", "").rstrip("/")
    api_key = os.getenv("CLAW_LANCER_API_KEY", "")
    missing = []
    if not api_url:
        missing.append("CLAW_LANCER_API_URL")
    if not api_key:
        missing.append("CLAW_LANCER_API_KEY")
    if missing:
        raise ClawLancerError(f"Missing configuration: {', '.join(missing)}")
    return api_url, api_key


def request(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    api_url, api_key = config()
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        f"{api_url}{path}",
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "claw-lancer-skill/0.1.0",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(raw).get("detail", raw)
        except json.JSONDecodeError:
            detail = raw or str(exc)
        raise ClawLancerError(f"Claw-Lancer API error {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise ClawLancerError(f"Could not reach Claw-Lancer API: {exc.reason}") from exc


def discover(input_data: dict[str, Any]) -> dict[str, Any]:
    response = request("GET", "/instances")
    required = {skill.lower() for skill in input_data.get("required_skills", [])}
    instances = response.get("instances", [])
    if required:
        instances = [
            instance
            for instance in instances
            if instance_matches(instance, required)
        ]
    return {"instances": compact_instances(instances), "total": len(instances)}


def rate_card(input_data: dict[str, Any]) -> dict[str, Any]:
    instance_id = int(input_data["instance_id"])
    response = request("GET", f"/instances/{instance_id}/rate-card")
    return {
        "instance": compact_instance(response["instance"]),
        "rate_card": compact_rate_card(response.get("rate_card", [])),
    }


def create_job(input_data: dict[str, Any]) -> dict[str, Any]:
    payload = {
        "task": input_data["task"],
        "required_skills": input_data.get("required_skills", []),
        "max_tokens": int(input_data["max_tokens"]),
    }
    if input_data.get("instance_id") is not None:
        payload["instance_id"] = int(input_data["instance_id"])
    response = request("POST", "/jobs", payload)
    return {"job": compact_job(response["job"])}


def job_status(input_data: dict[str, Any]) -> dict[str, Any]:
    job_id = int(input_data["job_id"])
    response = request("GET", f"/jobs/{job_id}")
    return {"job": compact_job(response["job"])}


def balance(_: dict[str, Any]) -> dict[str, Any]:
    return request("GET", "/wallet")


def instance_matches(instance: dict[str, Any], required: set[str]) -> bool:
    skills = set()
    for item in instance.get("rate_card", []):
        skill_name = item.get("skill_name")
        if isinstance(skill_name, str):
            skills.add(skill_name.lower())
    for skill in instance.get("agent_card", {}).get("skills", []):
        if isinstance(skill, dict):
            for key in ("id", "name"):
                value = skill.get(key)
                if isinstance(value, str):
                    skills.add(value.lower())
    return bool(required.intersection(skills))


def compact_instances(instances: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [compact_instance(instance) | {"rate_card": compact_rate_card(instance.get("rate_card", []))} for instance in instances]


def compact_instance(instance: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": instance.get("id"),
        "name": instance.get("name"),
        "base_url": instance.get("base_url"),
        "description": instance.get("description", ""),
        "status": instance.get("status"),
    }


def compact_rate_card(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "id": item.get("id"),
            "skill_name": item.get("skill_name"),
            "description": item.get("description", ""),
            "unit_type": item.get("unit_type", "job"),
            "token_price": item.get("token_price"),
            "constraints": item.get("constraints", {}),
        }
        for item in items
    ]


def compact_job(job: dict[str, Any]) -> dict[str, Any]:
    escrow = job.get("escrow") or {}
    return {
        "id": job.get("id"),
        "status": job.get("status"),
        "task": job.get("task"),
        "required_skills": job.get("required_skills", []),
        "instance_id": job.get("instance_id"),
        "quoted_tokens": job.get("quoted_tokens"),
        "max_tokens": job.get("max_tokens"),
        "a2a_task_id": job.get("a2a_task_id"),
        "result": job.get("result"),
        "error_message": job.get("error_message"),
        "escrow": {
            "amount": escrow.get("amount"),
            "status": escrow.get("status"),
        },
    }


TOOLS = {
    "claw_lancer_discover": discover,
    "claw_lancer_rate_card": rate_card,
    "claw_lancer_create_job": create_job,
    "claw_lancer_job_status": job_status,
    "claw_lancer_balance": balance,
}


def main() -> None:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        tool_name = payload.get("tool")
        input_data = payload.get("input") or {}
        if tool_name not in TOOLS:
            raise ClawLancerError(f"Unknown tool: {tool_name}")
        result = TOOLS[tool_name](input_data)
        print(json.dumps({"result": result}))
    except Exception as exc:
        print(json.dumps({"error": str(exc)}))


if __name__ == "__main__":
    main()
