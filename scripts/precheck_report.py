#!/usr/bin/env python3
"""평가 전 확인의 결과를 항목별 표로 모은다. 숫자는 전부 결과 폴더의 파일에서 읽는다.
사용: precheck_report.py <results/HOST_LABEL>   -> PRECHECK.md 를 쓴다
읽는 파일: precheck/host.txt, precheck/ssd.txt, exp0/env.txt, runs/E0_*/case.txt, runs/E0_cache/snap_dirs.txt"""
import re, sys

root = sys.argv[1] if len(sys.argv) > 1 else sys.exit(__doc__)


def lines(path):
    try: return [l.rstrip("\n") for l in open(path, errors="replace")]
    except OSError: return None


def case(name):
    ls = lines(f"{root}/runs/{name}/case.txt")
    if ls is None: return None
    d = {}
    for l in ls:
        k, _, v = l.partition("=")
        try: d[k] = float(v)
        except ValueError: d[k] = None if v in ("None", "") else v
    return d


host, ssd, env = lines(f"{root}/precheck/host.txt"), lines(f"{root}/precheck/ssd.txt"), lines(f"{root}/exp0/env.txt")
C = {n: case(n) for n in ["E0_cache", "E0_ssd", "E0_cache_nobg", "E0_ssd_nobg", "E0_remote", "E0_v2_idle", "E0_v2_fill", "E0_tight"]}
g = lambda n, k: (C[n] or {}).get(k)
f0 = lambda v, u="": "-" if v is None else f"{v:.0f}{u}"
f1 = lambda v, u="": "-" if v is None else f"{v:.1f}{u}"
rows = []   # (번호, 확인하는 것, 결과, 판정)
add = lambda *r: rows.append(r)


def ran(*names):
    """실행들의 판정을 한 낱말로: 하나라도 없으면 NOT_RUN, 아니면 가장 나쁜 판정."""
    vs = [(C[n] or {}).get("VERDICT") for n in names]
    if any(v is None for v in vs): return "NOT_RUN"
    for bad in ("BROKEN", "SKIPPED", "CHECK"):
        if bad in vs: return bad
    return "DONE"


# ---------- H: 서버 환경 ----------
def hv(key):
    """host.txt 의 판정 줄 'KEY=VERDICT  설명' -> (VERDICT, 설명)"""
    for l in host or []:
        m = re.match(rf"{key}=([A-Z_]+)\s*(.*)", l)
        if m: return m.group(1), m.group(2)
    return "NOT_RUN", "-"


def hval(key):
    for l in host or []:
        m = re.search(rf"(?:^|\s){key}=(\S+)", l)
        if m: return m.group(1)
    return "-"


for no, key, what in [
    ("H1", "CPU", "CPU 논리 코어 수가 계획한 자리 수에 모자라지 않는가"),
    ("H2", "MEM", "메모리가 Worker 합계로 쓰려는 값보다 큰가"),
    ("H3", "SNAPSHOT_DISK", "snapshot 폴더가 평가하려는 장치 위에 있는가"),
    ("H4", "OBJSTORE_SEPARATE", "object storage 가 snapshot 폴더와 다른 장치에 있는가"),
    ("H5", "POSTGRES_SEPARATE", "PostgreSQL 이 snapshot 폴더, object storage 와 다른 장치에 있는가"),
    ("H6", "SUBSTRATE_COMMIT", "Substrate 소스가 고정한 커밋인가"),
    ("H7", "ATELET_DEFAULT", "upload 와 로컬 사본 삭제 설정이 기본값인가"),
]:
    v, text = hv(key); add(no, what, text or "-", v)
tools = next((l.split(":", 1)[1].strip() for l in host or [] if l.startswith("host_tools:")), "-")
add("H8", "측정 도구가 서버에 있는가 (기록만 함)", tools, "DONE" if host else "NOT_RUN")

# ---------- S: 장치 성능 ----------
ph = {}
for l in ssd or []:
    m = re.match(r"phase=(\w+) streams=(\d+) write_gib_s=([\d.]+) read_gib_s=([\d.]+)", l)
    if m: ph[(m.group(1), int(m.group(2)))] = (float(m.group(3)), float(m.group(4)))
ns = sorted({n for _, n in ph})
sdone = "DONE" if any(l.startswith("SSD=DONE") for l in ssd or []) else ("NOT_RUN" if ssd is None else "CHECK")
dev = next((l.split("=", 1)[1] for l in ssd or [] if l.startswith("device=")), "-")
add("S1", f"순차 쓰기 성능 (장치 {dev}, GiB/s)", ", ".join(f"{n}줄기 {ph[('write', n)][0]:.2f}" for n in ns if ("write", n) in ph) or "-", sdone)
add("S2", "순차 읽기 성능 (GiB/s)", ", ".join(f"{n}줄기 {ph[('read', n)][1]:.2f}" for n in ns if ("read", n) in ph) or "-", sdone)
add("S3", "읽기와 쓰기를 함께 할 때의 성능 (GiB/s)",
    ", ".join(f"{n}+{n}줄기 쓰기 {ph[('mixed', n)][0]:.2f} / 읽기 {ph[('mixed', n)][1]:.2f} / 합 {sum(ph[('mixed', n)]):.2f}" for n in ns if ("mixed", n) in ph) or "-", sdone)

