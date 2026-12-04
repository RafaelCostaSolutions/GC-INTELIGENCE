from __future__ import annotations

import subprocess
import sys
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "scripts" / "validate_legacy_csv.py"


def run_validator(tmp_path: Path, csv_text: str) -> subprocess.CompletedProcess[str]:
    source = tmp_path / "legacy.csv"
    source.write_text(csv_text, encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(source)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_valid_legacy_csv_passes_without_echoing_values(tmp_path: Path) -> None:
    result = run_validator(
        tmp_path,
        "source_id,hospital_id,record_type\nlegacy-001,12,patient\n",
    )
    assert result.returncode == 0
    assert '"valid": true' in result.stdout
    assert "legacy-001" not in result.stdout


def test_duplicate_source_ids_fail_preflight(tmp_path: Path) -> None:
    result = run_validator(
        tmp_path,
        "source_id,hospital_id,record_type\nlegacy-001,12,patient\nlegacy-001,12,patient\n",
    )
    assert result.returncode == 2
    assert "duplicate_source_ids" in result.stdout


def test_missing_required_columns_fail_preflight(tmp_path: Path) -> None:
    result = run_validator(tmp_path, "id,name\n1,Paciente\n")
    assert result.returncode == 2
    assert "missing_columns" in result.stdout
