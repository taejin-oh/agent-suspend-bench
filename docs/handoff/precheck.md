# 평가 전 확인 핸드오프

이 문서는 서버에서 "평가 전 확인"을 진행하는 에이전트를 위한 작업 지시서입니다. 이 문서와 저장소만 보고 진행할 수 있게 썼습니다.

- 앞선 서버 검증(`docs/handoff/HANDOFF.md`)의 준비 단계 0~4가 끝나 있어야 합니다. `scripts/stage.sh status`에서 준비 단계가 모두 `[done]`인지 먼저 확인합니다.
- `HANDOFF.md` 2절의 규칙은 여기서도 그대로 지킵니다.
- 이 문서는 기준 측정 지시서(`docs/handoff/exp0-baseline.md`)를 포함합니다. 기준 측정을 이미 시작했거나 끝냈어도 이 문서의 순서대로 진행하면 됩니다. 끝난 것은 건너뜁니다.
- 낱말: suspend는 Agent를 멈추고 메모리 내용을 snapshot으로 저장하는 것, resume은 snapshot에서 되살리는 것입니다. `exp0-baseline.md`의 "재우기", "깨우기"와 같은 뜻입니다.

## 1. 무슨 작업인가

**알고 싶은 것.** Agent 여러 개로 부하를 거는 실험을 시작하기 전에, 그 실험의 전제가 이 서버에서 맞는지 하나씩 확인합니다. 확인 없이 부하 실험을 하면 결과가 나와도 원인을 가를 수 없습니다.

**확인 항목 24개.** 세 단계로 나뉩니다. 번호는 결과 파일 `PRECHECK.md`의 번호와 같습니다.

### 1단계: 서버 환경 (`scripts/precheck.sh host`, 1분, 읽기만 함)

| 번호 | 확인하는 것 | 왜 확인하는가 |
|---|---|---|
| H1 | CPU 논리 코어 수가 계획한 자리 수에 모자라지 않는가 | 코어가 모자라면 storage보다 CPU가 먼저 막힌다 |
| H2 | 메모리가 Worker 합계로 쓰려는 값보다 큰가 | 계획한 수의 Agent를 동시에 실행해 둘 수 있는지 |
| H3 | snapshot 폴더가 평가하려는 장치 위에 있는가 | 다른 디스크 위에 있으면 잰 값이 그 장치의 값이 아니다 |
| H4 | object storage가 snapshot 폴더와 다른 장치에 있는가 | 같은 장치면 로컬 snapshot의 I/O와 upload·download의 I/O를 가를 수 없다 |
| H5 | PostgreSQL이 snapshot 폴더, object storage와 다른 장치에 있는가 | 같은 장치면 storage 부하가 Substrate의 관리 동작까지 늦춘다 |
| H6 | Substrate 소스가 고정한 커밋인가 | 버전이 다르면 앞선 결과와 비교할 수 없다 |
| H7 | upload와 로컬 사본 삭제 설정이 기본값인가 | 앞선 실행이 바꾼 설정이 남아 있으면 조건이 달라진다 |
| H8 | 측정 도구(`fio` 등)가 서버에 있는가 | 기록만 한다 |

### 2단계: 장치 성능 (`scripts/precheck.sh ssd`, 약 5~10분)

| 번호 | 확인하는 것 | 왜 확인하는가 |
|---|---|---|
| S1 | 순차 쓰기 성능 (1, 4, 16줄기) | suspend의 쓰기 요구량과 비교할 기준선 |
| S2 | 순차 읽기 성능 (1, 4, 16줄기) | resume과 upload의 읽기 요구량과 비교할 기준선 |
| S3 | 읽기와 쓰기를 함께 할 때의 성능 (1+1, 4+4, 16+16줄기) | 부하 실험에서는 읽기와 쓰기가 겹친다. 따로 잰 값만으로는 한계를 알 수 없다 |

