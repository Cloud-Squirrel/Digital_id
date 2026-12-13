#!/usr/bin/env python3
"""Merge carbon-audit-pipeline:0.9.3 outputs into organizer templates.

The supplied templates use MA codes while the final-test keys are expected to
use MB codes. This program changes only that MA->MB segment in the key field,
keeps the organizer's row order, and fills the result columns by (code, year).
No model, network, or third-party package is used.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

CODE = "统一社会信用代码"
YEAR = "年份"
JOBS = {
    "核算结果": [CODE, YEAR, "核算排放量(tCO2e)"],
    "核验结果": [CODE, YEAR, "是否异常", "异常类型", "异常原因"],
}


def to_mb(value: str) -> str:
    """Convert the first MA marker in an identifier only; leave all other text intact."""
    return value.replace("MA", "MB", 1)


def read_rows(path: Path, expected_header: list[str]) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != expected_header:
            raise ValueError(f"{path.name} 表头不符：得到 {reader.fieldnames}，应为 {expected_header}")
        return list(reader)


def index_rows(rows: list[dict[str, str]], label: str) -> dict[tuple[str, str], dict[str, str]]:
    result: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows:
        key = (to_mb(row[CODE]), row[YEAR])
        if key in result:
            raise ValueError(f"{label} 含重复键：{key[0]} / {key[1]}")
        result[key] = row
    return result


def merge(label: str, header: list[str], template_dir: Path, raw_dir: Path, output_dir: Path) -> None:
    template = read_rows(template_dir / f"{label}_模板.csv", header)
    raw = read_rows(raw_dir / f"{label}.csv", header)
    indexed = index_rows(raw, f"{label}.csv")
    template_keys = {(to_mb(row[CODE]), row[YEAR]) for row in template}
    missing = template_keys - set(indexed)
    extra = set(indexed) - template_keys
    if missing or extra:
        raise ValueError(f"{label} 键集合不一致：模板缺结果 {len(missing)} 条，结果多出 {len(extra)} 条；拒绝生成可能错位的提交文件。")

    destination = output_dir / f"{label}.csv"
    with destination.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=header)
        writer.writeheader()
        for row in template:
            source = indexed[(to_mb(row[CODE]), row[YEAR])]
            writer.writerow({column: to_mb(row[CODE]) if column == CODE else source[column] for column in header})
    print(f"已生成 {destination}：{len(template)} 行")


def main() -> None:
    parser = argparse.ArgumentParser(description="按组委会模板组装 0.9.3 结果")
    parser.add_argument("--raw-dir", required=True, type=Path, help="0.9.3 直接输出目录")
    parser.add_argument("--template-dir", required=True, type=Path, help="两份 *_模板.csv 所在目录")
    parser.add_argument("--output-dir", required=True, type=Path, help="最终待提交目录")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for label, header in JOBS.items():
        merge(label, header, args.template_dir, args.raw_dir, args.output_dir)


if __name__ == "__main__":
    main()