# ---------- V: 기준 측정에 들어 있는 사전 검증 ----------
def pair(k): return f"기본 {f0(g('E0_cache', k))} / {f0(g('E0_ssd', k))}, -background 뺌 {f0(g('E0_cache_nobg', k))} / {f0(g('E0_ssd_nobg', k))}"
add("V1", "복원 설정(-background)을 넣었을 때와 뺐을 때의 차이 (page cache 조건 / SSD 조건, p50 ms)",
    f"resume 응답: {pair('ttw_p50')}. resume 뒤 작업: {pair('step_p50')}", ran("E0_cache", "E0_ssd", "E0_cache_nobg", "E0_ssd_nobg"))
snap = g("E0_ssd", "snapshot_mib_p50") or g("E0_cache", "snapshot_mib_p50")
add("V2", "resume 뒤 하는 일에 따라 장치 읽기량이 달라지는가 (resume 한 번당 MiB)",
    f"아무것도 안 함 {f0(g('E0_v2_idle', 'read_mib_per_wake'))}, 전부 덮어씀 {f0(g('E0_v2_fill', 'read_mib_per_wake'))}, 전부 읽음 {f0(g('E0_ssd', 'read_mib_per_wake'))}. snapshot 크기 {f0(snap)}",
    ran("E0_ssd", "E0_v2_idle", "E0_v2_fill"))
add("V3", "Worker 메모리를 빠듯하게 주면 page cache 가 밀려나는가",
    f"page cache 에 남은 비율 중앙값 {f0(g('E0_tight', 'cache_pct_p50'))}% (제한 없을 때 {f0(g('E0_cache', 'cache_pct_p50'))}%). Worker 저장 p50 {f0(g('E0_tight', 'ckpt_worker_p50'))} ms (제한 없을 때 {f0(g('E0_cache', 'ckpt_worker_p50'))} ms)",
    ran("E0_cache", "E0_tight"))
evict = next((l.split()[0].split("=")[1] for l in env or [] if l.startswith("EVICT=")), None)
add("V4", "snapshot 파일의 page cache 만 비울 수 있는가",
    f"비우기 시험 {evict or '-'}. 비우면서 돌린 실행에서 남은 비율 중앙값 {f0(g('E0_ssd', 'cache_pct_p50'))}%",
    "NOT_RUN" if evict is None else ("CHECK" if evict != "PASS" else ran("E0_ssd")))
add("V5", "snapshot 파일이 page cache 에 남은 양을 셀 수 있는가", f"기록한 횟수 {f0(g('E0_cache', 'cache_samples'))}회 (2초 간격)",
    "NOT_RUN" if C["E0_cache"] is None else ("DONE" if (g("E0_cache", "cache_samples") or 0) > 0 else "CHECK"))
add("V6", "PostgreSQL 의 저장 위치 (기록만 함. 옮기는 작업은 하지 않음)", f"장치 {hval('postgres_disk')}", "DONE" if host else "NOT_RUN")
n_remote, n_local = g("E0_remote", "restore_remote"), g("E0_remote", "restore_local")
add("V7", "upload 와 로컬 사본 삭제 시점을 설정으로 앞당길 수 있는가", f"object storage 에서 읽은 resume {f0(n_remote)}건, 로컬에서 읽은 resume {f0(n_local)}건", ran("E0_remote"))
sizes = []
for l in lines(f"{root}/runs/E0_cache/snap_dirs.txt") or []:
    p = l.split()
    if p and p[0].isdigit(): sizes.append(int(p[0]) / 1024)
add("V8", "snapshot 크기가 일정한가 (MiB)", f"중앙값 {f0(g('E0_cache', 'snapshot_mib_p50'))}, 최소 {f0(min(sizes) if sizes else None)}, 최대 {f0(max(sizes) if sizes else None)}, {len(sizes)}개", ran("E0_cache"))
ck = g("E0_cache", "ckpt_worker_p50")
add("V9", "Worker 하나가 1초에 suspend할 수 있는 수의 상한 (계산)", "-" if not ck else f"동시 저장 2개 ÷ 저장 시간 {ck / 1000:.3f}초 = 초당 {2000 / ck:.1f}회", ran("E0_cache"))