- 방법: kind 노드 안의 snapshot 폴더(`/var/lib/ate`)에 임시 파일을 만들고 `dd` 여러 줄기로 1 MiB씩 읽고 씁니다. page cache를 거치지 않습니다(direct). 장치가 실제로 읽고 쓴 양은 `/proc/diskstats`로 15초 동안 잽니다.
- 데이터는 무작위 값 256 MiB를 되풀이해 채웁니다.

### 3단계: 기준 측정 (`scripts/exp0.sh`, 약 2시간 30분)

Agent 한 개를 겹치는 작업 없이 suspend/resume합니다. 실행 8개의 내용은 `docs/handoff/exp0-baseline.md` 1절에 있습니다. 아래 항목이 그 결과에서 나옵니다.

| 번호 | 확인하는 것 | 쓰는 실행 |
|---|---|---|
| V1 | 복원 설정(`-background`)을 넣었을 때와 뺐을 때의 차이 | `E0_cache`, `E0_ssd`, `E0_cache_nobg`, `E0_ssd_nobg` |
| V2 | resume 뒤 하는 일에 따라 장치 읽기량이 달라지는가 | `E0_ssd`, `E0_v2_idle`, `E0_v2_fill` |
| V3 | Worker 메모리를 빠듯하게 주면 page cache가 밀려나는가 | `E0_cache`, `E0_tight` |
| V4 | snapshot 파일의 page cache만 비울 수 있는가 | `env`, `E0_ssd` |
| V5 | snapshot 파일이 page cache에 남은 양을 셀 수 있는가 | `E0_cache` |
| V6 | PostgreSQL의 저장 위치 (기록만 함) | `host` |
| V7 | upload와 로컬 사본 삭제 시점을 설정으로 앞당길 수 있는가 | `E0_remote` |
| V8 | snapshot 크기가 일정한가 | `E0_cache` |
| V9 | Worker 하나가 1초에 suspend할 수 있는 수의 상한 (계산) | `E0_cache` |
| X1 | 복원이 snapshot 전체를 읽는가 | `E0_v2_idle` |
| X2 | download한 snapshot이 로컬 장치에 쓰이는가 | `E0_remote`, `E0_cache` |
| X3 | upload가 장치를 읽는가 (참고값) | `E0_cache` |
| X4 | upload 한 번의 시간과 처리 속도 | `E0_remote` |
| X5 | download 시간과 object storage에서 읽는 resume의 처리 시간 | `E0_remote` |

**이 작업이 끝난 상태.** `scripts/precheck.sh status`의 `NEXT:`가 "끝"이라고 하고, `results/<HOST_LABEL>/PRECHECK.md`를 5절의 형식으로 사용자에게 보고한 상태입니다.

## 2. 진행 방법: 이 순서만 반복합니다

```
scripts/precheck.sh status
```

맨 아래 `NEXT:` 줄을 그대로 실행하고, 다시 status를 봅니다. 한 번에 한 단계만 합니다.

| NEXT에 나오는 것 | 뜻 |
|---|---|
| `scripts/precheck.sh host` | 서버 환경 조사. 직접 실행합니다 |
| `scripts/bg.sh start precheck_ssd scripts/precheck.sh ssd` | 장치 성능 측정을 백그라운드로 시작합니다. 그다음 `scripts/bg.sh wait`를 `BG=DONE`이 나올 때까지 반복합니다 |
| `scripts/exp0.sh env` | 기준 측정의 환경 확인. 직접 실행합니다 |
| `scripts/bg.sh start <이름> scripts/exp0.sh run <이름>` | 기준 측정의 실행 하나를 백그라운드로 시작합니다. 그다음 `scripts/bg.sh wait`를 `BG=DONE`이 나올 때까지 반복합니다 |
| `scripts/exp0.sh report` | 기준 측정 결과 파일 `EXP0.md`를 만듭니다 |
| `scripts/precheck.sh report` | 전체 결과 파일 `PRECHECK.md`를 만듭니다 |
| `STOP ...` | 멈추고 4절을 따릅니다 |
| `끝. ...` | 5절의 형식으로 보고합니다 |

