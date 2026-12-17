#!/usr/bin/env bash
# 혼합 경로 평가: 실행 하나 안에서 resume 이 메모리(page cache), 로컬 SSD, 오브젝트 스토리지 가운데 어디서 읽혔는지를
# resume 마다 기록한다. page cache 를 채우거나 비우지 않고, 읽는 곳을 실행마다 하나로 고정하지 않는다.
# 절차와 결과 읽는 법은 docs/handoff/mix-run.md.
# 사용: scripts/mix.sh status          진행 상태와 다음에 할 일(NEXT). 무엇을 할지 모르면 이것부터
#       scripts/mix.sh plan            실행 목록과 조건
#       scripts/mix.sh run <실행이름>   실행 하나. 오래 걸리므로 scripts/bg.sh start 로 돌린다
#       scripts/mix.sh report          results/<HOST_LABEL>/MIX.md 를 만든다
#       scripts/mix.sh restore         atelet 설정을 처음 값으로 되돌린다 (실행이 중간에 끊겼을 때)
source "$(dirname "$0")/env.sh"
NODE="${KIND_CLUSTER_NAME:-kind}-control-plane"; RUNS="$RESULTS/runs"; X="$RESULTS/mix"; mkdir -p "$X"
K() { kubectl --context "$KCTX" "$@"; }
SNAPGLOB='/var/lib/ate/snapshots/*/local-checkpoint/*/*'

# 단계|실행이름|배포|전체 Agent 수|실행 중인 수|초당 교체 수|교체 시간(초)|atelet(default 또는 "upload 지연,사본 버림 지연")|등록 속도(초당)
#   D 배관 점검. 작은 Agent, upload 와 사본 버림을 앞당겨 10분 안에 세 곳이 다 나오게 한다. 측정값이 아니다
#   S 1 GiB Agent 로 같은 점검. 측정값이 아니다
#   1 교체 수를 올린다 (전체 2,000개, 실행 중 200개). Substrate 기본 설정 그대로
#   3 전체 Agent 수를 바꾼다 (초당 2회). 전체 2,000개는 E1_r2 와 같아서 따로 두지 않는다
#   교체 시간 3600초: 로컬 사본이 지워지는 시간(기본 30분)이 지나야 오브젝트 스토리지에서 읽는 resume 이 나오므로 그보다 길게 둔다
PLAN="
D|M_dry|dry|16|2|0.5|600|15s,60s|2
S|M_small|g1|40|8|0.5|900|20s,90s|2
1|E1_r05|full|2000|200|0.5|3600|default|4
1|E1_r1|full|2000|200|1|3600|default|4
1|E1_r2|full|2000|200|2|3600|default|4
1|E1_r4|full|2000|200|4|3600|default|4
1|E1_r8|full|2000|200|8|3600|default|4
3|E3_n400|full|400|200|2|3600|default|4
3|E3_n1000|full|1000|200|2|3600|default|4
3|E3_n4000|full|4000|200|2|3600|default|4
${MIX_EXTRA_PLAN:-}"
PLAN="$(printf '%s\n' "$PLAN" | grep '|')"

# 배포 종류별 값: 대본, Agent 메모리 한도, Worker 수, Worker 하나의 메모리 한도,
#   실행 중인 Agent 1개가 쓰는 메모리 어림(MiB), Agent 1개의 snapshot 이 로컬 디스크에서 차지하는 어림(MiB)
#   full 의 Worker 수와 메모리는 site.env 의 MIX_WORKER_COUNT, MIX_WORKER_MEMORY 로 바꾼다 (기본 4개 x 128Gi = 자리 약 256개)
spec() { case "$1" in
  dry)  echo "workloads/smoke-5step.yaml 512Mi 1 1536Mi 200 300";;
  g1)   echo "workloads/exp0-read.yaml 2Gi 2 10Gi 1100 1100";;
  full) echo "workloads/exp0-read.yaml 2Gi ${MIX_WORKER_COUNT:-4} ${MIX_WORKER_MEMORY:-128Gi} 1100 1100";;
  *)    echo "";; esac; }
row_of() { printf '%s\n' "$PLAN" | awk -F'|' -v n="$1" '$2==n' | head -1; }
verdict_of() { sed -n 's/^VERDICT=//p' "$RUNS/$1/mix_case.txt" 2>/dev/null | head -1; }
secs_of() {   # "20s" "5m" "1m30s" 를 초로
  python3 -c 'import re,sys; print(int(sum(float(n)*{"h":3600,"m":60,"s":1}[u] for n,u in re.findall(r"([\d.]+)(h|m|s)", sys.argv[1]))))' "$1"; }

