#!/usr/bin/env bash
# 顺序重试编排：站点降级期逐项补发，直到全部成功或超总时限。
# 用法: bash pipeline/retry_queue.sh <总分钟数>
set -u
cd "$(dirname "$0")/.."
TOTAL_MIN="${1:-45}"
DEADLINE=$(( $(date +%s) + TOTAL_MIN*60 ))

declare -A TAGS
TAGS[half2]="ask.*P146-half2r.*response.md|pipeline/eval/split-promptB.md|pipeline/eval/split-ctxB-lite.md|2500"
TAGS[B3]="ask.*critique-B3.*response.md|pipeline/runs/critique-batches/B3-slim2.md||4500"
TAGS[B4]="ask.*critique-B4.*response.md|pipeline/runs/critique-batches/B4-prompt.md||4500"

order=(half2 B3 B4)
while (( $(date +%s) < DEADLINE )); do
  pending=0
  for k in "${order[@]}"; do
    IFS='|' read -r glob pf extra mtok <<< "${TAGS[$k]}"
    ctx=""
    if [ "$k" = "half2" ]; then ctx="--context $extra"; fi
    if ls -d pipeline/runs/${glob} >/dev/null 2>&1 && [ -n "$(ls pipeline/runs/${glob}/response.md 2>/dev/null)" ]; then
      echo "[$k] 已完成，跳过"; continue
    fi
    pending=$((pending+1))
    echo "[$(date +%H:%M:%S)] 发送 $k …"
    if [ "$k" = "half2" ]; then
      python -X utf8 pipeline/ask.py --tag P146-half2r --context "$extra" --prompt-file "$pf" --max-tokens "$mtok" --timeout 240 2>&1 | tail -1
    else
      python -X utf8 pipeline/ask.py --tag "critique-$k" --prompt-file "$pf" --max-tokens "$mtok" --timeout 240 2>&1 | tail -1
    fi
    # 每轮之间歇 90 秒，别锤共享限流
    sleep 90
  done
  [ "$pending" -eq 0 ] && echo "全部完成" && exit 0
  echo "…本轮尚余 $pending 项，120s 后再试"
  sleep 120
done
echo "达到总时限，仍有未完成项"
exit 1
