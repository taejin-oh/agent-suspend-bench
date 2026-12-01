#!/usr/bin/env bash
# 기준 측정(실험 0): Agent 한 개를 겹치는 작업 없이 재우고 깨워, 부하가 없을 때의 시간과 크기를 잰다.
# 절차와 결과 읽는 법은 docs/handoff/exp0-baseline.md.
# 사용: scripts/exp0.sh status          진행 상태와 다음에 할 일(NEXT). 무엇을 할지 모르면 이것부터
#       scripts/exp0.sh env             환경 확인 (도구, 저장 위치, page cache 비우기 시험, 장치 순차 성능). 2~3분
#       scripts/exp0.sh run <실행이름>   실행 하나. 오래 걸리므로 scripts/bg.sh start 로 돌린다
#       scripts/exp0.sh report          results/<HOST_LABEL>/EXP0.md 를 만든다
#       scripts/exp0.sh restore         atelet 설정을 처음 값으로 되돌린다 (E0_remote 가 중간에 끊겼을 때)
source "$(dirname "$0")/env.sh"
NODE="${KIND_CLUSTER_NAME:-kind}-control-plane"; RUNS="$RESULTS/runs"; X="$RESULTS/exp0"; mkdir -p "$X"
K() { kubectl --context "$KCTX" "$@"; }
SNAPGLOB='/var/lib/ate/snapshots/*/local-checkpoint/*/*'

# 실행이름|대본|자는 시간 배율(자는 시간 = 10초 x 배율)|page cache(watch = 그대로 두고 기록, evict = 계속 비움)|atelet(default 또는 "업로드지연,사본버림지연")|Worker 메모리(- = 제한 없음)|실행 시간(초)|기대하는 읽는 곳|복원 설정(default = Substrate 기본, nobg = -background 를 뺌)
PLAN="
E0_cache|exp0-read|2|watch|default|-|900|cache|default
E0_ssd|exp0-read|3|evict|default|-|1200|ssd|default
E0_cache_nobg|exp0-read|2|watch|default|-|900|cache|nobg
E0_ssd_nobg|exp0-read|3|evict|default|-|1200|ssd|nobg
E0_remote|exp0-read|9|watch|5s,20s|-|2400|remote|default
E0_v2_idle|exp0-idle|3|evict|default|-|700|ssd|default
E0_v2_fill|exp0-fill|3|evict|default|-|700|ssd|default
E0_tight|exp0-read|2|watch|default|2304Mi|700|cache|default
"
PLAN="$(printf '%s\n' "$PLAN" | grep '|')"
verdict_of() { sed -n 's/^VERDICT=//p' "$RUNS/$1/case.txt" 2>/dev/null | head -1; }