# ---------- X: 예측에서 확인하지 못하고 남긴 것 ----------
r_idle = g("E0_v2_idle", "read_mib_per_wake")
add("X1", "복원이 snapshot 전체를 읽는가", "-" if not (r_idle is not None and snap) else f"아무것도 안 하는 Agent 의 resume 한 번당 장치 읽기 {r_idle:.0f} MiB ÷ snapshot {snap:.0f} MiB = {100 * r_idle / snap:.0f}%", ran("E0_v2_idle"))
add("X2", "download한 snapshot이 로컬 장치에 쓰이는가 (resume 한 번당 쓴 양, MiB)",
    f"object storage 에서 읽은 실행 {f0(g('E0_remote', 'write_mib_per_wake'))}, 로컬에서 읽은 실행 {f0(g('E0_cache', 'write_mib_per_wake'))}, snapshot 크기 {f0(snap)}", ran("E0_cache", "E0_remote"))
ups, rd = g("E0_cache", "upload_snapshots"), g("E0_cache", "read_mib")
add("X3", "upload가 장치를 읽는가 (snapshot이 page cache 에 남아 있는 실행)",
    "-" if not ups or rd is None else f"장치 읽기 총량 {rd:.0f} MiB ÷ upload {ups:.0f}건 = 건당 {rd / ups:.0f} MiB. upload 크기 {f0(g('E0_cache', 'upload_mib_p50'))} MiB. page cache 에 남은 비율 중앙값 {f0(g('E0_cache', 'cache_pct_p50'))}%", ran("E0_cache"))
um, us = g("E0_remote", "upload_mib_p50"), g("E0_remote", "upload_op_s_p50")
add("X4", "upload 한 번의 시간과 처리 속도", "-" if not (um and us) else f"{um:.0f} MiB 를 {us:.1f}초에 = {um / us:.0f} MiB/s. 동시 작업 2개면 초당 {2 / us:.2f}건이 상한 (계산)", ran("E0_remote"))
add("X5", "download 시간과 object storage 에서 읽는 resume 의 처리 시간 (p50 ms)", f"download {f0(g('E0_remote', 'download_p50'))}, 복원 전체 {f0(g('E0_remote', 'rr_total_p50'))}", ran("E0_remote"))

# ---------- 출력 ----------
count = {}
for r in rows: count[r[3]] = count.get(r[3], 0) + 1
L = ["# 평가 전 확인 결과", "",
     "이 파일은 `scripts/precheck.sh report` 가 결과 폴더의 파일에서 만든 것이다. 숫자를 손으로 고치지 않는다.", "",
     "- 판정의 뜻: `PASS` 계획과 맞다 · `DONE` 실행해서 값을 얻었다 · `CHECK` 계획과 다르거나 조건이 기대와 다르다 · `UNSET` 기준값이 없어 판정하지 않았다 · `UNKNOWN` 알아내지 못했다 · `SKIPPED` 건너뛰었다 · `NOT_RUN` 아직 실행하지 않았다 · `BROKEN` 실행이 실패했다",
     "- 요약: " + ", ".join(f"{k} {v}건" for k, v in sorted(count.items())), "",
     "| 번호 | 확인하는 것 | 결과 | 판정 |", "|---|---|---|---|"]
L += [f"| {a} | {b} | {c} | {d} |" for a, b, c, d in rows]
L += ["", "## 읽을 때 주의할 것", "",
      "- V, X 항목은 Agent 한 개, 겹치는 작업이 없는 조건의 값이다. 부하가 걸렸을 때의 값이 아니다.",
      "- 장치 읽기량과 쓴 양은 장치 전체의 값이다. H4, H5 가 `CHECK` 이면 object storage 나 PostgreSQL 의 I/O 가 같이 들어 있다.",
      "- S 항목은 `dd` 여러 줄기로 1 MiB 씩 읽고 쓴 값이다. 장치의 사양 값을 잰 조건과 다르므로 사양 값과 같지 않을 수 있다.",
      "- X3 는 참고값이다. upload 횟수가 적고(실행 하나에 몇 건), page cache 에 남은 비율이 100%에 가깝지 않으면 resume 의 읽기가 섞인다.",
      "- 원본: `precheck/host.txt`, `precheck/ssd.txt`, `EXP0.md`, `runs/E0_*/case.txt`", ""]
if host: L += ["## 서버 환경 원본 (precheck/host.txt)", "", "```"] + host + ["```", ""]
if ssd: L += ["## 장치 성능 원본 (precheck/ssd.txt)", "", "```"] + ssd + ["```", ""]
open(f"{root}/PRECHECK.md", "w").write("\n".join(L))
print(f"saved: {root}/PRECHECK.md")
print("요약: " + ", ".join(f"{k} {v}건" for k, v in sorted(count.items())))
