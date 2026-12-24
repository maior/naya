"""Times whole processes on one core. python3 bench.py ROUNDS TITLE PROGRAM..."""
import json, os, statistics as st, subprocess, sys, time

rounds, title, programs = int(sys.argv[1]), sys.argv[2], sys.argv[3:]
os.sched_setaffinity(0, {2})
want, times = None, {p: [] for p in programs}
for r in range(rounds + 2):
    for k in range(len(programs)):
        p = programs[(r + k) % len(programs)]
        t = time.perf_counter_ns()
        got = subprocess.run([p], capture_output=True, check=True).stdout
        t = time.perf_counter_ns() - t
        want = want or got
        assert got == want, f"{p} printed {got}, not {want}"
        if r >= 2:
            times[p].append(t / 1e6)
cpu = next(l.split(":")[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name"))
lines = [cpu, want.decode().strip()]
for p in programs:
    v = times[p]
    lines.append(f"{os.path.basename(p)}: median {st.median(v):.1f} ms, {min(v):.1f} to {max(v):.1f}")
print("\n".join(lines))
print(f"::notice title={title}::" + "%0A".join(lines))
print(json.dumps(times))
