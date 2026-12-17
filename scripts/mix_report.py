#!/usr/bin/env python3
"""혼합 경로 평가(scripts/mix.sh)의 실행 폴더를 읽어, resume 마다 snapshot 을 어디서 읽었는지 가린다.
숫자는 전부 실행 폴더의 파일에서 계산한다.

읽은 곳을 가리는 방법 (resume 한 번 = atelet 로그의 "Restore timing breakdown" 한 줄):
  오브젝트 스토리지  ate.snapshot.kind 가 local 이 아니다 (로컬 사본이 없어 download 했다)
  메모리            로컬 사본으로 복원했고, resume 직전 그 snapshot 파일의 90% 이상이 page cache 에 있었다
  로컬 SSD          로컬 사본으로 복원했고, resume 직전 page cache 에 있던 것이 10% 이하였다
  섞임              그 사이 (일부는 메모리, 일부는 로컬 SSD)
  표본 없음         suspend 와 resume 사이에 page cache 를 센 표본이 없다 (대기 시간이 세는 주기보다 짧았다)
"resume 직전"은 그 Agent 의 마지막 suspend 가 끝난 뒤, resume 이 시작되기 전에 센 마지막 표본이다 (pcache_each.log).

사용: mix_report.py case <실행폴더>                       -> mix_case.txt, mix_case.md 를 쓰고 판정을 출력
      mix_report.py report <results/HOST_LABEL> <실행이름>...  -> MIX.md 를 쓴다"""
import bisect, datetime as dt, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_run

SRC = ["memory", "ssd", "partial", "remote", "nosample"]
KO = {"memory": "메모리", "ssd": "로컬 SSD", "partial": "섞임", "remote": "오브젝트 스토리지", "nosample": "표본 없음"}
HI, LO = 0.9, 0.1          # page cache 에 남은 비율이 이 이상이면 메모리, 이 이하면 로컬 SSD
MARGIN_S = 60              # 측정 구간 = 교체 시작 + 사본 버림 지연 + 이 값 부터
MIN_MEM_MIB = 1024
LIMIT_RATIO = 0.8
q = lambda xs, p: sorted(xs)[min(len(xs) - 1, int(len(xs) * p))] if xs else None
f0 = lambda v, u="": "-" if v is None else f"{v:.0f}{u}"
f1 = lambda v, u="": "-" if v is None else f"{v:.1f}{u}"
f2 = lambda v, u="": "-" if v is None else f"{v:.2f}{u}"


def ts(s):
    """RFC 3339 시각(UTC, 소수 초 포함)을 유닉스 초로."""
    m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?", s)
    return dt.datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp() + float(m.group(2) or 0)


def jl(path):
    """JSON 줄 파일. 로그를 다시 받아 겹친 줄은 한 번만 센다."""
    out, seen = [], set()
    try:
        for line in open(path, errors="replace"):
            i = line.find("{")
            if i < 0 or line in seen: continue
            seen.add(line)
            try: out.append(json.loads(line[i:]))
            except ValueError: pass
    except OSError: pass
    return out


def secs(v):
    if isinstance(v, (int, float)): return v / 1e9
    if not isinstance(v, str): return None
    tot, hit = 0.0, False
    for num, unit in re.findall(r"([\d.]+)(h|ms|us|µs|ns|m|s)", v):
        tot += float(num) * {"h": 3600, "m": 60, "s": 1, "ms": 1e-3, "us": 1e-6, "µs": 1e-6, "ns": 1e-9}[unit]; hit = True
    return tot if hit else None


def kv(path):
    d = {}
    try:
        for line in open(path, errors="replace"):
            if "=" in line:
                k, v = line.rstrip("\n").split("=", 1); d.setdefault(k, v)
    except OSError: pass
    return d


