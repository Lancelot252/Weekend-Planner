import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4


def test_cli_accepts_utf8_bom_json():
    tmp_dir = Path(".tmp")
    tmp_dir.mkdir(exist_ok=True)
    request_path = tmp_dir / f"request_{uuid4().hex}.json"
    request_path.write_text("{}", encoding="utf-8-sig")

    try:
        result = subprocess.run(
            [sys.executable, "-m", "src.main", "demo-mock-summary", "--input", str(request_path)],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
    finally:
        request_path.unlink(missing_ok=True)

    payload = json.loads(result.stdout)
    assert payload["regions"] >= 1
    assert payload["pois"] >= 1
