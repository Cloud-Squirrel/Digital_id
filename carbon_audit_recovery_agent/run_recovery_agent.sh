#!/usr/bin/env bash
# 用法：bash run_recovery_agent.sh <输入目录> <结果目录> <审计目录>
# 例：bash run_recovery_agent.sh /mnt/data/sjysx /home/ubuntu/carbon/output /home/ubuntu/carbon/audit
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
INPUT_DIR="${1:?请提供组委会输入目录}"
OUTPUT_DIR="${2:?请提供结果输出目录}"
AUDIT_DIR="${3:?请提供审计输出目录}"
KEY_FILE="$SCRIPT_DIR/internal_llm.txt"
IMAGE="${RECOVERY_IMAGE:-carbon-audit-recovery-agent:0.1}"

if [[ ! -f "$KEY_FILE" ]]; then
  echo "未找到配置文件：$KEY_FILE" >&2
  exit 2
fi
if ! grep -qE '^LLM_API_KEY=.+$' "$KEY_FILE"; then
  echo "提示：internal_llm.txt 未填写 Key；将仅在八表可唯一识别时使用离线确定性回退。" >&2
fi

mkdir -p "$OUTPUT_DIR" "$AUDIT_DIR"
docker run --rm --network bridge \
  -v "$INPUT_DIR:/input:ro" \
  -v "$OUTPUT_DIR:/output" \
  -v "$AUDIT_DIR:/audit" \
  -v "$KEY_FILE:/secrets/internal_llm.txt:ro" \
  "$IMAGE"
