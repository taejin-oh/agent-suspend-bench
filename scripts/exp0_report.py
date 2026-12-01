#!/usr/bin/env python3
"""기준 측정(실험 0)의 실행 폴더를 읽어 숫자를 뽑는다. 숫자는 전부 실행 폴더의 파일에서 계산한다.
사용: exp0_report.py case <실행폴더> <기대하는 읽는 곳: cache|ssd|remote> <evict|watch>   -> case.txt 를 쓰고 판정을 출력
      exp0_report.py report <results/HOST_LABEL>                                       -> EXP0.md 를 쓴다"""
import json, os, re, statistics as st, sys

CASES = ["E0_cache", "E0_ssd", "E0_cache_nobg", "E0_ssd_nobg", "E0_remote", "E0_v2_idle", "E0_v2_fill", "E0_tight"]
q = lambda xs, p: sorted(xs)[min(len(xs) - 1, int(len(xs) * p))] if xs else None
f1 = lambda v, u="": "-" if v is None else f"{v:.1f}{u}"
f0 = lambda v, u="": "-" if v is None else f"{v:.0f}{u}"


def jl(path):
    out = []
    try:
        for line in open(path, errors="replace"):
            i = line.find("{")
            if i >= 0:
                try: out.append(json.loads(line[i:]))
                except ValueError: pass
    except OSError: pass
    return out


def secs(v):
    """로그의 시간 값을 초로 바꾼다. 숫자(ns)와 Go 문자열("1.5s", "120ms", "1m2s")을 받는다."""
    if isinstance(v, (int, float)): return v / 1e9
    if not isinstance(v, str): return None
    tot, hit = 0.0, False
    for num, unit in re.findall(r"([\d.]+)(h|ms|us|µs|ns|m|s)", v):
        tot += float(num) * {"h": 3600, "m": 60, "s": 1, "ms": 1e-3, "us": 1e-6, "µs": 1e-6, "ns": 1e-9}[unit]; hit = True
    return tot if hit else None


def disk(path):
    """proc_1s.txt 에서 장치별 읽은 양과 쓴 양(MiB). 읽기+쓰기가 가장 많은 whole-disk 를 고른다."""
    first, last, cur = {}, {}, None
    try:
        for line in open(path, errors="replace"):
            p = line.split()
            if not p: continue
            if p[0] == "T": cur = "D"; continue
            if p[0] in ("M", "P", "C"): cur = p[0]; continue
            if cur == "D" and len(p) >= 14 and p[5].isdigit():
                v = (int(p[5]), int(p[9]))
                first.setdefault(p[2], v); last[p[2]] = v
    except OSError: return None
    whole = {k: ((last[k][0] - first[k][0]) * 512 / 2**20, (last[k][1] - first[k][1]) * 512 / 2**20) for k in first
             if re.fullmatch(r"(nvme\d+n\d+|vd[a-z]|sd[a-z]+|dm-\d+|md\d+)", k)}
    if not whole: return None
    dev = max(whole, key=lambda k: sum(whole[k]))
    return dev, whole[dev][0], whole[dev][1]