- 실행이 도는 동안에는 클러스터를 건드리는 다른 명령을 실행하지 않습니다.
- `host`가 끝나면 그 출력의 판정 줄(`CPU=`, `MEM=`, `SNAPSHOT_DISK=` 등)을 사용자에게 먼저 알리고 다음으로 진행합니다. `CHECK`가 있어도 멈추지 않습니다.

## 3. 시작 전에 사용자에게 받을 값

`site.env`에 아래 줄이 있는지 봅니다. 없으면 사용자에게 값을 물어서 넣습니다. 값을 짐작해서 넣지 않습니다.

| 줄 | 뜻 | 없으면 |
|---|---|---|
| `export EVAL_SSD_DEV=<장치 이름>` | snapshot을 두기로 한 장치. `lsblk`의 NAME (예: `nvme0n1`) | H3을 판정하지 않고 `UNSET`으로 기록합니다 |
| `export PRECHECK_WORKER_MEM_GIB=<숫자>` | Worker 메모리 한도의 합계로 쓰려는 값 | 512로 봅니다 |
| `export PRECHECK_SLOTS=<숫자>` | 동시에 실행해 둘 Agent 수 | 255로 봅니다 |
| `export PRECHECK_ACTOR_CPU_MILLI=<숫자>` | Agent 하나의 CPU 예약 | 500으로 봅니다 |

## 4. 판정과 대응

| 판정 | 뜻 | 할 일 |
|---|---|---|
| `PASS` | 계획과 맞다 | 다음으로 진행 |
| `DONE` | 실행해서 값을 얻었다 | 다음으로 진행 |
| `CHECK` | 계획과 다르거나 조건이 기대와 다르다 | 다음으로 진행하고, 보고에 그 줄을 그대로 옮긴다 |
| `UNSET` | `site.env`에 기준값이 없어 판정하지 않았다 | 다음으로 진행하고, 보고에 적는다 |
| `UNKNOWN` | 알아내지 못했다 | 다음으로 진행하고, 보고에 적는다 |
| `SKIPPED`, `NOT_RUN` | 건너뛰었거나 실행하지 않았다 | 보고에 적는다 |
| `BROKEN`, `STOP` | 실행이 실패했다 | 멈추고 아래 형식으로 보고한다 |

`CHECK`를 고치려고 설정, 스크립트, 디스크 배치를 바꾸지 않습니다. 그 결과 자체가 사용자에게 필요한 정보입니다.

```
[멈춤 보고]
- 멈춘 곳: (status 의 NEXT 줄 그대로)
- 그 전까지 끝난 것: (status 의 목록 그대로)
- 오류 원문: (출력에 나온 파일의 관련 줄 그대로, 최대 30줄)
- 내가 한 조치: (한 것만. 없으면 "없음")
- 사용자에게 필요한 것:
```

자주 나는 문제:

| 증상 | 할 일 |
|---|---|
| `STOP: /var/lib/ate 의 빈 공간이 모자란다` | 출력의 숫자를 그대로 보고합니다. 파일을 지워서 공간을 만들지 않습니다 |
| `STOP: ssd 측정이 끝까지 가지 못했다`, status의 `ssd 끝까지 가지 못함` | `results/<HOST_LABEL>/precheck/ssd.txt` 전체를 보고합니다. 사용자가 다시 하라고 하면 `scripts/bg.sh start precheck_ssd scripts/precheck.sh ssd`를 다시 실행합니다 |
| `host`의 판정이 `UNKNOWN` | 그대로 보고합니다. 다른 방법으로 알아내려고 `sudo`를 쓰지 않습니다 |
| `ATELET_DEFAULT=CHECK` | `scripts/exp0.sh restore`를 한 번 실행하고 `scripts/precheck.sh host`를 다시 실행합니다. 그래도 `CHECK`면 보고합니다 |
| 기준 측정 단계의 문제 | `docs/handoff/exp0-baseline.md` 3절을 따릅니다 |

