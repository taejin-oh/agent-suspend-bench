#!/usr/bin/env bash
# 평가 전 확인: 부하 실험을 시작하기 전에 확인하기로 한 것을 하나씩 실행하고 기록한다.
# 절차와 결과 읽는 법은 docs/handoff/precheck.md.
# 사용: scripts/precheck.sh status   진행 상태와 다음에 할 일(NEXT). 무엇을 할지 모르면 이것부터
#       scripts/precheck.sh host     서버 환경 조사. 읽기만 한다. 1분
#       scripts/precheck.sh ssd      snapshot 을 두는 장치의 순차 쓰기, 순차 읽기, 읽기·쓰기 동시 성능. 약 5분. scripts/bg.sh start 로 돌린다
#       scripts/precheck.sh report   results/<HOST_LABEL>/PRECHECK.md 를 만든다
source "$(dirname "$0")/env.sh"
NODE="${KIND_CLUSTER_NAME:-kind}-control-plane"; X="$RESULTS/precheck"; mkdir -p "$X"
K() { kubectl --context "$KCTX" "$@"; }

# 판정에 쓰는 계획값. 서버에 맞게 site.env 에서 바꾼다 (site.env.example 참고)
: "${PRECHECK_WORKER_MEM_GIB:=512}"      # Worker 메모리 한도의 합계로 쓰려는 값 (GiB)
: "${PRECHECK_SLOTS:=255}"               # 동시에 실행해 둘 Agent 수 (자리 수)
: "${PRECHECK_ACTOR_CPU_MILLI:=500}"     # Agent 하나의 CPU 예약 (밀리코어)
: "${EVAL_SSD_DEV:=}"                    # snapshot 을 두기로 한 장치 이름 (예: nvme0n1). 비워 두면 판정하지 않고 기록만 한다
: "${PRECHECK_SSD_STREAMS:=1 4 16}"      # ssd 측정의 줄기 수
: "${PRECHECK_SSD_FILE_GIB:=4}"          # ssd 측정에서 줄기 하나가 쓰는 파일 크기 (GiB)
: "${PRECHECK_SSD_WINDOW_S:=15}"         # ssd 측정에서 한 조건을 재는 시간 (초)

node_src() { docker exec "$NODE" df -P "$1" 2>/dev/null | awk 'NR==2{print $1}'; }
# 장치 경로(/dev/nvme0n1p1, /dev/mapper/...)가 올라가 있는 디스크 이름들. 알 수 없으면 경로의 마지막 이름을 그대로 돌려준다
disks_of() {
  [ -n "$1" ] || return 0
  local s d; s="$(readlink -f "$1" 2>/dev/null || echo "$1")"
  d="$(lsblk -snlo NAME,TYPE "$s" 2>/dev/null | awk '$2=="disk"{print $1}' | sort -u | paste -sd, -)"
  echo "${d:-$(basename "$s")}"
}