def measure(d):
    m = {}
    try: stats = {r["name"]: r for r in json.load(open(f"{d}/stats.json"))["stats"]}
    except (OSError, ValueError, KeyError): stats = {}
    def row(name):
        r = stats.get(name)
        return (r["num_requests"], r["num_failures"], r["median_response_time"], r.get("response_time_percentile_0.95")) if r else (0, 0, None, None)
    m["wakes"], m["wake_fail"], m["ttw_p50"], m["ttw_p95"] = row("TimeToWake")
    _, _, m["touch_p50"], m["touch_p95"] = row("WakeFirstTouch")
    m["suspends"], m["suspend_fail"], m["susp_p50"], m["susp_p95"] = row("SuspendActorAsync")
    m["fail_total"] = sum(r["num_failures"] for n, r in stats.items() if n != "Aggregated")
    steps = {n: r for n, r in stats.items() if n.startswith("Step_")}
    work = [r for n, r in steps.items() if not n.startswith("Step_01_")]
    m["step_p50"] = st.median([r["median_response_time"] for r in work]) if work else None
    m["step_p95"] = max([r.get("response_time_percentile_0.95") or 0 for r in work]) if work else None
    m["step01_p50"] = steps["Step_01_fill"]["median_response_time"] if "Step_01_fill" in steps else None
    # atelet 구간별 시간
    kinds, ck, rs = {}, [], {"local": [], "latest": []}
    for r in jl(f"{d}/phases_raw.jsonl"):
        g = lambda k: r.get(k)
        if r.get("msg") == "Restore timing breakdown":
            k = r.get("ate.snapshot.kind", "?"); kinds[k] = kinds.get(k, 0) + 1
            rs.setdefault(k, []).append((g("ate.actor.restore.duration.worker_restore"), g("ate.actor.restore.duration.download"), g("ate.actor.restore.duration.total")))
        elif r.get("msg") == "Checkpoint timing breakdown":
            ck.append((g("ate.actor.checkpoint.duration.worker_checkpoint"), g("ate.actor.checkpoint.duration.total")))
    m["restore_local"], m["restore_remote"] = kinds.get("local", 0), kinds.get("latest", 0)
    col = lambda rows, i: [x[i] * 1000 for x in rows if x[i] is not None]
    m["ckpt_worker_p50"], m["ckpt_worker_p95"] = q(col(ck, 0), .5), q(col(ck, 0), .95)
    for k, tag in (("local", "rl"), ("latest", "rr")):
        m[f"{tag}_worker_p50"], m[f"{tag}_worker_p95"] = q(col(rs[k], 0), .5), q(col(rs[k], 0), .95)
        m[f"{tag}_total_p50"], m[f"{tag}_total_p95"] = q(col(rs[k], 2), .5), q(col(rs[k], 2), .95)
    m["download_p50"], m["download_p95"] = q(col(rs["latest"], 1), .5), q(col(rs["latest"], 1), .95)
    # 업로드: snapshot 하나를 이루는 파일들의 합
    up = {}
    for r in jl(f"{d}/uploads_raw.jsonl"):
        mm = re.search(r"snapshots/([0-9a-f-]+)/", r.get("object", ""))
        if not mm: continue
        e = up.setdefault(mm.group(1), [0, 0.0]); e[0] += r.get("populated_bytes") or 0; e[1] += secs(r.get("total")) or 0
    m["upload_snapshots"] = len(up)
    m["upload_mib_p50"] = q([v[0] / 2**20 for v in up.values()], .5)
    m["upload_files_sum_s_p50"] = q([v[1] for v in up.values()], .5)
    ops = [(r.get("op"), secs(r.get("elapsed"))) for r in jl(f"{d}/snapops_raw.jsonl")]
    for op in ("upload", "detach"):
        xs = [s for o, s in ops if o and op in str(o).lower() and s is not None]
        m[f"{op}_ops"], m[f"{op}_op_s_p50"], m[f"{op}_op_s_p95"] = len(xs), q(xs, .5), q(xs, .95)
    # 저장장치
    dk = disk(f"{d}/proc_1s.txt")
    if dk:
        m["device"], m["read_mib"], m["write_mib"] = dk
        if m["wakes"]: m["read_mib_per_wake"], m["write_mib_per_wake"] = dk[1] / m["wakes"], dk[2] / m["wakes"]
    # snapshot 파일이 page cache 에 남은 비율 (exp0.sh 가 2초마다 기록)
    ratios = []
    try:
        for line in open(f"{d}/cache.log"):
            p = line.split()
            if len(p) == 4 and p[0] == "T" and p[3].isdigit() and int(p[3]) > 0: ratios.append(100 * int(p[2]) / int(p[3]))
    except OSError: pass
    m["cache_samples"], m["cache_pct_p50"], m["cache_pct_min"] = len(ratios), q(ratios, .5), (min(ratios) if ratios else None)
    try: sizes = [int(l.split()[0]) / 1024 for l in open(f"{d}/snap_dirs.txt") if l.split() and l.split()[0].isdigit()]
    except OSError: sizes = []
    m["snapshot_mib_p50"] = q(sizes, .5)
    return m


def verdict(m, expect, cache):
    notes = []
    if m["wakes"] < 5: return "BROKEN", ["깨우기 기록이 5건 미만이다"]
    if m["fail_total"] > 0: return "BROKEN", [f"요청 실패 {m['fail_total']}건"]
    n = m["restore_local"] + m["restore_remote"]
    if expect == "remote":
        if n and m["restore_remote"] < 0.8 * n: notes.append(f"원격 복원이 {m['restore_remote']}/{n}건뿐이다. 사본 버림이 깨우기보다 늦었다")
    elif n and m["restore_local"] < 0.9 * n: notes.append(f"로컬 복원이 {m['restore_local']}/{n}건뿐이다")
    if cache == "evict":
        if not m["cache_samples"]: notes.append("cache.log 가 비어 있다. page cache 를 비웠는지 확인할 수 없다")
        elif m["cache_pct_p50"] > 5: notes.append(f"비운 뒤에도 page cache 에 남은 비율의 중앙값이 {m['cache_pct_p50']:.0f}% 다. 비우기가 통하지 않았다")
    return ("CHECK" if notes else "OK"), notes


