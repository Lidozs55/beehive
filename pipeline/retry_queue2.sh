#!/usr/bin/env bash
# v2 队列：拆分小输出批次 + claude 评委，串行重试。
set -u
cd "$(dirname "$0")/.."
TOTAL_MIN="${1:-60}"
DEADLINE=$(( $(date +%s) + TOTAL_MIN*60 ))

send() { # tag prompt maxtok
  local tag="$1" pf="$2" mtok="$3"
  if [ -n "$(ls pipeline/runs/ask-${tag}-*/response.md 2>/dev/null)" ]; then echo "[$tag] 已完成"; return 0; fi
  echo "[$(date +%H:%M:%S)] 发送 $tag …"
  python -X utf8 pipeline/ask.py --tag "$tag" --prompt-file "$pf" --max-tokens "$mtok" --timeout 200 2>&1 | tail -1
}

while (( $(date +%s) < DEADLINE )); do
  send B3a pipeline/runs/critique-batches/B3a.md 1600
  send B3b pipeline/runs/critique-batches/B3b.md 1600
  send B4a pipeline/runs/critique-batches/B4a.md 1700
  send B4b pipeline/runs/critique-batches/B4b.md 1800
  send judge-C1 pipeline/eval/claude-judge-prompt.md 2000
  send judge-C2 pipeline/eval/claude-judge-prompt-v2.md 2000
  left=$(ls pipeline/runs/ask-B3a-*/response.md pipeline/runs/ask-B3b-*/response.md pipeline/runs/ask-B4a-*/response.md pipeline/runs/ask-B4b-*/response.md pipeline/runs/ask-judge-C1-*/response.md pipeline/runs/ask-judge-C2-*/response.md 2>/dev/null | wc -l)
  [ "$left" -eq 6 ] && echo "六项全部完成" && exit 0
  echo "…完成 $left/6，歇 100s"
  sleep 100
done
echo "到时限，未全完成"
exit 1