def pcache(path):
    """uid -> 시각순 [(센 시각, 남은 바이트, 전체 바이트, 폴더 수정시각)], 그리고 한 바퀴에 걸린 시간들."""
    by, sweeps = {}, []
    try:
        for line in open(path, errors="replace"):
            p = line.split()
            if len(p) == 6 and p[0] == "D":
                m = re.search(r"/snapshots/([^/]+)/local-checkpoint/", p[5])
                if m: by.setdefault(m.group(1), []).append((float(p[1]), int(p[2]), int(p[3]), int(p[4])))
            elif len(p) == 4 and p[0] == "E": sweeps.append(float(p[2]) - float(p[1]))
    except (OSError, ValueError): pass
    return by, sweeps


def devices(path, t0, t1):
    """구간 [t0, t1] 의 장치별 초당 읽기·쓰기(MiB)와 사용률(%). I/O 가 많은 순서."""
    first, last = {}, {}
    try:
        cur, t = None, None
        for line in open(path, errors="replace"):
            p = line.split()
            if not p: continue
            if p[0] == "T": t = float(p[1]); cur = "D"; continue
            if p[0] in ("M", "P", "C"): cur = p[0]; continue
            if cur == "D" and len(p) >= 14 and p[5].isdigit() and t0 <= t <= t1:
                v = (t, int(p[5]), int(p[9]), int(p[12]))
                first.setdefault(p[2], v); last[p[2]] = v
    except OSError: return []
    rows = []
    for k in first:
        if not re.fullmatch(r"(nvme\d+n\d+|vd[a-z]|sd[a-z]+|dm-\d+|md\d+)", k): continue
        d = last[k][0] - first[k][0]
        if d <= 0: continue
        rows.append((k, (last[k][1] - first[k][1]) * 512 / 2**20 / d, (last[k][2] - first[k][2]) * 512 / 2**20 / d, min(100.0, (last[k][3] - first[k][3]) / (d * 10))))
    return sorted(rows, key=lambda r: -(r[1] + r[2]))[:4]


def hostload(path, t0, t1):
    """구간의 CPU 사용률 평균(%), 가용 메모리 최소(MiB), 쓰기 대기(Dirty) 최대(MiB), I/O pressure(some avg10) 최대."""
    c0 = c1 = None; mem = []; dirty = []; psi = []
    try:
        cur, t, seen_io = None, None, False
        for line in open(path, errors="replace"):
            p = line.split()
            if not p: continue
            if p[0] == "T": t = float(p[1]); cur = "D"; seen_io = False; continue
            if p[0] in ("M", "P", "C"): cur = p[0]; continue
            if not (t0 <= t <= t1): continue
            if cur == "C" and p[0] == "cpu":
                v = [int(x) for x in p[1:9]]; c0 = c0 or v; c1 = v
            elif cur == "M" and p[0] == "MemAvailable:": mem.append(int(p[1]) / 1024)
            elif cur == "M" and p[0] == "Dirty:": dirty.append(int(p[1]) / 1024)
            elif cur == "P" and p[0] == "some" and not seen_io:
                seen_io = True; psi.append(float(re.search(r"avg10=([\d.]+)", line).group(1)))
    except OSError: pass
    cpu = None
    if c0 and c1:
        dv = [b - a for a, b in zip(c0, c1)]; tot = sum(dv)
        if tot > 0: cpu = 100 * (tot - dv[3] - dv[4]) / tot
    return cpu, (min(mem) if mem else None), (max(dirty) if dirty else None), (max(psi) if psi else None)