def load_case(path):
    d = {}
    try:
        for line in open(path):
            k, _, v = line.rstrip("\n").partition("=")
            try: d[k] = float(v)
            except ValueError: d[k] = None if v in ("None", "") else v
    except OSError: return None
    return d


def cmd_case(d, expect, cache):
    m = measure(d); v, notes = verdict(m, expect, cache)
    with open(f"{d}/case.txt", "w") as f:
        f.write(f"VERDICT={v}\nexpect={expect}\ncache={cache}\nnotes={' / '.join(notes)}\n")
        for k, val in m.items(): f.write(f"{k}={val}\n")
    print(f"VERDICT={v}"); [print("  -", n) for n in notes]
    return 0 if v != "BROKEN" else 2


def cmd_report(root):
    rows = {c: load_case(f"{root}/runs/{c}/case.txt") for c in CASES}
    g = lambda c, k: (rows[c] or {}).get(k)
    L = ["# 기준 측정(실험 0) 결과", "", "이 파일은 `scripts/exp0.sh report` 가 실행 폴더의 파일에서 만든 것이다. 숫자를 손으로 고치지 않는다.", ""]
    try: L += ["## 환경", "", "```", open(f"{root}/exp0/env.txt").read().rstrip(), "```", ""]
    except OSError: L += ["## 환경", "", "env.txt 없음 (`scripts/exp0.sh env` 를 먼저 실행)", ""]
    L += ["## 실행별 판정", "", "| 실행 | 판정 | 깨우기 수 | 로컬 복원 | 원격 복원 | 메모 |", "|---|---|---|---|---|---|"]
    for c in CASES:
        r = rows[c]
        L.append(f"| {c} | 실행 안 함 | - | - | - | - |" if r is None else
                 f"| {c} | {r['VERDICT']} | {f0(r['wakes'])} | {f0(r['restore_local'])} | {f0(r['restore_remote'])} | {r.get('notes') or ''} |")
    L += ["", "## 재우기 (ms)", "", "| 실행 | 요청 p50 / p95 | Worker 저장 p50 / p95 | snapshot 크기 (MiB, 중앙값) |", "|---|---|---|---|"]
    for c in CASES:
        if rows[c]: L.append(f"| {c} | {f0(g(c,'susp_p50'))} / {f0(g(c,'susp_p95'))} | {f0(g(c,'ckpt_worker_p50'))} / {f0(g(c,'ckpt_worker_p95'))} | {f0(g(c,'snapshot_mib_p50'))} |")
    L += ["", "## 깨우기 (ms)", "",
          "- TimeToWake: 깨우기 요청부터 Agent 가 응답할 때까지. 깨어난 뒤 작업: 응답한 뒤 그 단계의 작업(메모리 전체 읽기 등)이 끝날 때까지.",
          "", "| 실행 | TimeToWake p50 / p95 | 깨어난 뒤 작업 p50 / 최대 p95 | 로컬 복원 Worker p50 / p95 | 원격 복원 내려받기 p50 / p95 | 원격 복원 전체 p50 / p95 |", "|---|---|---|---|---|---|"]
    for c in CASES:
        if rows[c]: L.append(f"| {c} | {f0(g(c,'ttw_p50'))} / {f0(g(c,'ttw_p95'))} | {f0(g(c,'step_p50'))} / {f0(g(c,'step_p95'))} | {f0(g(c,'rl_worker_p50'))} / {f0(g(c,'rl_worker_p95'))} | {f0(g(c,'download_p50'))} / {f0(g(c,'download_p95'))} | {f0(g(c,'rr_total_p50'))} / {f0(g(c,'rr_total_p95'))} |")
    L += ["", "## 저장장치와 page cache", "", "| 실행 | 장치 | 깨우기 한 번당 읽은 양 (MiB) | 깨우기 한 번당 쓴 양 (MiB) | snapshot 이 page cache 에 남은 비율 중앙값 / 최소 (%) |", "|---|---|---|---|---|"]
    for c in CASES:
        if rows[c]: L.append(f"| {c} | {g(c,'device') or '-'} | {f0(g(c,'read_mib_per_wake'))} | {f0(g(c,'write_mib_per_wake'))} | {f0(g(c,'cache_pct_p50'))} / {f0(g(c,'cache_pct_min'))} |")
    L += ["", "- 읽은 양과 쓴 양은 장치 전체의 값이다. 같은 장치를 쓰는 다른 작업이 있으면 함께 들어간다.", "",
          "## 업로드와 사본 버림", "", "| 실행 | 업로드한 snapshot 수 | 업로드 크기 (MiB, 중앙값) | 업로드 작업 시간 p50 / p95 (초) | 사본 버림 작업 시간 p50 / p95 (초) |", "|---|---|---|---|---|"]
    for c in CASES:
        if rows[c]: L.append(f"| {c} | {f0(g(c,'upload_snapshots'))} | {f0(g(c,'upload_mib_p50'))} | {f1(g(c,'upload_op_s_p50'))} / {f1(g(c,'upload_op_s_p95'))} | {f1(g(c,'detach_op_s_p50'))} / {f1(g(c,'detach_op_s_p95'))} |")
    L += ["", "## 사전 검증 요약", ""]
    def line(tag, text): L.append(f"- {tag}: {text}")
    a, b, c3 = g("E0_v2_idle", "read_mib_per_wake"), g("E0_v2_fill", "read_mib_per_wake"), g("E0_ssd", "read_mib_per_wake")
    def v1(k): return f"기본 {f0(g('E0_cache',k))} / {f0(g('E0_ssd',k))}, -background 뺌 {f0(g('E0_cache_nobg',k))} / {f0(g('E0_ssd_nobg',k))}"
    line("V1 (복원 설정 비교, 메모리 조건 / SSD 조건의 p50, ms)", f"Worker 복원: {v1('rl_worker_p50')}. TimeToWake: {v1('ttw_p50')}. 깨어난 뒤 작업: {v1('step_p50')}")
    line("V2 (깨어난 뒤 하는 일에 따른 SSD 읽기량, 깨우기 한 번당 MiB)", f"아무것도 안 함 {f0(a)}, 전부 덮어씀 {f0(b)}, 전부 읽음 {f0(c3)}. 대본의 10단계 중 1단계는 세 경우 모두 '전부 덮어씀'이다")
    line("V2 (깨어난 뒤 작업 시간 p50, ms)", f"아무것도 안 함 {f0(g('E0_v2_idle','step_p50'))}, 전부 덮어씀 {f0(g('E0_v2_fill','step_p50'))}, 전부 읽음 {f0(g('E0_ssd','step_p50'))}, page cache 에서 전부 읽음 {f0(g('E0_cache','step_p50'))}")
    line("V3 (Worker 메모리를 빠듯하게 줬을 때)", f"page cache 에 남은 비율 중앙값 {f0(g('E0_tight','cache_pct_p50'))}% (제한 없을 때 {f0(g('E0_cache','cache_pct_p50'))}%), Worker 저장 p50 {f0(g('E0_tight','ckpt_worker_p50'))} ms (제한 없을 때 {f0(g('E0_cache','ckpt_worker_p50'))} ms)")
    line("V4 (page cache 비우기)", f"비운 뒤 남은 비율 중앙값 {f0(g('E0_ssd','cache_pct_p50'))}%. 방법과 도구 확인 결과는 위 환경의 evict_probe 줄")
    ck = g("E0_cache", "ckpt_worker_p50")
    line("V9 (Worker 하나가 1초에 재울 수 있는 수의 상한, 계산)", "-" if not ck else f"2 ÷ {ck/1000:.3f}초 = {2000/ck:.1f}회. Worker 저장 p50 을 쓴 계산값이며 측정값이 아니다")
    L += ["", "## 이 결과로 말할 수 없는 것", "",
          "- Agent 한 개, 겹치는 작업이 없는 조건의 값이다. 부하가 걸렸을 때의 값이 아니다.",
          "- '깨어난 뒤 작업' 시간은 Agent 가 메모리를 다 읽을 때까지의 시간이며, Substrate 가 뒤에서 읽기를 끝낸 시각과 같다고 확인된 것은 아니다.",
          "- `-background` 를 뺀 실행(E0_*_nobg)은 Substrate 기본 동작이 아니다.",
          "- 오브젝트 스토리지 단독 성능은 재지 않았다. 업로드와 내려받기 시간은 Substrate 를 거친 값이다.", ""]
    open(f"{root}/EXP0.md", "w").write("\n".join(L))
    print(f"saved: {root}/EXP0.md")
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 5 and sys.argv[1] == "case": sys.exit(cmd_case(sys.argv[2], sys.argv[3], sys.argv[4]))
    if len(sys.argv) >= 3 and sys.argv[1] == "report": sys.exit(cmd_report(sys.argv[2]))
    sys.exit(__doc__)
