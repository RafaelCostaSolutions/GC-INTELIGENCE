"""Preflight validation for legacy CSV imports; never writes to production tables."""
from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path

REQUIRED = {"source_id", "hospital_id", "record_type"}
SAFE_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def validate(path: Path) -> dict[str, object]:
    errors: list[dict[str, object]] = []
    seen: Counter[str] = Counter()
    total = 0
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        headers = set(reader.fieldnames or [])
        missing = sorted(REQUIRED - headers)
        if missing:
            return {"file": path.name, "rows": 0, "valid": False,
                    "errors": [{"row": 1, "code": "missing_columns", "columns": missing}]}
        for row_number, row in enumerate(reader, start=2):
            total += 1
            source_id = (row.get("source_id") or "").strip()
            hospital_id = (row.get("hospital_id") or "").strip()
            record_type = (row.get("record_type") or "").strip()
            if not SAFE_ID.fullmatch(source_id):
                errors.append({"row": row_number, "code": "invalid_source_id"})
            seen[source_id] += 1
            if not hospital_id.isdigit() or int(hospital_id) < 1:
                errors.append({"row": row_number, "code": "invalid_hospital_id"})
            if not record_type:
                errors.append({"row": row_number, "code": "missing_record_type"})
    duplicates = [key for key, count in seen.items() if key and count > 1]
    if duplicates:
        errors.append({"code": "duplicate_source_ids", "count": len(duplicates)})
    return {"file": path.name, "rows": total, "valid": not errors, "errors": errors}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    result = validate(args.csv_file)
    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    print(rendered)
    if args.report:
        args.report.write_text(rendered + "\n", encoding="utf-8")
    return 0 if result["valid"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
