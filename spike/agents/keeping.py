"""Does the keeper see what goes wrong, and is it quiet when nothing does?  python3 keeping.py OUT

The 24 faults of ab2/ and ab3/: 100 usual requests, then 45 faults, each with a usual one between. A fault is shown when the picture holds
a group for it, and told when the keeper speaks up. Then 10,000 usual requests with their usual refusals, in four runs:
every time it speaks up there is a false alarm. (Not in two runs: after 2,880 requests the rooms are booked for all days, half of the
bookings are refused, and the keeper is right to say so.) The servers are those of ab2/."""
import http.client
import importlib.util
import json
import os
import random
import re
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import keeper

BEFORE, FAULTS, USUAL, EVERY = 100, 45, 2500, 100


def cases(folder):
    spec = importlib.util.spec_from_file_location(folder, HERE / folder / "cases.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def run(exe, file, requests):
    """Send what requests(send) asks for; the keeper's last look at the record."""
    p = subprocess.Popen([str(exe)], stderr=subprocess.PIPE, text=True, env={**os.environ, "NAYA_EVENTS": str(file)})
    line = http.client.HTTPConnection("127.0.0.1", int(re.search(r":(\d+) ", p.stderr.readline())[1]), timeout=20)

    def send(method, path, body=None, site=None):
        line.request(method, path, body, {"Origin": site, "Sec-Fetch-Site": "cross-site"} if site else {})
        r = line.getresponse()
        return r.status, r.read()
    try:
        requests(send)
    finally:
        line.close()
        p.send_signal(signal.SIGTERM)
        p.wait(10)


def fault(exes, out, folder, case):
    m = cases(folder)
    server, make = m.CASES[case][0], m.CASES[case][-1]
    file = out / f"{folder}-{case}.events"
    file.unlink(missing_ok=True)

    def requests(send):
        r = random.Random(case)
        for k in range(BEFORE + FAULTS):
            send(*m.usual(server, k, r))
            number = None
            for method, path, *more in make(k - BEFORE, r) if k >= BEFORE else []:
                status, said = send(method, path.replace("{id}", str(number)), *more)
                if path == "/parcels" and status == 201:
                    number = json.loads(said)["id"]
    run(exes[server], file, requests)
    groups = keeper.Keeper(HERE / "ab2" / f"{server}.naya", file).look()["groups"]
    top = max(groups, key=lambda g: (g["alarm"], g["count"]))
    return f"{folder} {case}: {'told' if top['alarm'] else 'shown' if top['count'] >= 10 else 'MISSED'}, {top['count']} x {top['event']} {top['status']} {top['address']} {top['line']} {top['code']}, alarms {sum(g['alarm'] for g in groups)}"


def early(exes, out, how):
    """All that is ordered is refused: from the first request of a server on, or as one request in EVERY among others that go well."""
    file, asked = out / f"early-{how}.events", EVERY if how == "rare" else 1
    file.unlink(missing_ok=True)

    def requests(send):
        m, r = cases("ab2"), random.Random(3)
        for k in range(40 if how == "rare" else 0):  # some orders go well before
            send(*m.usual("parcels", k, r))
        for k in range(20 * asked):
            send("POST", "/parcels", "{") if k % asked == 0 else send("GET", "/parcels")
    run(exes["parcels"], file, requests)
    (g,) = [g for g in keeper.Keeper(HERE / "ab2" / "parcels.naya", file).look()["groups"] if g["address"] == "POST /parcels" and g["all"]] or [None]
    return f"early {how}: " + (f"told, {g['count']} x {g['address']}" if g else "MISSED")


def usual(exes, out, server, seed):
    m, r, file = cases("ab2"), random.Random(seed), out / f"{server}-usual-{seed}.events"
    file.unlink(missing_ok=True)

    def requests(send):
        for k in range(USUAL):
            send(*m.usual(server, k, r))
    run(exes[server], file, requests)
    s = keeper.Keeper(HERE / "ab2" / f"{server}.naya", file).look()
    return f"{server}: {s['answered']} usual requests, {sum(g['count'] for g in s['groups'])} written down in {len(s['groups'])} groups, false alarms {[(g['event'], g['line'], g['count']) for g in s['groups'] if g['alarm']]}"


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    exes = {}
    for name in ("booking", "parcels"):
        subprocess.run([sys.executable, str(HERE.parent / "naya/naya.py"), "exe", str(HERE / "ab2" / f"{name}.naya"), "--out", str(out / name)], check=True, capture_output=True)
        exes[name] = (out / name / name).resolve()
    with ThreadPoolExecutor(4) as ex:
        jobs = [ex.submit(fault, exes, out, f, c) for f in ("ab2", "ab3") for c in cases(f).CASES] + [ex.submit(usual, exes, out, s, seed) for s in exes for seed in (1, 2)] + [ex.submit(early, exes, out, how) for how in ("start", "rare")]
        for j in jobs:
            print(j.result(), flush=True)
