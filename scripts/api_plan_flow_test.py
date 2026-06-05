from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import socket
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
PORT = int(os.environ.get("API_FLOW_TEST_PORT", "3917"))
BASE_URL = f"http://127.0.0.1:{PORT}/api"


def request_json(method: str, path: str, payload: dict | None = None, expected_status: int = 200) -> dict:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        f"{BASE_URL}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as response:
            body = json.loads(response.read().decode("utf-8"))
            if response.status != expected_status:
                raise AssertionError(f"{method} {path} expected HTTP {expected_status}, got {response.status}: {body}")
            return body
    except urllib.error.HTTPError as exc:
        body_text = exc.read().decode("utf-8", errors="replace")
        if exc.code == expected_status:
            return json.loads(body_text)
        raise AssertionError(f"{method} {path} failed with HTTP {exc.code}: {body_text}") from exc


def wait_until_ready(process: subprocess.Popen, timeout_seconds: int = 30) -> None:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        if process.poll() is not None:
            stdout, stderr = process.communicate(timeout=1)
            raise AssertionError(f"server exited early\nstdout={stdout}\nstderr={stderr}")
        try:
            with socket.create_connection(("127.0.0.1", PORT), timeout=1):
                pass
            return
        except Exception:
            time.sleep(0.25)
    process.terminate()
    try:
        stdout, stderr = process.communicate(timeout=2)
    except subprocess.TimeoutExpired:
        process.kill()
        stdout, stderr = process.communicate(timeout=2)
    raise AssertionError(f"server did not become ready in time\nstdout={stdout}\nstderr={stderr}")


def run_flow() -> None:
    user_id = f"u_api_{uuid4().hex[:8]}"
    plan = request_json(
        "POST",
        "/plan",
        {
            "user_id": user_id,
            "raw_text": "想在静安一个人安静放松半天，晚餐清淡一点",
            "form_data": {
                "location": "上海静安",
                "party_size": 1,
                "start_time": "14:00",
                "duration_hours": 5,
            },
            "region": "shanghai",
            "district": "jingan",
        },
    )
    plan_id = plan["plan_id"]

    query = urllib.parse.urlencode({"user_id": user_id, "region": "shanghai", "district": "jingan"})
    tree = request_json("GET", f"/plan/{urllib.parse.quote(plan_id)}/tree?{query}")
    assert tree["plan_id"] == plan_id
    assert tree["tree"]["selected_path"][0] == "n_root"

    status = request_json("GET", f"/plan/{urllib.parse.quote(plan_id)}?{query}")
    assert status["status"] in {"ok", "needs_attention"}

    missing = request_json("GET", f"/plan/not-a-real-plan?{query}", expected_status=404)
    assert missing["error"]["code"] == "PLAN_NOT_FOUND"
    assert missing["error"]["message"] == "plan_id was not found"

    select = request_json(
        "POST",
        "/plan/select",
        {
            "user_id": user_id,
            "plan_id": plan_id,
            "parent_node_id": "n_root",
            "selected_child_index": 0,
            "region": "shanghai",
            "district": "jingan",
        },
    )
    assert select["plan_id"] == plan_id
    assert select["selected_path"][:1] == ["n_root"]

    print(json.dumps({"plan_id": plan_id, "tree_status": tree["status"], "reevaluate_status": status["status"]}, ensure_ascii=False))


def main() -> int:
    env = os.environ.copy()
    env.update(
        {
            "PORT": str(PORT),
            "NODE_ENV": "production",
            "DEMO_USE_FAKE_LLM": "true",
            "PYTHONIOENCODING": "utf-8",
        }
    )
    process = subprocess.Popen(
        ["node", "server/index.js"],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    try:
        wait_until_ready(process)
        run_flow()
        return 0
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()


if __name__ == "__main__":
    sys.exit(main())