cmd_host() {
  local out="$X/host.txt" cpus mem snap_src snap_disk pvs obj_disk="" pg_disk="" commit args need
  cpus="$(nproc 2>/dev/null || getconf _NPROCESSORS_ONLN 2>/dev/null)"
  mem="$(awk '/MemTotal/{printf "%.0f", $2/1048576}' /proc/meminfo 2>/dev/null)"
  snap_src="$(node_src /var/lib/ate)"; snap_disk="$(disks_of "$snap_src")"
  commit="$(git -C "$SUBSTRATE_DIR" rev-parse HEAD 2>/dev/null)"
  args="$(K get ds atelet -n ate-system -o jsonpath='{.spec.template.spec.containers[0].args}' 2>/dev/null)"
  pvs="$(K get pv -o jsonpath='{range .items[*]}{.spec.claimRef.namespace}/{.spec.claimRef.name}={.spec.hostPath.path}{.spec.local.path}{"\n"}{end}' 2>/dev/null)"
  {
    echo "date=$(date -u +%FT%TZ)"
    echo "cpu_logical=$cpus"
    echo "cpu_detail: $(lscpu 2>/dev/null | awk -F: '/^(Model name|Socket\(s\)|Core\(s\) per socket|Thread\(s\) per core)/{gsub(/^ +/,"",$2); printf "%s=%s; ", $1, $2}')"
    echo "mem_total_gib=$mem mem_available_gib=$(awk '/MemAvailable/{printf "%.0f", $2/1048576}' /proc/meminfo 2>/dev/null)"
    echo "kernel=$(uname -r) os=$( (. /etc/os-release 2>/dev/null; echo "$PRETTY_NAME") )"
    echo "loadavg=$(cut -d' ' -f1-3 /proc/loadavg 2>/dev/null)"
    echo "docker_root=$(docker info -f '{{.DockerRootDir}}' 2>/dev/null)"
    lsblk -e 7,43 -o NAME,TYPE,SIZE,ROTA,MODEL,SERIAL,FSTYPE,MOUNTPOINT 2>/dev/null | sed 's/^/blk: /'
    echo "snapshot_dir_source=$snap_src $(docker exec "$NODE" df -PT /var/lib/ate 2>/dev/null | awk 'NR==2{print "fstype="$2" size_gib="int($3/1048576)" free_gib="int($5/1048576)}')"
    echo "snapshot_disk=$snap_disk"
    local line claim path src disk
    while IFS= read -r line; do
      [ -n "$line" ] || continue
      claim="${line%%=*}"; path="${line#*=}"; src="$(node_src "$path")"; disk="$(disks_of "$src")"
      echo "pv: claim=$claim path=$path source=$src disk=$disk"
      case "$claim" in
        *rustfs*|*minio*|*objstore*|*object*) obj_disk="$disk";;
        *postgres*|*pgdata*) pg_disk="$disk";;
      esac
    done <<< "$pvs"
    echo "objstore_disk=$obj_disk"
    echo "postgres_disk=$pg_disk"
    echo "host_tools: $(for t in fio aws mc s5cmd; do command -v $t >/dev/null 2>&1 && printf '%s=yes ' $t || printf '%s=no ' $t; done)"
    echo "substrate_commit=${commit:0:8} expected=${SUBSTRATE_COMMIT:0:8}"
    echo "atelet_args=$args"
    echo "workers: $(kubectl ate --context "$KCTX" get workers 2>/dev/null | grep -v '^Warning' | tr '\n' ';')"
    # 판정. PASS = 계획과 맞다, CHECK = 계획과 다르다(사용자에게 보고), UNKNOWN = 알아내지 못했다
    need=$(( (PRECHECK_SLOTS * PRECHECK_ACTOR_CPU_MILLI + 999) / 1000 ))
    if [ -z "$cpus" ]; then echo "CPU=UNKNOWN"; elif [ "$cpus" -ge "$need" ]; then echo "CPU=PASS  논리 코어 ${cpus}개, 필요 ${need}개 (자리 ${PRECHECK_SLOTS}개 x ${PRECHECK_ACTOR_CPU_MILLI}m)"
    else echo "CPU=CHECK  논리 코어 ${cpus}개, 필요 ${need}개 (자리 ${PRECHECK_SLOTS}개 x ${PRECHECK_ACTOR_CPU_MILLI}m)"; fi
    if [ -z "$mem" ]; then echo "MEM=UNKNOWN"; elif [ "$mem" -ge "$PRECHECK_WORKER_MEM_GIB" ]; then echo "MEM=PASS  전체 $mem GiB, Worker 합계로 쓰려는 값 $PRECHECK_WORKER_MEM_GIB GiB"
    else echo "MEM=CHECK  전체 $mem GiB, Worker 합계로 쓰려는 값 $PRECHECK_WORKER_MEM_GIB GiB"; fi
    if [ -z "$snap_disk" ]; then echo "SNAPSHOT_DISK=UNKNOWN  snapshot 폴더의 장치를 알아내지 못했다"
    elif [ -z "$EVAL_SSD_DEV" ]; then echo "SNAPSHOT_DISK=UNSET  snapshot 폴더의 장치는 $snap_disk. site.env 에 EVAL_SSD_DEV 가 없어 판정하지 않았다"
    elif [ "$snap_disk" = "$EVAL_SSD_DEV" ]; then echo "SNAPSHOT_DISK=PASS  snapshot 폴더의 장치 $snap_disk = EVAL_SSD_DEV"
    else echo "SNAPSHOT_DISK=CHECK  snapshot 폴더의 장치 $snap_disk, EVAL_SSD_DEV 는 $EVAL_SSD_DEV"; fi
    if [ -z "$obj_disk" ] || [ -z "$snap_disk" ]; then echo "OBJSTORE_SEPARATE=UNKNOWN  object storage 의 저장 위치를 알아내지 못했다"
    elif [ "$obj_disk" = "$snap_disk" ]; then echo "OBJSTORE_SEPARATE=CHECK  object storage($obj_disk)가 snapshot 폴더($snap_disk)와 같은 장치에 있다"
    else echo "OBJSTORE_SEPARATE=PASS  object storage $obj_disk, snapshot 폴더 $snap_disk"; fi
    if [ -z "$pg_disk" ] || [ -z "$snap_disk" ]; then echo "POSTGRES_SEPARATE=UNKNOWN  PostgreSQL 의 저장 위치를 알아내지 못했다"
    elif [ "$pg_disk" = "$snap_disk" ] || [ "$pg_disk" = "$obj_disk" ]; then echo "POSTGRES_SEPARATE=CHECK  PostgreSQL($pg_disk)이 snapshot 폴더($snap_disk) 또는 object storage($obj_disk)와 같은 장치에 있다"
    else echo "POSTGRES_SEPARATE=PASS  PostgreSQL $pg_disk"; fi
    if [ -z "$commit" ]; then echo "SUBSTRATE_COMMIT=UNKNOWN"; elif [ "$commit" = "$SUBSTRATE_COMMIT" ]; then echo "SUBSTRATE_COMMIT=PASS  ${commit:0:8}"
    else echo "SUBSTRATE_COMMIT=CHECK  ${commit:0:8}, 기대한 값 ${SUBSTRATE_COMMIT:0:8}"; fi
    if [ -z "$args" ]; then echo "ATELET_DEFAULT=UNKNOWN  atelet 의 실행 옵션을 읽지 못했다"
    elif printf '%s' "$args" | grep -q -e '--snapshot-upload-' -e '--snapshot-detach-'; then echo "ATELET_DEFAULT=CHECK  upload 또는 로컬 사본 삭제 옵션이 기본값에서 바뀌어 있다. scripts/exp0.sh restore 를 실행한 뒤 다시 본다"
    else echo "ATELET_DEFAULT=PASS  upload 와 로컬 사본 삭제 옵션이 기본값이다"; fi
  } > "$out" 2>&1
  cat "$out"
}