def analyze(d):
    r = {"name": os.path.basename(os.path.normpath(d)), "notes": []}
    run, mr = kv(f"{d}/run.txt"), kv(f"{d}/mix_run.txt")
    plan = (mr.get("plan") or "").split("|")
    if len(plan) >= 9:
        r["stage"], r["n"], r["k"], r["rate"], r["turn_s"], r["atelet"] = plan[0], int(plan[3]), int(plan[4]), float(plan[5]), int(plan[6]), plan[7]
    m = re.search(r"upload_delay_s=(\d+) detach_delay_s=(\d+)", open(f"{d}/mix_run.txt").read() if os.path.exists(f"{d}/mix_run.txt") else "")
    r["upload_s"], r["detach_s"] = (int(m.group(1)), int(m.group(2))) if m else (300, 1800)
    r["spec"] = mr.get("spec", ""); r["sandbox"] = (re.search(r"sandbox_class=(\S+)", r["spec"]) or [0, "?"])[1]
    base = check_run.load(d)
    r["failures"], r["failed_rows"], r["worker_restarts"] = base["failures"], base["failed_rows"], base["worker_restarts"]
    # 자리가 없어 거절된 resume 요청은 부하 도구가 다시 시도한다. 실패가 아니라 측정값이므로 따로 센다
    r["noroom"] = 0
    try:
        import csv
        for row in csv.DictReader(open(f"{d}/failures.csv", errors="replace")):
            if "no worker has room" in (row.get("Error") or ""): r["noroom"] += int(row.get("Occurrences") or 0)
    except (OSError, ValueError): pass
    r["failures_other"] = max(0, r["failures"] - r["noroom"])

    if os.path.exists(f"{d}/NO_FILL.txt") or not os.path.exists(f"{d}/fill_done.txt") or "end" not in run:
        r["verdict"] = "BROKEN"
        r["notes"].append("교체가 시작되지 않았다: " + (open(f"{d}/NO_FILL.txt").read().strip() if os.path.exists(f"{d}/NO_FILL.txt") else "fill_done.txt 또는 run.txt 의 end 가 없다"))
        return r
    t_fill = ts(re.search(r'"time":"([^"]+)"', open(f"{d}/fill_done.txt").read()).group(1)); t_end = ts(run["end"])
    t_meas = t_fill + r["detach_s"] + MARGIN_S
    r["t_fill"], r["t_end"], r["t_meas"] = t_fill, t_end, t_meas
    r["turn_actual_s"], r["meas_s"] = t_end - t_fill, max(0.0, t_end - t_meas)

    ckpt, restores, ops = {}, [], {"upload": [], "detach": []}
    ck_all = []
    for e in jl(f"{d}/atelet_stream.jsonl"):
        msg = e.get("msg"); t = ts(e["time"]) if "time" in e else None
        if msg == "Checkpoint timing breakdown":
            ckpt.setdefault(e.get("ate.actor.uid"), []).append(t)
            if t_fill <= t <= t_end and "error.type" not in e:
                ck_all.append((e.get("ate.actor.checkpoint.duration.worker_checkpoint"), e.get("ate.actor.checkpoint.duration.total")))
        elif msg == "Restore timing breakdown":
            restores.append(dict(e, _t=t))
        elif msg == "Snapshot operation finished" and e.get("op") in ops and t_fill <= t <= t_end:
            ops[e["op"]].append(secs(e.get("elapsed")))
    for v in ckpt.values(): v.sort()
    samples, sweeps = pcache(f"{d}/pcache_each.log")
    keys = {u: [s[0] for s in v] for u, v in samples.items()}

    rows = []   # (시작 시각, 읽은 곳, 대기 시간, atelet total, worker_restore, download, 남은 비율, 표본 나이, 남은 바이트, 전체 바이트)
    errs = 0
    for e in restores:
        tot = e.get("ate.actor.restore.duration.total") or 0.0
        t1 = e["_t"]; t0 = t1 - tot
        if not (t_fill <= t0 <= t_end): continue
        if "error.type" in e: errs += 1; continue
        uid = e.get("ate.actor.uid"); kind = e.get("ate.snapshot.kind")
        cs = ckpt.get(uid, []); i = bisect.bisect_right(cs, t0) - 1
        t_ck = cs[i] if i >= 0 else None
        idle = t0 - t_ck if t_ck is not None else None
        frac = age = res = size = None
        if kind != "local": src = "remote"
        else:
            src = "nosample"
            ks = keys.get(uid, []); j = bisect.bisect_right(ks, t0) - 1
            if j >= 0 and (t_ck is None or ks[j] >= t_ck):
                # 같은 바퀴에 그 Agent 의 폴더가 둘이면(옛 사본이 아직 안 지워짐) 수정시각이 가장 늦은 것이 이번에 읽을 사본이다
                same = [s for s in samples[uid][max(0, j - 3):j + 1] if ks[j] - s[0] < 1.0]
                _, res, size, _ = max(same, key=lambda s: s[3])
                frac = res / size if size else 0.0; age = t0 - ks[j]
                src = "memory" if frac >= HI else "ssd" if frac <= LO else "partial"
        rows.append((t0, src, idle, tot, e.get("ate.actor.restore.duration.worker_restore"), e.get("ate.actor.restore.duration.download"), frac, age, res, size))
    rows.sort()
    r["restore_errors"] = errs
    r["resumes"] = len(rows)
    r["swap_per_s"] = len(rows) / r["turn_actual_s"] if r["turn_actual_s"] > 0 else None
    meas = [x for x in rows if x[0] >= t_meas]
    r["resumes_meas"] = len(meas)
    r["meas_valid"] = r["meas_s"] >= 120 and len(meas) >= 20
    use = meas if r["meas_valid"] else rows       # 측정 구간이 없으면 교체 구간 전체를 쓰고 그 사실을 적는다
    r["basis"] = "meas" if r["meas_valid"] else "all"
    for name, xs in (("all", rows), ("use", use)):
        for s in SRC:
            r[f"{name}_{s}"] = sum(1 for x in xs if x[1] == s)
    for s in SRC:
        xs = [x for x in use if x[1] == s]
        r[f"idle_p50_{s}"], r[f"idle_p95_{s}"] = q([x[2] for x in xs if x[2] is not None], .5), q([x[2] for x in xs if x[2] is not None], .95)
        r[f"tot_p50_{s}"], r[f"tot_p95_{s}"] = q([x[3] * 1000 for x in xs], .5), q([x[3] * 1000 for x in xs], .95)
        r[f"wr_p50_{s}"], r[f"wr_p95_{s}"] = q([x[4] * 1000 for x in xs if x[4] is not None], .5), q([x[4] * 1000 for x in xs if x[4] is not None], .95)
        r[f"dl_p50_{s}"], r[f"dl_p95_{s}"] = q([x[5] * 1000 for x in xs if x[5]], .5), q([x[5] * 1000 for x in xs if x[5]], .95)
    loc = [x for x in use if x[6] is not None]
    r["frac_p10"], r["frac_p50"], r["frac_p90"] = (q([x[6] * 100 for x in loc], p) for p in (.1, .5, .9))
    r["frac_bytes"] = 100 * sum(x[8] for x in loc) / sum(x[9] for x in loc) if loc and sum(x[9] for x in loc) else None
    r["snap_mib_p50"] = q([x[9] / 2**20 for x in loc], .5)
    r["age_p50"], r["age_p95"] = q([x[7] for x in loc], .5), q([x[7] for x in loc], .95)
    r["sweep_p50"], r["sweep_max"], r["sweeps"] = q(sweeps, .5), (max(sweeps) if sweeps else None), len(sweeps)
    # 시간에 따른 변화: 교체 구간을 여섯 조각으로
    r["buckets"] = []
    step = r["turn_actual_s"] / 6 if r["turn_actual_s"] > 0 else 1
    for b in range(6):
        xs = [x for x in rows if t_fill + b * step <= x[0] < t_fill + (b + 1) * step or (b == 5 and x[0] == t_end)]
        r["buckets"].append((b * step, (b + 1) * step, len(xs), [sum(1 for x in xs if x[1] == s) for s in SRC]))
    col = lambda i: [x[i] * 1000 for x in ck_all if x[i] is not None]
    r["suspends"] = len(ck_all)
    r["ck_worker_p50"], r["ck_worker_p95"], r["ck_total_p50"], r["ck_total_p95"] = q(col(0), .5), q(col(0), .95), q(col(1), .5), q(col(1), .95)
    for k in ("upload", "detach"):
        xs = [x for x in ops[k] if x is not None]
        r[f"{k}_ops"], r[f"{k}_p50"], r[f"{k}_p95"] = len(xs), q(xs, .5), q(xs, .95)
    r["devices"] = devices(f"{d}/proc_1s.txt", t_fill, t_end)
    r["cpu"], r["mem_min"], r["dirty_max"], r["psi_io"] = hostload(f"{d}/proc_1s.txt", t_fill, t_end)
    try: stats = {x["name"]: x for x in json.load(open(f"{d}/stats.json"))["stats"]}
    except (OSError, ValueError, KeyError): stats = {}
    r["locust"] = [(n, x["num_requests"], x["num_failures"], x["median_response_time"], x.get("response_time_percentile_0.95"))
                   for n, x in sorted(stats.items()) if n != "Aggregated" and not n.startswith("Create")]
    wakes = stats.get("TimeToWake", {}).get("num_requests")
    r["log_cover"] = len(rows) / (wakes - r.get("k", 0)) if wakes and wakes - r.get("k", 0) > 0 else None

    # 판정
    v = "OK"; N = r["notes"]
    seen = [KO[s] for s in ("memory", "ssd", "remote") if r[f"use_{s}"]]
    r["seen"] = seen
    if len(rows) < 5: v = "BROKEN"; N.append(f"교체 구간의 resume 기록이 {len(rows)}건뿐이다")
    elif (r["mem_min"] is not None and r["mem_min"] < MIN_MEM_MIB) or r["worker_restarts"] > 0:
        v = "RESOURCE"
        if r["worker_restarts"] > 0: N.append(f"Worker pod 재시작 {r['worker_restarts']}회")
        if r["mem_min"] is not None and r["mem_min"] < MIN_MEM_MIB: N.append(f"가용 메모리 최소 {r['mem_min']:.0f} MiB (< {MIN_MEM_MIB})")
    else:
        if r.get("rate") and r["swap_per_s"] < LIMIT_RATIO * r["rate"]:
            v = "LIMIT"; N.append(f"실제 교체 초당 {r['swap_per_s']:.2f}회 < 목표 {r['rate']:g}회의 {LIMIT_RATIO:.0%}")
        chk = []
        if not r["meas_valid"]: chk.append(f"측정 구간이 없다(교체 {r['turn_actual_s']:.0f}초, 사본 버림 지연 {r['detach_s']}초). 비율은 교체 구간 전체의 값이고, 오브젝트 스토리지 비율은 실제보다 낮게 나온다")
        if r["failures_other"]: chk.append(f"실패한 요청 {r['failures_other']}건 (자리 없음 거절 제외. 요청별 실패 수: " + ", ".join(r["failed_rows"]) + ")")
        if errs: chk.append(f"실패한 복원 {errs}건")
        if r["log_cover"] is not None and r["log_cover"] < 0.8: chk.append(f"atelet 로그에서 받은 resume 이 부하 도구가 센 수의 {r['log_cover']:.0%}다. 로그가 빠졌을 수 있다")
        tot = len(use)
        if tot and r["use_nosample"] / tot > 0.3: chk.append(f"표본 없음이 {r['use_nosample'] / tot:.0%}다. page cache 를 세는 주기(한 바퀴 {f1(r['sweep_p50'])}초)가 대기 시간에 비해 길다")
        if chk:
            N += chk
            if v == "OK": v = "CHECK"
    r["verdict"] = v
    return r