set_atelet() {   # $1 = default 또는 "upload 지연,사본 버림 지연". 처음 값은 한 번만 저장해 두고, default 는 그 값으로 되돌린다 (scripts/exp0.sh 와 같은 방법)
  local orig="$X/atelet_args_orig.json" want
  [ -s "$orig" ] || K get ds atelet -n ate-system -o jsonpath='{.spec.template.spec.containers[0].args}' > "$orig"
  [ -s "$orig" ] || { echo "atelet 의 args 를 읽지 못했다"; return 1; }
  if grep -qE -- '--snapshot-(upload|detach)-delay' "$orig"; then
    echo "저장해 둔 atelet 의 처음 설정에 --snapshot-upload-delay 또는 --snapshot-detach-delay 가 들어 있다. 앞선 실행이 설정을 되돌리지 못한 채 끊긴 것일 수 있다."
    echo "  사용자가 의도한 설정이 아니면: scripts/exp0.sh restore 를 실행한 뒤 $orig 를 지우고 다시 실행한다."; return 1; fi
  want="$(python3 - "$orig" "$1" <<'PY'
import json, sys
args = json.load(open(sys.argv[1]))
if sys.argv[2] != "default":
    up, de = sys.argv[2].split(",")
    args += [f"--snapshot-upload-delay={up}", f"--snapshot-detach-delay={de}"]
print(json.dumps(args))
PY
)"
  [ "$(K get ds atelet -n ate-system -o jsonpath='{.spec.template.spec.containers[0].args}' | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin)))')" = "$want" ] && return 0
  echo "## atelet 설정을 바꾼다: $1"
  K patch ds atelet -n ate-system --type=json -p "[{\"op\":\"replace\",\"path\":\"/spec/template/spec/containers/0/args\",\"value\":$want}]" >/dev/null || return 1
  K rollout status ds/atelet -n ate-system --timeout=300s >/dev/null || return 1
  sleep 20
}

ensure_pcache() {   # page cache 를 세는 작은 도구(scripts/pcache)를 만들어 kind 노드에 넣는다. each 모드가 없는 예전 것이면 바꿔 넣는다
  local arch bin; arch="$(uname -m | sed 's/x86_64/amd64/;s/aarch64/arm64/')"; bin="$ROOT/bin/pcache-linux-$arch"
  if [ ! -x "$bin" ] || [ "$ROOT/scripts/pcache/main.go" -nt "$bin" ]; then
    ( cd "$ROOT/scripts/pcache" && CGO_ENABLED=0 GOOS=linux GOARCH="$arch" GO111MODULE=off go build -o "$bin" . ) || return 1; fi
  docker cp "$bin" "$NODE:/usr/local/bin/pcache" || return 1
  docker exec "$NODE" pcache 2>&1 | grep -q 'pcache each'
}

