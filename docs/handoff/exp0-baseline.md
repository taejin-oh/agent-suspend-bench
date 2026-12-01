# 기준 측정(실험 0) 핸드오프

이 문서는 서버에서 기준 측정을 진행하는 에이전트를 위한 작업 지시서입니다. 이 문서와 저장소만 보고 진행할 수 있게 썼습니다.

- 앞선 서버 검증(`docs/handoff/HANDOFF.md`)의 준비 단계 0~4가 끝나 있어야 합니다. `scripts/stage.sh status`에서 준비 단계가 모두 `[done]`인지 먼저 확인합니다.
- `HANDOFF.md` 2절의 규칙은 여기서도 그대로 지킵니다.

## 1. 무슨 작업인가

**알고 싶은 것.** 부하가 없을 때 Agent 한 개를 재우고 깨우는 데 걸리는 시간과 snapshot의 크기입니다. 이후의 부하 실험은 "이 값보다 얼마나 느려졌는가"로 병목을 판정합니다.

**방법.** Agent 한 개만 띄웁니다. Agent는 한 단계를 실행하고 잠들었다가, 정해진 시간이 지나면 깨어나 다음 단계를 실행합니다. 재우기와 깨우기가 겹치지 않습니다.

**실행 8개.** 깨울 때 snapshot을 어디서 읽는지와 복원 설정이 서로 다릅니다.

| 실행 | 자는 시간 | 조건 | 읽는 곳 | 걸리는 시간 |
|---|---|---|---|---|
| `E0_cache` | 약 20초 | 기본 설정 | 메모리(page cache) | 15분 |
| `E0_ssd` | 약 30초 | 자는 동안 snapshot 파일의 page cache를 비움 | 로컬 SSD | 20분 |
| `E0_cache_nobg` | 약 20초 | `E0_cache`와 같고, 복원 설정에서 `-background`를 뺌 | 메모리(page cache) | 15분 |
| `E0_ssd_nobg` | 약 30초 | `E0_ssd`와 같고, 복원 설정에서 `-background`를 뺌 | 로컬 SSD | 20분 |
| `E0_remote` | 약 90초 | 업로드 5초 뒤, 로컬 사본 삭제 20초 뒤로 앞당김 | 오브젝트 스토리지 | 40분 |
| `E0_v2_idle` | 약 30초 | `E0_ssd`와 같고, 깨어난 뒤 메모리를 건드리지 않음 | 로컬 SSD | 12분 |
| `E0_v2_fill` | 약 30초 | `E0_ssd`와 같고, 깨어난 뒤 메모리를 전부 덮어씀 | 로컬 SSD | 12분 |
| `E0_tight` | 약 20초 | Worker 메모리를 Agent 한 개 크기에 가깝게 제한 | 확인 대상 | 12분 |

- Agent 메모리 한도는 2 GiB, 채우는 메모리는 960 MiB입니다. 대본은 `workloads/exp0-read.yaml`, `exp0-idle.yaml`, `exp0-fill.yaml`입니다.
- 자는 시간에는 ±20%의 흔들림이 있습니다.

**이 작업이 끝난 상태.** `scripts/exp0.sh status`의 `NEXT:`가 "끝"이라고 하고, `results/<HOST_LABEL>/EXP0.md`를 4절의 형식으로 사용자에게 보고한 상태입니다.

## 2. 진행 방법: 이 순서만 반복합니다

```
scripts/exp0.sh status
```

맨 아래 `NEXT:` 줄을 그대로 실행하고, 다시 status를 봅니다.

| NEXT에 나오는 것 | 뜻 |
|---|---|
| `scripts/exp0.sh env` | 환경 확인. 2~3분. 직접 실행합니다 |
| `scripts/bg.sh start <이름> scripts/exp0.sh run <이름>` | 실행 하나를 백그라운드로 시작합니다. 그다음 `scripts/bg.sh wait`를 `BG=DONE`이 나올 때까지 반복합니다 |
| `scripts/exp0.sh report` | 결과 파일 `EXP0.md`를 만듭니다 |
| `STOP ...` | 멈추고 3절을 따릅니다 |
| `끝. ...` | 4절의 형식으로 보고합니다 |

실행이 도는 동안에는 클러스터를 건드리는 다른 명령을 실행하지 않습니다.

## 3. 판정과 대응

실행이 끝나면 `results/<HOST_LABEL>/runs/<실행이름>/case.txt`에 판정이 남습니다.

| 판정 | 뜻 | 할 일 |
|---|---|---|
| `OK` | 기대한 곳에서 읽었고 실패가 없다 | 다음으로 진행 |
| `CHECK` | 실행은 됐지만 조건이 기대와 다르다. `case.txt`의 `notes`에 이유가 있다 | 다음으로 진행하고, 보고에 `notes`를 그대로 옮긴다 |
| `SKIPPED` | 환경 확인에서 page cache 비우기가 통하지 않아 건너뛰었다 | 다음으로 진행하고, 보고에 적는다 |
| `BROKEN` | 깨우기 기록이 5건 미만이거나 요청이 실패했다 | 멈추고 아래 형식으로 보고한다 |