cmd_ssd() {
  local out="$X/ssd.txt" maxn=0 n free need
  [ -f "$X/host.txt" ] || { echo "먼저 scripts/precheck.sh host 를 실행한다"; exit 1; }
  for n in $PRECHECK_SSD_STREAMS; do [ "$n" -gt "$maxn" ] && maxn="$n"; done
  free="$(docker exec "$NODE" df -P /var/lib/ate 2>/dev/null | awk 'NR==2{print int($4/1048576)}')"
  need=$(( 2 * maxn * PRECHECK_SSD_FILE_GIB + 10 ))
  [ -n "$free" ] || { echo "STOP: kind 노드($NODE)의 /var/lib/ate 빈 공간을 읽지 못했다"; exit 2; }
  [ "$free" -ge "$need" ] || { echo "STOP: /var/lib/ate 의 빈 공간이 모자란다. 빈 공간 $free GiB, 필요 $need GiB"; exit 2; }
  # 중간에 끊겨도 노드 안에 측정 프로세스와 임시 파일이 남지 않게 한다
  trap 'docker exec "$NODE" sh -c "pkill -f precheck-ssd-[i]nner; sleep 1; pkill -f precheck-[p]robe; rm -rf /var/lib/ate/precheck-probe" >/dev/null 2>&1' EXIT
  { echo "date=$(date -u +%FT%TZ)"
    echo "method=dd 여러 줄기, 1 MiB 단위, page cache 를 거치지 않음(direct), 무작위 값 256 MiB 를 되풀이해 채운 데이터, 장치의 읽기·쓰기량은 /proc/diskstats 로 ${PRECHECK_SSD_WINDOW_S}초 동안 잼"
    echo "streams=$PRECHECK_SSD_STREAMS file_gib=$PRECHECK_SSD_FILE_GIB window_s=$PRECHECK_SSD_WINDOW_S free_gib=$free"
    docker exec -i "$NODE" bash -s -- precheck-ssd-inner "$PRECHECK_SSD_FILE_GIB" "$PRECHECK_SSD_WINDOW_S" $PRECHECK_SSD_STREAMS <<'INNER'
set -m    # 백그라운드 작업마다 프로세스 그룹을 따로 만든다. 끝낼 때 그룹째로 끝내기 위해서다
SZ="$2"; WIN="$3"; shift 3; P=/var/lib/ate/precheck-probe; PIDS=""   # $1 은 이 측정의 프로세스를 찾기 위한 표시다
DEV="$(basename "$(readlink -f "$(df -P /var/lib/ate | awk 'NR==2{print $1}')")")"
grep -q " $DEV " /proc/diskstats || { echo "SSD=STOP  /proc/diskstats 에 장치 $DEV 가 없다"; exit 3; }
echo "device=$DEV"
stop_all() { local p; for p in $PIDS; do kill -TERM -- "-$p" 2>/dev/null; done; wait 2>/dev/null; PIDS=""; }
trap 'stop_all; rm -rf "$P"' EXIT
rm -rf "$P"; mkdir -p "$P"
sectors() { awk -v d="$DEV" '$3==d{print $6, $10}' /proc/diskstats; }   # 읽은 섹터 수, 쓴 섹터 수 (섹터 = 512 바이트)
# 파일 하나를 seed(무작위 값 256 MiB)를 되풀이해 채운다. 0으로 채우면 가상 디스크나 일부 장치에서 값이 실제보다 크게 나온다
fill() { local k; for k in $(seq 0 $((SZ*4-1))); do dd if="$P/seed" of="$1" bs=1M seek=$((k*256)) oflag=direct conv=notrunc status=none || return 1; done; }
writer() { ( while :; do fill "$P/w.$1" || exit; done ) & PIDS="$PIDS $!"; }
reader() { ( while :; do dd if="$P/r.$1" of=/dev/null bs=1M iflag=direct status=none || exit; done ) & PIDS="$PIDS $!"; }
phase() {   # $1 = write|read|mixed, $2 = 줄기 수 (mixed 는 쓰기 $2줄기와 읽기 $2줄기를 함께)
  local i a b
  for i in $(seq "$2"); do
    case "$1" in write) writer "$i";; read) reader "$i";; mixed) writer "$i"; reader "$i";; esac
  done
  sleep 3; a="$(sectors)"; sleep "$WIN"; b="$(sectors)"; stop_all
  echo "$a $b" | awk -v p="$1" -v n="$2" -v w="$WIN" '{printf "phase=%s streams=%s write_gib_s=%.2f read_gib_s=%.2f\n", p, n, ($4-$2)*512/w/1073741824, ($3-$1)*512/w/1073741824}'
  sleep 2
}
MAXN=0; for n in "$@"; do [ "$n" -gt "$MAXN" ] && MAXN="$n"; done
dd if=/dev/urandom of="$P/seed" bs=1M count=256 status=none || { echo "SSD=STOP  seed 파일을 만들지 못했다"; exit 3; }
for i in $(seq "$MAXN"); do fill "$P/r.$i" & done; wait   # 읽기에 쓸 파일을 먼저 만든다
sync; sleep 2
for n in "$@"; do phase write "$n"; phase read "$n"; phase mixed "$n"; done
echo "SSD=DONE"
INNER
  } > "$out" 2>&1
  cat "$out"
  grep -q '^SSD=DONE' "$out" || { echo "STOP: ssd 측정이 끝까지 가지 못했다. $out 을 사용자에게 보고한다"; exit 2; }
}