follow() {   # $1 = 출력 파일, $2 = 남길 줄의 정규식, 나머지 = kubectl logs 인자. 끊기면 마지막으로 받은 시각부터 다시 받는다 (겹친 줄은 보고서가 걸러 낸다)
  local f="$1" pat="$2"; shift 2
  ( since="$(date -u +%FT%TZ)"
    while :; do
      K logs -f --since-time="$since" "$@" 2>/dev/null | grep --line-buffered -E "$pat" >> "$f"
      sleep 2
      last="$(tail -n 1 "$f" 2>/dev/null | sed -n 's/.*"time":"\([^"]*\)".*/\1/p')"; [ -n "$last" ] && since="$last"
    done ) &
  echo $! >> "$X/.pids"
}
watch_start() {   # $1 = 실행 폴더
  : > "$X/.pids"
  follow "$1/atelet_stream.jsonl" '"(Restore|Checkpoint) timing breakdown"|"Snapshot operation (finished|canceled|failed)"' -n ate-system ds/atelet -c atelet
  follow "$1/plugin_stream.jsonl" '"(Compressed zstd upload|Decompressed zstd download)"' -n ate-system ds/atelet -c objectstore-plugin
  docker exec "$NODE" pcache each "${MIX_SWEEP_S:-10}" "$SNAPGLOB" > "$1/pcache_each.log" 2>&1 &
  echo $! >> "$X/.pids"
}
watch_stop() {
  local p; for p in $(cat "$X/.pids" 2>/dev/null); do kill "$p" 2>/dev/null; done; rm -f "$X/.pids"
  pkill -f "kubectl --context $KCTX logs -f --since-time" 2>/dev/null
  docker exec "$NODE" sh -c 'pkill -x pcache 2>/dev/null; true'
}

cmd_wait() {   # scripts/06_run_load.sh 가 부른다 (RUN_WAIT_CMD). 교체가 시작될 때까지 기다린 뒤 MIX_TURN_S 초를 더 기다린다
  local out="$1" t0 line; t0="$(date +%s)"
  while :; do
    line="$(K logs -n benchmarking -l app=locust -c boomer-worker --tail=-1 2>/dev/null | grep -m1 'turnover fill done')"
    [ -n "$line" ] && break
    if [ $(( $(date +%s) - t0 )) -gt "${MIX_REG_MAX_S:-1800}" ]; then echo "등록과 채우기가 ${MIX_REG_MAX_S:-1800}초 안에 끝나지 않았다" > "$out/NO_FILL.txt"; return 0; fi
    sleep 10
  done
  printf '%s\n' "$line" > "$out/fill_done.txt"
  sleep "${MIX_TURN_S:-600}"
}

guard() {   # 자원이 모자라면 이유를 출력하고 1 을 돌려준다. $1=실행 중인 수 $2=전체 수 $3=실행 중 1개의 메모리(MiB) $4=snapshot 1개의 디스크(MiB)
  local mem_av disk_free need_mem need_disk
  mem_av="$(docker exec "$NODE" awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)"
  disk_free="$(docker exec "$NODE" df -Pm /var/lib/ate | awk 'NR==2{print $4}')"
  need_mem=$(( $1 * $3 )); need_disk=$(( $2 * $4 + 10240 ))
  if [ $(( need_mem * 10 )) -gt $(( mem_av * 7 )) ]; then echo "메모리 부족: 필요 약 ${need_mem} MiB, 가용 ${mem_av} MiB 의 70% 초과"; return 1; fi
  if [ "$need_disk" -gt "$disk_free" ]; then echo "디스크 부족: 필요 약 ${need_disk} MiB, 여유 ${disk_free} MiB (snapshot 폴더 /var/lib/ate 기준)"; return 1; fi
  return 0; }

cmd_run() {
  local row st name sp n k r turn atelet spawn out why up de
  row="$(row_of "$1")"
  [ -n "$row" ] || { echo "계획에 없는 실행 이름: $1"; printf '%s\n' "$PLAN" | cut -d'|' -f2; exit 1; }
  IFS='|' read -r st name sp n k r turn atelet spawn <<< "$row"; out="$RUNS/$name"
  [ -n "$(spec "$sp")" ] || { echo "STOP: 계획표의 배포 종류 '$sp' 를 모른다"; exit 2; }
  set -- $(spec "$sp"); local script="$1" amem="$2" wc="$3" wm="$4" ram="$5" disk="$6"
  if [ -d "$out" ]; then mv "$out" "$out.old$(date +%s)"; fi
  mkdir -p "$out"
  if ! why="$(guard "$k" "$n" "$ram" "$disk")"; then printf 'VERDICT=SKIPPED\nnotes=%s\n' "$why" > "$out/mix_case.txt"; echo "SKIP $name: $why"; exit 0; fi
  ensure_pcache || { echo "STOP: pcache 도구를 만들거나 노드에 넣지 못했다"; exit 2; }
  "$ROOT/scripts/cleanup_actors.sh" >/dev/null 2>&1
  trap 'watch_stop; set_atelet default >/dev/null 2>&1' EXIT     # 어디서 끝나든 atelet 설정을 되돌린다
  set_atelet "$atelet" || { echo "STOP: atelet 설정을 바꾸지 못했다"; exit 2; }
  if [ "$atelet" = default ]; then up=300; de=1800; else up="$(secs_of "${atelet%,*}")"; de="$(secs_of "${atelet#*,}")"; fi
  [ -f "$RESULTS/deployed.txt" ] && export SKIP_BUILD=1
  USER_CLASS=agentsession ACTOR_MEMORY="$amem" WORKER_COUNT="$wc" WORKER_MEMORY="$wm" "$ROOT/scripts/05_deploy_benchmark.sh" "$ROOT/$script" > "$X/deploy_$name.log" 2>&1 \
    || { tail -n 20 "$X/deploy_$name.log"; echo "STOP: 벤치마크 배포 실패. $X/deploy_$name.log"; exit 2; }
  { echo "plan=$row"
    echo "spec=script=$script actor_memory=$amem worker_count=$wc worker_memory=$wm sandbox_class=${SANDBOX_CLASS:-gvisor}"
    echo "upload_delay_s=$up detach_delay_s=$de turn_s=$turn sweep_gap_s=${MIX_SWEEP_S:-10}"
    echo "atelet_args=$(K get ds atelet -n ate-system -o jsonpath='{.spec.template.spec.containers[0].args}' 2>/dev/null)"
    echo "workers: $(kubectl ate --context "$KCTX" get workers 2>/dev/null | awk '$2=="benchmark-worker"{printf "actors=%s cpu=%s mem=%s ; ",$4,$5,$6}')"
  } > "$out/mix_run.txt"
  watch_start "$out"
  local reg_max=$(( n / spawn * 4 + 900 ))
  SPAWN_RATE="$spawn" DRAIN_S=60 RUN_WAIT_CMD="$ROOT/scripts/mix.sh _wait" MIX_TURN_S="$turn" MIX_REG_MAX_S="$reg_max" \
    "$ROOT/scripts/06_run_load.sh" "$name" "$n" "$(( n / spawn + turn ))" lifecycle_mode=async "agentsession_awake=$k" "target_rps=$r" > "$out/run_load.log" 2>&1
  watch_stop
  set_atelet default || echo "주의: atelet 설정을 되돌리지 못했다. scripts/mix.sh restore 를 실행한다"
  trap - EXIT
  python3 "$ROOT/scripts/mix_report.py" case "$out"
}

show_plan() {
  printf '%-3s %-10s %-5s %6s %6s %6s %8s  %-10s %s\n' 단계 실행 배포 전체 실행중 교체/s "교체(초)" atelet "등록/s"
  printf '%s\n' "$PLAN" | while IFS='|' read -r s nm sp n k r t a sr; do printf '%-3s %-10s %-5s %6s %6s %6s %8s  %-10s %s\n' "$s" "$nm" "$sp" "$n" "$k" "$r" "$t" "$a" "$sr"; done
  echo "배포 종류: dry = $(spec dry) / g1 = $(spec g1) / full = $(spec full)"
  echo "  (대본, Agent 메모리 한도, Worker 수, Worker 메모리 한도, 실행 중 1개 메모리 어림 MiB, snapshot 1개 디스크 어림 MiB)"; }

cmd_status() {
  local next="" st name rest v gate=""
  echo "혼합 경로 평가 진행 상태  (결과 폴더: $RESULTS, sandbox: ${SANDBOX_CLASS:-gvisor})"
  while IFS='|' read -r st name rest; do
    v="$(verdict_of "$name")"; [ -n "$v" ] || { [ -d "$RUNS/$name" ] && v=PARTIAL || v=PENDING; }
    printf '  %-2s %-10s %s\n' "$st" "$name" "$v"
    [ -n "$next" ] && continue
    case "$st" in D|S) ;; *)
      if [ "${MIX_FULL:-0}" != 1 ]; then
        next="STOP  점검 실행(D, S)까지 끝났다. scripts/mix.sh report 를 실행하고 $RESULTS/MIX.md 를 사용자에게 보고한다. 큰 실행(1, 3 단계)은 사용자가 조건을 확인하고 site.env 에 'export MIX_FULL=1' 을 넣은 뒤에만 진행한다"; continue; fi;;
    esac
    case "$v" in
      BROKEN|RESOURCE) next="STOP  $name 이 $v 이다. $RUNS/$name/mix_case.txt 의 notes 와 run_load.log 의 마지막 30줄을 사용자에게 보고한다";;
      PENDING|PARTIAL) next="scripts/bg.sh start $name scripts/mix.sh run $name    (그다음 scripts/bg.sh wait 를 BG=DONE 이 나올 때까지 반복)";;
    esac
  done <<EOF
$PLAN
EOF
  [ -z "$next" ] && next="scripts/mix.sh report    (그다음 $RESULTS/MIX.md 를 사용자에게 보고한다)"
  local bg; bg="$("$ROOT/scripts/bg.sh" status | head -1)"; echo "백그라운드 작업: $bg"
  case "$bg" in BG=RUNNING*) next="scripts/bg.sh wait    (실행 중인 작업이 끝날 때까지 다른 명령으로 클러스터를 건드리지 않는다)";; esac
  echo "NEXT: $next"
}

case "${1:-status}" in
  status) cmd_status;;
  plan) show_plan;;
  run) cmd_run "${2:?실행 이름이 필요하다}";;
  report) python3 "$ROOT/scripts/mix_report.py" report "$RESULTS" $(printf '%s\n' "$PLAN" | cut -d'|' -f2);;
  restore) set_atelet default && echo "atelet 설정을 처음 값으로 되돌렸다";;
  _wait) cmd_wait "${2:?}";;
  *) sed -n '2,10p' "$0";;
esac