def write_case(d, r):
    keys = ["stage", "n", "k", "rate", "turn_s", "atelet", "upload_s", "detach_s", "sandbox", "turn_actual_s", "meas_s", "basis", "resumes", "resumes_meas", "swap_per_s",
            "failures", "failures_other", "noroom", "restore_errors", "worker_restarts", "log_cover", "frac_p10", "frac_p50", "frac_p90", "frac_bytes", "snap_mib_p50", "age_p50", "age_p95", "sweep_p50", "sweep_max",
            "suspends", "ck_worker_p50", "ck_worker_p95", "ck_total_p50", "ck_total_p95", "upload_ops", "upload_p50", "upload_p95", "detach_ops", "detach_p50", "detach_p95",
            "cpu", "mem_min", "dirty_max", "psi_io"]
    keys += [f"{a}_{s}" for a in ("all", "use", "idle_p50", "idle_p95", "tot_p50", "tot_p95", "wr_p50", "wr_p95", "dl_p50", "dl_p95") for s in SRC]
    L = [f"VERDICT={r['verdict']}", "notes=" + " / ".join(r["notes"]), "seen=" + ",".join(r.get("seen", []))]
    L += [f"{k}={r[k]}" for k in keys if k in r]
    L += [f"device{i}={n} read_mib_s={a:.1f} write_mib_s={b:.1f} util_pct={u:.0f}" for i, (n, a, b, u) in enumerate(r.get("devices", []))]
    open(f"{d}/mix_case.txt", "w").write("\n".join(L) + "\n")