cmd_status() {
  local next="" e0 e0next
  echo "평가 전 확인 진행 상태  (결과 폴더: $RESULTS)"
  if [ -f "$X/host.txt" ]; then echo "  host       끝남  (CHECK $(grep -c '^[A-Z_]*=CHECK' "$X/host.txt")건, UNKNOWN $(grep -c '^[A-Z_]*=UN' "$X/host.txt")건)"; else echo "  host       안 함"; next="scripts/precheck.sh host"; fi
  if grep -q '^SSD=DONE' "$X/ssd.txt" 2>/dev/null; then echo "  ssd        끝남"
  elif [ -f "$X/ssd.txt" ]; then echo "  ssd        끝까지 가지 못함"; [ -n "$next" ] || next="STOP  ssd 측정이 끝까지 가지 못했다. $X/ssd.txt 를 사용자에게 보고한다"
  else echo "  ssd        안 함"; [ -n "$next" ] || next="scripts/bg.sh start precheck_ssd scripts/precheck.sh ssd    (그다음 scripts/bg.sh wait 를 BG=DONE 이 나올 때까지 반복)"; fi
  e0="$("$ROOT/scripts/exp0.sh" status 2>&1)"; e0next="$(printf '%s\n' "$e0" | sed -n 's/^NEXT: //p')"
  printf '%s\n' "$e0" | grep -E '^  ' | sed 's/^  /  exp0: /'
  if [ -z "$next" ]; then
    case "$e0next" in
      끝*) if [ -f "$RESULTS/PRECHECK.md" ] && [ "$RESULTS/PRECHECK.md" -nt "$RESULTS/EXP0.md" ]; then next="끝. $RESULTS/PRECHECK.md 를 사용자에게 보고한다"; else next="scripts/precheck.sh report"; fi;;
      *) next="$e0next";;
    esac
  fi
  echo "NEXT: $next"
}

case "${1:-status}" in
  status) cmd_status;;
  host) cmd_host;;
  ssd) cmd_ssd;;
  report) python3 "$ROOT/scripts/precheck_report.py" "$RESULTS";;
  *) sed -n '2,8p' "$0";;
esac