## 5. 끝났을 때

`results/<HOST_LABEL>/PRECHECK.md`를 읽고 아래 형식으로 보고합니다. 표와 숫자는 파일에서 그대로 옮깁니다.

```
[평가 전 확인 결과 보고]
1. 요약: (PRECHECK.md 의 "요약" 줄 그대로)
2. 항목별 결과: (PRECHECK.md 의 표 전체)
3. PASS, DONE 이 아닌 항목: (번호와 결과 칸을 그대로)
4. 서버 환경 원본: (PRECHECK.md 의 "서버 환경 원본" 그대로)
5. 장치 성능 원본: (PRECHECK.md 의 "장치 성능 원본" 그대로)
6. 기준 측정 결과: (EXP0.md 전체. docs/handoff/exp0-baseline.md 4절의 형식)
7. 결과 파일 위치: results/<HOST_LABEL>/PRECHECK.md, EXP0.md, precheck/, runs/E0_*/
```

숫자의 원인을 해석하거나 "병목이다, 아니다"를 판단하지 않습니다. 다음 실험의 수치(Agent 수, Worker 수, 교체 수)는 사용자가 이 결과를 보고 정합니다.

## 6. 이 스크립트가 서버에 하는 일

- `host`는 읽기만 합니다. 장치 목록(`lsblk`), CPU와 메모리, kind 노드 안의 저장 위치, Substrate 커밋, atelet의 실행 옵션을 읽어 `results/<HOST_LABEL>/precheck/host.txt`에 적습니다.
- `ssd`는 kind 노드의 `/var/lib/ate/precheck-probe/`에 임시 파일을 만듭니다. 기본 설정에서 최대 약 130 GiB를 쓰고, 끝나면 폴더째 지웁니다. 중간에 끊겨도 측정 프로세스를 끝내고 폴더를 지웁니다. 빈 공간이 모자라면 시작하지 않습니다.
- `ssd`가 도는 동안 그 장치의 읽기와 쓰기가 가득 찹니다. 같은 장치를 쓰는 다른 작업이 있으면 느려집니다.
- 기준 측정이 서버에 하는 일은 `docs/handoff/exp0-baseline.md` 5절에 있습니다.
- `sudo`를 쓰지 않습니다. 디스크를 포맷하거나 마운트하지 않습니다. Substrate 본체와 소스는 바꾸지 않습니다.

## 7. 범위 밖

- 디스크 배치를 바꾸는 일(object storage나 PostgreSQL을 다른 장치로 옮기기). H4, H5가 `CHECK`여도 조사와 보고만 합니다.
- `fio`를 쓴 장치 측정, object storage 단독 성능 측정.
- Agent 여러 개를 쓰는 부하 실험.

## 8. 이 스크립트를 어디까지 돌려 봤는가

- macOS의 시험용 kind 클러스터에서 `status`, `host`, `ssd`(줄기 수와 크기를 줄여서), `report`를 끝까지 돌렸습니다(2026-12-15). `ssd`를 중간에 끊었을 때 프로세스와 임시 파일이 남지 않는 것도 확인했습니다.
- Linux 서버에서는 한 번도 돌리지 않았습니다. 처음 보는 오류가 날 수 있습니다. 오류가 나면 고치려 하지 말고 4절의 형식으로 보고합니다.
- macOS에서 `ssd`의 값은 의미가 없습니다. 가상 디스크라 호스트의 메모리가 읽기를 대신 처리합니다. `dd`가 직접 알려 주는 양과 `/proc/diskstats`로 잰 양이 같은 것만 확인했습니다.
- 기준 측정의 실행 8개 가운데 4개(`E0_remote`, `E0_v2_idle`, `E0_v2_fill`, `E0_tight`)는 macOS에서도 돌려 보지 않았습니다.
