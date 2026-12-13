"""Safe structure-recovery agent for carbon-audit-pipeline:0.9.3.

The Qwen endpoint sees only directory/file/header metadata and controlled error
summaries. It can choose registered recovery tools, but never executes code or
receives source rows. The final pipeline remains the 0.9.3 image application.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


DATASETS: dict[str, dict[str, Any]] = {
    "base": {"file": "企业基础信息.csv", "aliases": ["1_企业基础信息.csv", "企业基本信息.csv"], "columns": ["统一社会信用代码", "企业名称", "所属行业", "所属区县"]},
    "emission": {"file": "企业自报碳排放数据.csv", "aliases": ["2_企业碳排放数据.csv", "企业碳排放数据.csv"], "columns": ["统一社会信用代码", "企业名称", "企业二氧化碳排放量", "年份"]},
    "activity": {"file": "企业活动数据.csv", "aliases": ["8_企业活动数据.csv"], "columns": ["统一社会信用代码", "年份", "燃料品种1", "燃料消耗量1", "燃料计量单位1", "燃料品种2", "燃料消耗量2", "燃料计量单位2", "净购入电力(MWh)", "净购入热力(GJ)", "过程产品名称", "过程产品产量(t)"]},
    "monitor": {"file": "工业污染源在线监测数据.csv", "aliases": ["3_工业污染源在线监测数据.csv"], "columns": ["统一社会信用代码", "企业名称", "污染物名称", "污染物数值", "标准值", "计量单位", "监测时间", "是否超标"]},
    "permit": {"file": "企业排污许可证数据.csv", "aliases": ["4_企业排污许可证数据.csv"], "columns": ["许可证编号", "统一社会信用代码", "单位名称", "行业类别", "有效期限"]},
    "factor": {"file": "排放因子标准.csv", "aliases": ["5_排放因子标准.csv"], "columns": ["因子类别", "适用层级", "行业/品种", "参数名称", "参数数值", "计量单位"]},
    "admin": {"file": "北京市行政区划.csv", "aliases": ["6_北京市行政区划.csv"], "columns": ["区县级行政区划代码", "区县级行政区划名称"]},
    "economy": {"file": "北京市经济统计数据.csv", "aliases": ["7_北京市经济统计数据.csv"], "columns": ["区域编码", "区域名称", "指标名称", "年份", "指标值", "单位"]},
}

# Deliberately small: only unambiguous label variants are allowed automatically.
SAFE_ALIASES = {
    "统一社会信用代码": {"统一信用代码", "社会信用代码", "信用代码"},
    "企业名称": {"单位名称", "公司名称"},
    "所属行业": {"行业", "所属行业类别"}, "所属区县": {"区县", "所属区域"},
    "企业二氧化碳排放量": {"二氧化碳排放量", "CO2排放量", "碳排放量"},
    "年份": {"年度", "统计年度"}, "净购入电力(MWh)": {"净购入电力", "购入电力(MWh)"},
    "净购入热力(GJ)": {"净购入热力", "购入热力(GJ)"}, "过程产品产量(t)": {"过程产品产量", "产品产量(t)"},
}


def normal(value: str) -> str:
    return re.sub(r"[\s_\-（）()\[\]【】]", "", value or "").lower()


def config(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return {"key": values.get("LLM_API_KEY", os.getenv("LLM_API_KEY", "")),
            "base": values.get("LLM_BASE_URL", "http://172.16.4.3:8080/v1").rstrip("/"),
            "model": values.get("LLM_MODEL", "Qwen3.6-35B-A3B")}


def csv_profile(path: Path, root: Path) -> dict[str, Any]:
    raw = path.read_bytes()[:131072]
    encoding = next((enc for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk") if _decodes(raw, enc)), "unknown")
    headers: list[str] = []
    if encoding != "unknown":
        headers = next(csv.reader(raw.decode(encoding, errors="replace").splitlines()), [])
    names = [path.name, *sum((value["aliases"] for value in DATASETS.values()), [])]
    candidates = []
    for key, dataset in DATASETS.items():
        required = dataset["columns"]
        coverage = sum(normal(column) in {normal(item) for item in headers} for column in required)
        name_score = 100 if normal(path.name) == normal(dataset["file"]) else (95 if any(normal(path.name) == normal(alias) for alias in dataset["aliases"]) else 0)
        score = name_score + round(80 * coverage / len(required), 1)
        candidates.append({"dataset": key, "score": score, "required_coverage": f"{coverage}/{len(required)}"})
    return {"path": path.relative_to(root).as_posix(), "encoding": encoding, "headers": headers, "approx_rows": max(0, raw.count(b"\n") - 1), "candidates": sorted(candidates, key=lambda item: item["score"], reverse=True)[:3]}


def _decodes(raw: bytes, encoding: str) -> bool:
    try:
        raw.decode(encoding)
        return True
    except UnicodeDecodeError:
        return False


def profile(root: Path) -> dict[str, Any]:
    files = [csv_profile(path, root) for path in sorted(root.rglob("*.csv"))]
    deterministic = deterministic_mapping(files)
    return {"input_root": str(root), "csv_files": files, "deterministic_mapping": deterministic}


def deterministic_mapping(files: list[dict[str, Any]]) -> dict[str, str]:
    result: dict[str, str] = {}
    used: set[str] = set()
    for key, dataset in DATASETS.items():
        exact = [item for item in files if normal(Path(item["path"]).name) in {normal(dataset["file"]), *(normal(alias) for alias in dataset["aliases"])}]
        full = [item for item in files if item["candidates"] and item["candidates"][0]["dataset"] == key and item["candidates"][0]["required_coverage"] == f"{len(dataset['columns'])}/{len(dataset['columns'])}"]
        options = exact or full
        if len(options) == 1 and options[0]["path"] not in used:
            result[key] = options[0]["path"]
            used.add(options[0]["path"])
    return result


def ask_llm(settings: dict[str, str], state: dict[str, Any]) -> dict[str, Any]:
    if not settings["key"]:
        raise RuntimeError("未提供现场 LLM_API_KEY")
    system = """你是赛题八输入恢复智能体。目标是让 carbon-audit-pipeline:0.9.3 在不修改原始输入、不虚构任意数据的前提下运行。你只能从 state.profile.csv_files 中选择已有 CSV，工具仅支持 profile_input、stage_input、run_pipeline、read_status、finish、escalate。不能要求 Shell 命令，不能创建数据。header_renames 仅能映射已有表头到所列目标必需列；若无高置信度映射必须 escalate。只返回一个 JSON 对象：{action,arguments,rationale}。"""
    payload = {"model": settings["model"], "temperature": 0.0, "max_tokens": 1000,
               "chat_template_kwargs": {"enable_thinking": False, "thinking": False},
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(state, ensure_ascii=False)}]}
    request = urllib.request.Request(settings["base"] + "/chat/completions", data=json.dumps(payload, ensure_ascii=False).encode(), headers={"Authorization": "Bearer " + settings["key"], "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            text = json.loads(response.read().decode())["choices"][0]["message"]["content"]
    except (urllib.error.URLError, urllib.error.HTTPError, KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"内网大模型调用失败：{exc}") from exc
    match = re.search(r"\{.*\}", text.strip(), re.S)
    if not match:
        raise RuntimeError("大模型未返回 JSON 工具决策")
    return json.loads(match.group(0))


def validate_renames(dataset: str, headers: list[str], proposal: dict[str, str]) -> dict[str, str]:
    allowed: dict[str, str] = {}
    expected = set(DATASETS[dataset]["columns"])
    for source, target in proposal.items():
        if source not in headers or target not in expected:
            continue
        if normal(source) == normal(target) or normal(source) in {normal(item) for item in SAFE_ALIASES.get(target, set())}:
            allowed[source] = target
    return allowed


def stage(root: Path, work: Path, mapping: dict[str, str], renames: dict[str, dict[str, str]], files: list[dict[str, Any]]) -> dict[str, Any]:
    if set(mapping) != set(DATASETS) or len(set(mapping.values())) != len(mapping):
        raise ValueError("映射必须唯一覆盖 0.9.3 的全部八类输入表")
    available = {item["path"]: item for item in files}
    if not set(mapping.values()).issubset(available):
        raise ValueError("映射引用了输入目录中不存在的 CSV")
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    actions = []
    for dataset, relative in mapping.items():
        meta = available[relative]
        source, destination = root / relative, work / DATASETS[dataset]["file"]
        safe = validate_renames(dataset, meta["headers"], renames.get(dataset, {}))
        needs_rewrite = bool(safe) or meta["encoding"] not in {"utf-8", "utf-8-sig"}
        if not needs_rewrite:
            shutil.copy2(source, destination)
            actions.append({"dataset": dataset, "source": relative, "action": "copy"})
            continue
        with source.open("r", encoding=meta["encoding"], newline="") as reader, destination.open("w", encoding="utf-8-sig", newline="") as writer:
            rows = csv.reader(reader)
            output = csv.writer(writer)
            header = next(rows)
            output.writerow([safe.get(item, item) for item in header])
            output.writerows(rows)
        actions.append({"dataset": dataset, "source": relative, "action": "rewrite_encoding_or_safe_header", "renames": safe})
    return {"adapted_input": str(work), "actions": actions}


def run_pipeline(input_dir: Path, output_dir: Path) -> dict[str, Any]:
    command = [sys.executable, "-m", "app.main", "--input-dir", str(input_dir), "--output-dir", str(output_dir)]
    result = subprocess.run(command, cwd="/app", text=True, capture_output=True, check=False)
    return {"returncode": result.returncode, "stdout": result.stdout[-2500:], "stderr": result.stderr[-2500:]}


def validate_output(output: Path) -> dict[str, Any]:
    expected = {"核算结果.csv": ["统一社会信用代码", "年份", "核算排放量(tCO2e)"], "核验结果.csv": ["统一社会信用代码", "年份", "是否异常", "异常类型", "异常原因"]}
    files = {path.name for path in output.glob("*") if path.is_file()}
    result: dict[str, Any] = {"files": sorted(files), "valid": files == set(expected)}
    key_sets: dict[str, set[tuple[str, str]]] = {}
    for name, columns in expected.items():
        path = output / name
        if not path.is_file():
            result[name] = {"exists": False}
            continue
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            fieldnames = reader.fieldnames or []
            keys = [(row.get("统一社会信用代码", ""), row.get("年份", "")) for row in reader]
        key_sets[name] = set(keys)
        result[name] = {"exists": True, "columns_match": fieldnames == columns, "rows": len(keys), "unique_keys": len(key_sets[name]), "duplicate_keys": len(keys) - len(key_sets[name])}
        result["valid"] = bool(result["valid"] and result[name]["columns_match"] and not result[name]["duplicate_keys"])
    if set(key_sets) == set(expected):
        result["key_sets_match"] = key_sets["核算结果.csv"] == key_sets["核验结果.csv"]
        result["valid"] = bool(result["valid"] and result["key_sets_match"])
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="赛场内网 Qwen3.6 输入恢复智能体（0.9.3 前置）")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--key-file", default="/secrets/internal_llm.txt")
    parser.add_argument("--audit-dir", default="/audit")
    args = parser.parse_args()
    root, output, audit, work = Path(args.input_dir), Path(args.output_dir), Path(args.audit_dir), Path("/work/adapted_input")
    audit.mkdir(parents=True, exist_ok=True)
    trace: list[dict[str, Any]] = []
    manifest = profile(root)
    settings = config(Path(args.key_file))
    state: dict[str, Any] = {"goal": "恢复赛题八输入并调用固定 0.9.3 主链", "profile": manifest, "constraints": ["原始输入只读", "仅可选择已有 CSV", "不得虚构数据", "最终输出只保留两张提交 CSV"]}
    try:
        decision = ask_llm(settings, state)
        trace.append({"decision": decision})
    except Exception as exc:
        decision = {"action": "stage_input", "arguments": {"mapping": manifest["deterministic_mapping"], "header_renames": {}}, "rationale": "LLM 不可用，使用完整的确定性高置信映射"}
        trace.append({"decision": decision, "llm_fallback": str(exc)})
    if decision.get("action") != "stage_input":
        final = {"status": "escalate", "reason": "大模型未选择允许的 stage_input 动作，未执行任何数据修改。", "decision": decision}
        (audit / "recovery_trace.json").write_text(json.dumps({"final": final, "trace": trace, "profile": manifest}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(final, ensure_ascii=False)); raise SystemExit(2)
    mapping = decision.get("arguments", {}).get("mapping", manifest["deterministic_mapping"])
    renames = decision.get("arguments", {}).get("header_renames", {})
    try:
        staged = stage(root, work, mapping, renames, manifest["csv_files"])
        trace.append({"tool": "stage_input", "result": staged})
    except Exception as exc:
        final = {"status": "escalate", "reason": f"无法安全建立八表映射：{exc}"}
        (audit / "recovery_trace.json").write_text(json.dumps({"final": final, "trace": trace, "profile": manifest}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(final, ensure_ascii=False)); raise SystemExit(2)
    run = run_pipeline(work, output)
    trace.append({"tool": "run_pipeline", "result": run})
    if run["returncode"] != 0:
        final = {"status": "escalate", "reason": "0.9.3 主链仍未运行成功；为避免错误修复，未再猜测修改数据。", "pipeline": run}
        code = 2
    else:
        checked = validate_output(output)
        trace.append({"tool": "validate_output", "result": checked})
        final, code = ({"status": "succeeded", "validation": checked}, 0) if checked["valid"] else ({"status": "escalate", "reason": "主链完成但提交物校验未通过", "validation": checked}, 2)
    (audit / "recovery_trace.json").write_text(json.dumps({"final": final, "trace": trace, "profile": manifest, "llm_endpoint": settings["base"], "llm_model": settings["model"]}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(final, ensure_ascii=False)); raise SystemExit(code)


if __name__ == "__main__":
    main()