set_atelet() {   # $1 = default 또는 "업로드지연,사본버림지연". 처음 값은 한 번만 저장해 두고, default 는 그 값으로 되돌린다
  local orig="$X/atelet_args_orig.json" want
  [ -s "$orig" ] || K get ds atelet -n ate-system -o jsonpath='{.spec.template.spec.containers[0].args}' > "$orig"
  [ -s "$orig" ] || { echo "atelet 의 args 를 읽지 못했다"; return 1; }
  want="$(python3 - "$orig" "$1" <<'PY'
import json, sys
args = json.load(open(sys.argv[1]))
if sys.argv[2] != "default":
    up, de = sys.argv[2].split(",")
    args = [a for a in args if not a.startswith(("--snapshot-upload-delay", "--snapshot-detach-delay"))]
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

ensure_pcache() {   # page cache 를 세고 비우는 작은 도구(scripts/pcache)를 만들어 kind 노드에 넣는다. 노드 이미지에 fincore 가 없어서 쓴다
  local arch bin; arch="$(uname -m | sed 's/x86_64/amd64/;s/aarch64/arm64/')"; bin="$ROOT/bin/pcache-linux-$arch"
  [ -x "$bin" ] || ( cd "$ROOT/scripts/pcache" && CGO_ENABLED=0 GOOS=linux GOARCH="$arch" GO111MODULE=off go build -o "$bin" . ) || return 1
  docker exec "$NODE" test -x /usr/local/bin/pcache 2>/dev/null || docker cp "$bin" "$NODE:/usr/local/bin/pcache"
}
cache_loop() {   # $1 = evict|watch, $2 = 출력 파일. 2초마다 snapshot 파일이 page cache 에 남은 양과 전체 크기(바이트)를 적는다. evict 는 매번 비운 뒤 센다
  docker exec "$NODE" pcache loop "$1" "$SNAPGLOB" > "$2" 2>&1 &
  echo $! > "$X/.pid_cache"
}
cache_stop() {
  [ -f "$X/.pid_cache" ] && kill "$(cat "$X/.pid_cache")" 2>/dev/null; rm -f "$X/.pid_cache"
  docker exec "$NODE" sh -c 'pkill -x pcache 2>/dev/null; true'
}

set_restore() {   # $1 = default|nobg. 벤치마크 Worker 안의 복원 설정 파일에서 -background 를 빼거나(nobg) 처음 내용으로 되돌린다(default).
  # Worker 는 이 파일이 바뀌면 다시 읽는다. 쓰는 순간 Worker 로그에 "Failed to reload ... EOF" 가 한 번 나올 수 있고, 바로 뒤에 "Reloaded flags configuration" 이 나온다.
  local orig="$X/internal_flags_orig.json"
  docker exec -i -e MODE="$1" "$NODE" sh -c '
    cat > /tmp/exp0_flags_orig.json
    n=0
    for p in $(pgrep -f /ko-app/ateworker-gvisor); do
      tr "\0" "\n" < /proc/$p/environ 2>/dev/null | grep -qx "POD_NAMESPACE=benchmark-workloads" || continue
      d=$(tr "\0" "\n" < /proc/$p/environ | sed -n "s/^KO_DATA_PATH=//p"); f=/proc/$p/root$d/internal_flags.json
      [ -f "$f" ] || continue
      if [ "$MODE" = nobg ]; then
        grep -v "\"-background\"," "$f" > /tmp/exp0_flags.json && cat /tmp/exp0_flags.json > "$f"
        grep -q "\"-background\"" "$f" && { echo "still_has_background pid=$p"; exit 1; }
      elif ! grep -q "\"-background\"" "$f"; then
        [ -s /tmp/exp0_flags_orig.json ] || { echo "no_original_to_restore pid=$p"; exit 1; }
        cat /tmp/exp0_flags_orig.json > "$f"
      fi
      n=$((n+1))
    done
    echo "restore_mode=$MODE workers=$n"; [ "$n" -gt 0 ]' < "$( [ -s "$orig" ] && echo "$orig" || echo /dev/null )"
}
save_restore_orig() {   # 처음 내용을 한 번 저장해 둔다 (-background 가 들어 있는 것만)
  local orig="$X/internal_flags_orig.json"; [ -s "$orig" ] && return 0
  docker exec "$NODE" sh -c '
    for p in $(pgrep -f /ko-app/ateworker-gvisor); do
      d=$(tr "\0" "\n" < /proc/$p/environ 2>/dev/null | sed -n "s/^KO_DATA_PATH=//p"); f=/proc/$p/root$d/internal_flags.json
      [ -f "$f" ] && grep -q "\"-background\"" "$f" && { cat "$f"; exit 0; }
    done; exit 1' > "$orig.tmp" 2>/dev/null && mv "$orig.tmp" "$orig" || { rm -f "$orig.tmp"; return 1; }
}

cmd_env() {
  local out="$X/env.txt" P=/var/lib/ate/exp0-probe
  ensure_pcache || { echo "STOP: pcache 도구를 만들거나 노드에 넣지 못했다"; exit 2; }
  { echo "date=$(date -u +%FT%TZ)"
    echo "host_cpus=$(nproc 2>/dev/null) host_mem_gib=$(awk '/MemTotal/{printf "%.0f", $2/1048576}' /proc/meminfo 2>/dev/null) kernel=$(uname -r)"
    echo "substrate_commit=$(git -C "$SUBSTRATE_DIR" rev-parse --short HEAD 2>/dev/null)"
    echo "docker_root=$(docker info -f '{{.DockerRootDir}}' 2>/dev/null)"
    echo "docker_root_device=$(df -P "$(docker info -f '{{.DockerRootDir}}' 2>/dev/null)" 2>/dev/null | awk 'NR==2{print $1" size_gib="int($2/1048576)" free_gib="int($4/1048576)}')"
    echo "node_snapshot_dir_device=$(docker exec "$NODE" df -P /var/lib/ate 2>/dev/null | awk 'NR==2{print $1" free_gib="int($4/1048576)}')"
    echo "block_devices: $(lsblk -dno NAME,SIZE,MODEL 2>/dev/null | tr '\n' ';')"
    echo "host_tools: $(for t in fio aws mc s5cmd; do command -v $t >/dev/null 2>&1 && printf '%s=yes ' $t || printf '%s=no ' $t; done)"
    echo "atelet_args=$(K get ds atelet -n ate-system -o jsonpath='{.spec.template.spec.containers[0].args}' 2>/dev/null)"
    echo "persistent_volumes: $(K get pv -o jsonpath='{range .items[*]}{.spec.claimRef.namespace}/{.spec.claimRef.name}={.spec.hostPath.path}{.spec.local.path};{end}' 2>/dev/null)"
    echo "workers: $(kubectl ate --context "$KCTX" get workers 2>/dev/null | grep -v '^Warning' | tr '\n' ';')"
    # page cache 비우기 시험: 64 MiB 파일을 쓰고, 남은 양을 보고, 비우고, 다시 본다
    echo "evict_probe: $(docker exec "$NODE" sh -c "dd if=/dev/urandom of=$P bs=1M count=64 status=none || { echo write_failed; exit; }
      set -- \$(pcache stat $P); a=\$1; set -- \$(pcache evict $P); b=\$1; echo before_bytes=\$a after_bytes=\$b" 2>&1 | tr '\n' ' ')"
    # 장치 순차 성능: 4 GiB, 1 MiB 단위, page cache 를 거치지 않음(direct), 한 줄기
    echo "seq_write_4GiB_direct: $(docker exec "$NODE" sh -c "dd if=/dev/zero of=$P bs=1M count=4096 oflag=direct conv=fsync 2>&1 | tail -1")"
    echo "seq_read_4GiB_direct: $(docker exec "$NODE" sh -c "dd if=$P of=/dev/null bs=1M iflag=direct 2>&1 | tail -1")"
    docker exec "$NODE" rm -f "$P"
  } 2>&1 | tee "$out"
  local a b
  a="$(sed -n 's/.*before_bytes=\([0-9]*\).*/\1/p' "$out")"; b="$(sed -n 's/.*after_bytes=\([0-9]*\).*/\1/p' "$out")"
  if [ -n "$a" ] && [ -n "$b" ] && [ "$a" -gt 1048576 ] && [ "$b" -lt 1048576 ]; then echo "EVICT=PASS" | tee -a "$out"
  else echo "EVICT=FAIL  (page cache 를 파일 단위로 비우지 못했다. E0_ssd, E0_v2_idle, E0_v2_fill 은 건너뛴다)" | tee -a "$out"; fi
}

cmd_run() {
  local row name script scale cache atelet wm dur expect restore out
  row="$(printf '%s\n' "$PLAN" | awk -F'|' -v n="$1" '$1==n')"
  [ -n "$row" ] || { echo "계획에 없는 실행 이름: $1"; printf '%s\n' "$PLAN" | cut -d'|' -f1; exit 1; }
  IFS='|' read -r name script scale cache atelet wm dur expect restore <<< "$row"; out="$RUNS/$name"
  [ -f "$X/env.txt" ] || { echo "먼저 scripts/exp0.sh env 를 실행한다"; exit 1; }
  if [ "$cache" = evict ] && ! grep -q '^EVICT=PASS' "$X/env.txt"; then mkdir -p "$out"; echo "VERDICT=SKIPPED" > "$out/case.txt"; echo "page cache 비우기 시험이 FAIL 이라 건너뛴다"; exit 0; fi
  if [ -d "$out" ]; then mv "$out" "$out.old$(date +%s)"; fi
  [ "$wm" = - ] && wm=""
  dur="${EXP0_DUR:-$dur}"     # 시험 삼아 짧게 돌릴 때만 쓴다. 정식 측정에서는 주지 않는다
  ensure_pcache || { echo "STOP: pcache 도구를 만들거나 노드에 넣지 못했다"; exit 2; }
  "$ROOT/scripts/cleanup_actors.sh" >/dev/null 2>&1
  set_atelet "$atelet" || { echo "STOP: atelet 설정을 바꾸지 못했다"; exit 2; }
  [ -f "$RESULTS/deployed.txt" ] && export SKIP_BUILD=1
  USER_CLASS=agentsession ACTOR_MEMORY=2Gi WORKER_COUNT=1 WORKER_MEMORY="$wm" "$ROOT/scripts/05_deploy_benchmark.sh" "$ROOT/workloads/$script.yaml" > "$X/deploy_$name.log" 2>&1 \
    || { tail -n 20 "$X/deploy_$name.log"; echo "STOP: 벤치마크 배포 실패. $X/deploy_$name.log"; exit 2; }
  mkdir -p "$out"
  save_restore_orig || echo "주의: 복원 설정의 처음 내용을 저장하지 못했다"
  set_restore "$restore" | tee "$out/restore_flags.txt"; [ "${PIPESTATUS[0]}" = 0 ] || { echo "STOP: Worker 의 복원 설정을 바꾸지 못했다"; exit 2; }
  sleep 5
  cache_loop "$cache" "$out/cache.log"
  trap 'cache_stop; set_atelet default >/dev/null 2>&1; set_restore default >/dev/null 2>&1' EXIT
  DRAIN_S=60 "$ROOT/scripts/06_run_load.sh" "$name" 1 "$dur" lifecycle_mode=async "agentsession_think_scale=$scale" > "$out/run_load.log" 2>&1
  cache_stop
  local start; start="$(sed -n 's/^start=//p' "$out/run.txt")"
  K logs -n ate-system ds/atelet -c atelet --since-time="$start" 2>/dev/null | grep '"Snapshot operation finished"' > "$out/snapops_raw.jsonl" || true
  K logs -n ate-system ds/atelet -c objectstore-plugin --since-time="$start" 2>/dev/null | grep '"Decompressed zstd download"' > "$out/downloads_raw.jsonl" || true
  docker exec "$NODE" sh -c 'du -sk /var/lib/ate/snapshots/*/local-checkpoint/* 2>/dev/null' > "$out/snap_dirs.txt" 2>&1 || true
  echo "plan=$row" >> "$out/run.txt"
  set_restore default >/dev/null 2>&1 || true
  set_atelet default || echo "주의: atelet 설정을 되돌리지 못했다. scripts/exp0.sh restore 를 실행한다"
  trap - EXIT
  python3 "$ROOT/scripts/exp0_report.py" case "$out" "$expect" "$cache"
}

cmd_status() {
  local next="" name st
  echo "기준 측정(실험 0) 진행 상태  (결과 폴더: $RESULTS)"
  if [ -f "$X/env.txt" ]; then echo "  env        끝남  ($(grep -o '^EVICT=[A-Z]*' "$X/env.txt"))"; else echo "  env        안 함"; next="scripts/exp0.sh env"; fi
  for name in $(printf '%s\n' "$PLAN" | cut -d'|' -f1); do
    st="$(verdict_of "$name")"; [ -n "$st" ] || { [ -d "$RUNS/$name" ] && st=PARTIAL || st=PENDING; }
    printf '  %-10s %s\n' "$name" "$st"
    case "$st" in
      BROKEN)  [ -n "$next" ] || next="STOP  $name 이 BROKEN 이다. $RUNS/$name/case.txt 의 notes 와 run_load.log 를 사용자에게 보고한다";;
      PENDING|PARTIAL) [ -n "$next" ] || next="scripts/bg.sh start $name scripts/exp0.sh run $name    (그다음 scripts/bg.sh wait 를 BG=DONE 이 나올 때까지 반복)";;
    esac
  done
  if [ -z "$next" ]; then [ -f "$RESULTS/EXP0.md" ] && next="끝. $RESULTS/EXP0.md 를 사용자에게 보고한다" || next="scripts/exp0.sh report"; fi
  echo "NEXT: $next"
}

case "${1:-status}" in
  status) cmd_status;;
  env) cmd_env;;
  run) cmd_run "${2:?실행 이름이 필요하다}";;
  report) python3 "$ROOT/scripts/exp0_report.py" report "$RESULTS";;
  restore) set_atelet default && echo "atelet 설정을 처음 값으로 되돌렸다";;
  *) sed -n '2,9p' "$0";;
esac