`CHECK`를 고치려고 설정이나 스크립트를 바꾸지 않습니다. 그 결과 자체가 사용자에게 필요한 정보입니다.

```
[멈춤 보고]
- 멈춘 곳: (status 의 NEXT 줄 그대로)
- 그 전까지 끝난 것: (status 의 목록 그대로)
- 오류 원문: (results/<HOST_LABEL>/runs/<실행이름>/run_load.log 와 case.txt 의 관련 줄 그대로, 최대 30줄)
- 내가 한 조치: (한 것만. 없으면 "없음")
- 사용자에게 필요한 것:
```

자주 나는 문제:

| 증상 | 할 일 |
|---|---|
| `STOP: 벤치마크 배포 실패` | 출력에 나온 로그 파일의 마지막 30줄을 보고합니다 |
| `STOP: atelet 설정을 바꾸지 못했다` | `scripts/exp0.sh restore`를 한 번 실행하고, 결과와 함께 보고합니다 |
| 실행이 중간에 끊겼다 (`BG=DIED`, 또는 status에 `PARTIAL`) | `scripts/exp0.sh restore`를 실행한 뒤 status의 NEXT를 다시 따릅니다. 끊긴 실행은 처음부터 다시 돕니다 |
| `STOP: Worker 의 복원 설정을 바꾸지 못했다` | 출력에 나온 줄을 그대로 보고합니다. 나머지 실행은 사용자가 계속하라고 하면 진행합니다 |
| `STOP: pcache 도구를 만들거나 노드에 넣지 못했다` | 출력에 나온 오류를 그대로 보고합니다 |
| 같은 실행이 두 번 연속 `BROKEN` | 더 반복하지 않고 보고합니다 |

## 4. 끝났을 때

`results/<HOST_LABEL>/EXP0.md`를 읽고 아래 형식으로 보고합니다. 표와 숫자는 파일에서 그대로 옮깁니다.

```
[기준 측정 결과 보고]
1. 환경: (EXP0.md 의 "환경" 그대로)
2. 실행별 판정: (EXP0.md 의 표 그대로)
3. 결과 표: (EXP0.md 의 재우기, 깨우기, 저장장치와 page cache, 업로드와 사본 버림 표 전체)
4. 사전 검증 요약: (EXP0.md 의 해당 절 그대로)
5. 확인하지 못한 것: (SKIPPED, CHECK 의 notes, 실행하지 않은 것)
6. 결과 파일 위치: results/<HOST_LABEL>/EXP0.md, results/<HOST_LABEL>/runs/E0_*/
```

숫자의 원인을 해석하거나 "병목이다, 아니다"를 판단하지 않습니다. 이 실행에는 부하가 없으므로 병목을 말할 수 없습니다.

## 5. 이 스크립트가 서버에 하는 일

- `E0_remote` 실행 동안만 atelet의 실행 옵션 두 개(`--snapshot-upload-delay`, `--snapshot-detach-delay`)를 바꿉니다. 처음 값은 `results/<HOST_LABEL>/exp0/atelet_args_orig.json`에 저장하고, 실행이 끝나면 그 값으로 되돌립니다.
- `E0_ssd`, `E0_v2_idle`, `E0_v2_fill` 실행 동안 kind 노드 안에서 snapshot 파일의 page cache만 비웁니다. 서버 전체의 page cache는 건드리지 않습니다. `sudo`를 쓰지 않습니다.
- page cache를 세고 비우는 작은 도구(`scripts/pcache`, Go 표준 라이브러리만 사용)를 이 저장소의 Go로 만들어 kind 노드의 `/usr/local/bin/pcache`에 넣습니다. 노드 이미지에 `fincore`가 없기 때문입니다.
- `env`는 kind 노드의 `/var/lib/ate`에 4 GiB 파일을 썼다가 지웁니다.
- `E0_cache_nobg`, `E0_ssd_nobg` 실행 동안만 벤치마크 Worker 안의 복원 설정 파일(`internal_flags.json`)에서 `-background` 한 줄을 뺍니다. 처음 내용은 `results/<HOST_LABEL>/exp0/internal_flags_orig.json`에 저장하고, 실행이 끝나면 되돌립니다. 이때 Worker 로그에 `Failed to reload flags configuration ... EOF`가 한 번 나올 수 있고 바로 뒤에 `Reloaded flags configuration`이 나옵니다. 정상입니다.
- 실행마다 벤치마크용 Worker와 부하 생성기를 다시 배포합니다. Substrate 본체와 소스는 바꾸지 않습니다.

## 6. 범위 밖

- 오브젝트 스토리지 단독 성능 측정, `fio`를 쓴 장치 측정.
- Agent 여러 개를 쓰는 부하 실험.