def case_md(r):
    L = [f"### {r['name']}  (판정 {r['verdict']})", ""]
    if r["notes"]: L += ["- 메모: " + " / ".join(r["notes"])]
    if "t_fill" not in r: return L + [""]
    basis = "측정 구간(교체 시작 + 사본 버림 지연 + 60초 이후)" if r["basis"] == "meas" else "교체 구간 전체(측정 구간 없음)"
    L += [f"- 조건: 전체 {r.get('n')}개, 실행 중 {r.get('k')}개, 목표 초당 {r.get('rate'):g}회, sandbox {r['sandbox']}, upload 지연 {r['upload_s']}초, 사본 버림 지연 {r['detach_s']}초",
          f"- 배포: {r['spec']}",
          f"- 교체 구간 {r['turn_actual_s']:.0f}초, 그 가운데 측정 구간 {r['meas_s']:.0f}초. 교체 구간의 resume {r['resumes']}건(초당 {f2(r['swap_per_s'])}회), 측정 구간의 resume {r['resumes_meas']}건",
          f"- 세 곳 가운데 나온 곳: {', '.join(r['seen']) or '없음'}",
          f"- 자리가 없어 거절된 resume 요청 {r['noroom']}건(부하 도구가 다시 시도한다. 실행 전체), 그 밖의 실패한 요청 {r['failures_other']}건, 실패한 복원 {r['restore_errors']}건", "",
          f"**읽은 곳별 resume** ({basis})", "",
          "| 읽은 곳 | 건수 | 비율 | 대기 시간 p50 / p95 (초) | atelet 복원 전체 p50 / p95 (ms) | Worker 복원 p50 / p95 (ms) | download p50 / p95 (ms) |", "|---|---|---|---|---|---|---|"]
    tot = sum(r[f"use_{s}"] for s in SRC) or 1
    for s in SRC:
        c = r[f"use_{s}"]
        L.append(f"| {KO[s]} | {c} | {100 * c / tot:.0f}% | {f0(r[f'idle_p50_{s}'])} / {f0(r[f'idle_p95_{s}'])} | {f0(r[f'tot_p50_{s}'])} / {f0(r[f'tot_p95_{s}'])} | {f0(r[f'wr_p50_{s}'])} / {f0(r[f'wr_p95_{s}'])} | {f0(r[f'dl_p50_{s}'])} / {f0(r[f'dl_p95_{s}'])} |")
    L += ["", "- atelet 복원 시간은 요청에 응답할 때까지의 시간이다. Substrate 기본 설정은 snapshot 을 다 읽기 전에 응답하므로, 로컬 SSD 읽기의 부담은 아래 장치 표의 읽기량과 사용률에서 본다.",
          f"- 로컬 사본으로 복원한 resume 의 직전 page cache 잔류 비율: p10 {f0(r['frac_p10'], '%')}, p50 {f0(r['frac_p50'], '%')}, p90 {f0(r['frac_p90'], '%')}. 바이트 기준 {f0(r['frac_bytes'], '%')}. snapshot 크기 중앙값 {f0(r['snap_mib_p50'])} MiB",
          f"- 표본과 resume 사이의 시간 p50 / p95: {f1(r['age_p50'])} / {f1(r['age_p95'])}초. page cache 를 한 바퀴 세는 데 걸린 시간 p50 / 최대: {f2(r['sweep_p50'])} / {f2(r['sweep_max'])}초 ({r['sweeps']}바퀴)", "",
          "**시간에 따른 변화** (교체 구간을 여섯 조각으로. 교체 구간 전체)", "",
          "| 구간 (초) | resume | 메모리 | 로컬 SSD | 섞임 | 오브젝트 스토리지 | 표본 없음 |", "|---|---|---|---|---|---|---|"]
    for a, b, n, cs in r["buckets"]: L.append(f"| {a:.0f}~{b:.0f} | {n} | " + " | ".join(str(c) for c in cs) + " |")
    L += ["", "**suspend, upload, 사본 버림** (교체 구간)", "",
          f"- suspend {r['suspends']}건. Worker 저장 p50 / p95: {f0(r['ck_worker_p50'])} / {f0(r['ck_worker_p95'])} ms, atelet 전체 p50 / p95: {f0(r['ck_total_p50'])} / {f0(r['ck_total_p95'])} ms",
          f"- upload 작업 {r['upload_ops']}건, p50 / p95: {f1(r['upload_p50'])} / {f1(r['upload_p95'])}초. 사본 버림 작업 {r['detach_ops']}건, p50 / p95: {f2(r['detach_p50'])} / {f2(r['detach_p95'])}초", "",
          "**장치와 서버 부하** (교체 구간)", "", "| 장치 | 읽기 (MiB/s) | 쓰기 (MiB/s) | 사용률 (%) |", "|---|---|---|---|"]
    L += [f"| {n} | {a:.1f} | {b:.1f} | {u:.0f} |" for n, a, b, u in r["devices"]] or ["| - | - | - | - |"]
    L += ["", f"- CPU 사용률 평균 {f0(r['cpu'], '%')}, 가용 메모리 최소 {f0(r['mem_min'])} MiB, 쓰기 대기(Dirty) 최대 {f0(r['dirty_max'])} MiB, I/O pressure(some avg10) 최대 {f1(r['psi_io'])}",
          "- 장치 값은 장치 전체의 값이다. 같은 장치를 쓰는 다른 작업이 있으면 함께 들어간다.", "",
          "**부하 도구가 잰 요청** (실행 전체. 등록과 채우기 때의 요청도 들어 있다)", "", "| 요청 | 건수 | 실패 | p50 (ms) | p95 (ms) |", "|---|---|---|---|---|"]
    L += [f"| {n} | {c} | {f} | {f0(a)} | {f0(b)} |" for n, c, f, a, b in r["locust"]]
    return L + [""]


def cmd_case(d):
    r = analyze(d)
    write_case(d, r)
    open(f"{d}/mix_case.md", "w").write("\n".join(case_md(r)) + "\n")
    print(f"VERDICT={r['verdict']}  run={r['name']}")
    for n in r["notes"]: print("  note:", n)
    if "t_fill" in r:
        tot = sum(r[f"use_{s}"] for s in SRC) or 1
        print("  읽은 곳(" + ("측정 구간" if r["basis"] == "meas" else "교체 구간 전체") + "): " + ", ".join(f"{KO[s]} {r[f'use_{s}']}건({100 * r[f'use_{s}'] / tot:.0f}%)" for s in SRC))
        print(f"  교체 초당 {f2(r['swap_per_s'])}회 (목표 {r.get('rate')}), 자세한 표: {d}/mix_case.md")
    return 0 if r["verdict"] not in ("BROKEN", "RESOURCE") else 2


def cmd_report(root, names):
    L = ["# 혼합 경로 평가 결과", "", "이 파일은 `scripts/mix.sh report` 가 실행 폴더의 파일에서 만든 것이다. 숫자를 손으로 고치지 않는다.", "",
         "## 실행별 요약", "",
         "| 실행 | 판정 | 전체 / 실행 중 | 목표 → 실제 교체 (초당) | 메모리 | 로컬 SSD | 섞임 | 오브젝트 스토리지 | 표본 없음 | 기준 구간 |", "|---|---|---|---|---|---|---|---|---|---|"]
    body = []
    for n in names:
        d = f"{root}/runs/{n}"; c = kv(f"{d}/mix_case.txt")
        if not c: L.append(f"| {n} | 실행 안 함 | - | - | - | - | - | - | - | - |"); continue
        if c.get("VERDICT") == "SKIPPED" or "use_memory" not in c:
            L.append(f"| {n} | {c.get('VERDICT')} | - | - | - | - | - | - | - | {c.get('notes', '')} |"); continue
        tot = sum(int(c[f"use_{s}"]) for s in SRC) or 1
        pc = lambda s: f"{100 * int(c[f'use_{s}']) / tot:.0f}%"
        L.append(f"| {n} | {c['VERDICT']} | {c.get('n')} / {c.get('k')} | {c.get('rate')} → {float(c['swap_per_s']):.2f} | {pc('memory')} | {pc('ssd')} | {pc('partial')} | {pc('remote')} | {pc('nosample')} | {'측정 구간' if c.get('basis') == 'meas' else '교체 구간 전체'} |")
        try: body += open(f"{d}/mix_case.md").read().rstrip().split("\n") + [""]
        except OSError: pass
    L += ["", "- 판정: OK 정상 / LIMIT 실제 교체 수가 목표의 80% 미만(그 조건의 처리 한계에 닿았다는 측정 결과) / CHECK 실행은 됐지만 조건이나 기록에 확인할 것이 있다(실행별 메모) / RESOURCE 서버 자원이 위험했다 / BROKEN 실행 불량 / SKIPPED 자원이 모자라 건너뜀",
          "- 기준 구간이 '교체 구간 전체'인 실행은 로컬 사본이 지워지는 시간보다 짧게 돈 것이다. 오브젝트 스토리지 비율이 실제보다 낮다.", "",
          "## 실행별 상세", ""] + body
    L += ["## 이 결과로 말할 수 없는 것", "",
          "- M_dry 와 M_small 은 배관 점검이다. upload 와 사본 버림을 앞당겼으므로 비율과 시간은 측정값으로 쓰지 않는다.",
          "- 읽은 곳은 resume 직전의 page cache 잔류 비율로 가린 것이다. 표본을 센 뒤 resume 까지의 사이에 page cache 가 바뀌었을 수 있다(실행별 '표본과 resume 사이의 시간').",
          "- atelet 복원 시간은 응답할 때까지의 시간이다. snapshot 을 온전히 다 읽은 시각은 이 표에 없다.",
          "- 교체 방식은 suspend/resume 할 Agent 를 무작위로 고른다. 실제 서비스의 사용 패턴과 같지 않다.",
          "- 오브젝트 스토리지는 같은 서버 안에서 돈다. 네트워크 대역폭과 지연은 들어 있지 않다.", ""]
    open(f"{root}/MIX.md", "w").write("\n".join(L))
    print(f"saved: {root}/MIX.md")
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "case": sys.exit(cmd_case(sys.argv[2]))
    if len(sys.argv) >= 4 and sys.argv[1] == "report": sys.exit(cmd_report(sys.argv[2], sys.argv[3:]))
    sys.exit(__doc__)
