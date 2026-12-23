"""Independent models of the requirements of each change (after version), one function per change: stdin text -> stdout.

Written from the `// req` comments, on purpose with other methods than the Naya programs (exact fractions, day-by-day or
minute-by-minute counting, whole-tuple sort keys), so that agreement means something."""
from collections import OrderedDict, defaultdict
from fractions import Fraction as F
from math import floor


def rows(text):
    return [line.split() for line in text.splitlines() if line.strip()]


def out(lines):
    return "".join(f"{x}\n" for x in lines)


def m01(text):
    shows, o = OrderedDict(), []

    def free(s):
        return s["seats"] - sum(n for _, n in s["ok"])

    def promote(t, s):
        while s["wait"] and s["wait"][0][1] <= free(s):
            p = s["wait"].pop(0)
            s["ok"].append(p)
            o.append(f"승급 {t} {p[0]} {p[1]}")

    for c, t, *a in rows(text):
        if c == "show":
            shows[t] = {"seats": int(a[0]), "price": int(a[1]), "ok": [], "wait": [], "fee": 0}
            continue
        s = shows[t]
        queue = sum(n for _, n in s["wait"])  # as the request arrives
        given = None
        if c == "book":
            p = [a[0], int(a[1])]
            fits = not s["wait"] and p[1] <= free(s)
            s["ok" if fits else "wait"].append(p)
            o.append(f"{'확정' if fits else '대기'} {t} {p[0]} {p[1]}")
        elif c == "ask":
            fits = not s["wait"] and int(a[0]) <= free(s)
            o.append(f"가능 {t} {free(s)}" if fits else f"불가 {t} {queue}")
        elif c == "extend":
            s["seats"] += int(a[0])
            o.append(f"증석 {t} {s['seats']}")
        elif c == "cancel":
            given = 0
            for k in ("ok", "wait"):
                for p in list(s[k]):
                    if p[0] == a[0]:
                        s[k].remove(p)
                        o.append(f"취소 {t} {p[0]} {p[1]}")
                        given = p[1] if k == "ok" else 0
        elif c == "shrink":
            p = next(p for p in s["ok"] if p[0] == a[0])
            given, p[1] = p[1] - int(a[1]), int(a[1])
            o.append(f"축소 {t} {p[0]} {p[1]}")
        if given:
            s["fee"] += floor(F(20, 100) * s["price"] * max(0, given - queue))
        if c in ("extend", "cancel", "shrink"):
            promote(t, s)
    for t, s in shows.items():
        n = sum(x for _, x in s["ok"])
        o.append(f"[{t}] 좌석 {n}/{s['seats']} 매출 {n * s['price']}")
        for label, k in (("확정", "ok"), ("대기", "wait")):
            o.append(f"  {label} " + (" ".join(f"{a}({b})" for a, b in s[k]) or "없음"))
        if s["fee"]:
            o.append(f"  수수료 {s['fee']}")
    return out(o)


def m02(text):
    emp, o, settle = OrderedDict(), [], False

    def tax(total, n):
        lo, hi = 1200000 * n, 4000000 * n
        return floor(F(6, 100) * min(total, lo) + F(15, 100) * max(0, min(total, hi) - lo) + F(24, 100) * max(0, total - hi))

    for c, *a in rows(text):
        if c == "settle":
            settle = True
        elif c == "emp":
            emp[a[0]] = {"wage": int(a[1]), "bonus": 0, "slips": []}
        elif c == "raise":
            emp[a[0]]["wage"] = int(a[1])
        elif c == "bonus":
            emp[a[0]]["bonus"] += int(a[1])
        else:
            e = emp[a[0]]
            g = floor(e["wage"] * (int(a[1]) + F(3, 2) * int(a[2]))) + e["bonus"]
            e["bonus"] = 0
            p = floor(F(45, 1000) * min(g, 5900000) / 10) * 10
            past = e["slips"]
            if settle:
                due = tax(g + sum(s[0] for s in past), len(past) + 1)
                t = due - sum(s[2] for s in past)
                loc = floor(F(due, 100)) * 10 - sum(s[3] for s in past)
            else:
                t = tax(g, 1)
                loc = floor(F(t, 100)) * 10
            past.append((g, p, t, loc))
            o.append(f"{a[0]} {len(past)}월차 지급 {g} 연금 {p} 소득세 {t} 지방세 {loc} 실수령 {g - p - t - loc}")
    tot = [0] * 4
    for n, e in emp.items():
        s = [sum(x[i] for x in e["slips"]) for i in range(4)]
        tot = [x + y for x, y in zip(tot, s)]
        o.append(f"합계 {n} 지급 {s[0]} 연금 {s[1]} 소득세 {s[2]} 지방세 {s[3]}")
    o.append(f"납부 연금 {tot[1]} 소득세 {tot[2]} 지방세 {tot[3]}")
    return out(o)


def m03(text):
    units, sold, o = OrderedDict(), defaultdict(list), []  # one entry per unit in stock: its (lot, price)
    lot = 0
    for c, *a in rows(text):
        if c == "in":
            lot += 1
            units.setdefault(a[0], []).extend([(lot, int(a[2]))] * int(a[1]))
        elif c == "out":
            q, have = int(a[1]), units.get(a[0], [])
            if q > len(have):
                o.append(f"부족 {a[0]} 요청 {q} 재고 {len(have)}")
            else:
                sold[a[0]] += have[:q]
                units[a[0]] = have[q:]
                o.append(f"출고 {a[0]} {q} 원가 {sum(p for _, p in have[:q])}")
        elif c == "loss":
            have = units.get(a[0], [])
            gone = have[:int(a[1])]
            if have:
                units[a[0]] = have[int(a[1]):]
            o.append(f"폐기 {a[0]} {len(gone)} 손실 {sum(p for _, p in gone)}")
        elif c == "show":
            groups = OrderedDict()
            for u in units.get(a[0], []):
                groups[u] = groups.get(u, 0) + 1
            o.append(f"묶음 {a[0]} " + (" ".join(f"{n}@{p}" for (_, p), n in groups.items()) or "없음"))
        elif c == "order":
            need = defaultdict(int)
            for w in a[1:]:
                need[w.split(":")[0]] += int(w.split(":")[1])
            if any(n > len(units.get(i, [])) for i, n in need.items()):
                o.append(f"주문 {a[0]} 취소")
                continue
            cost = 0
            for i, n in need.items():
                cost += sum(p for _, p in units[i][:n])
                sold[i] += units[i][:n]
                units[i] = units[i][n:]
            o.append(f"주문 {a[0]} 원가 {cost}")
    for i in sorted(units):
        u, s = units[i], sold[i]
        o.append(f"{i} 재고 {len(u)} 금액 {sum(p for _, p in u)} 판매 {len(s)} 원가 {sum(p for _, p in s)}")
    return out(o)


def m04(text):
    days, plans, subs, seats, pct, credit, o = 30, OrderedDict(), [], {}, {}, defaultdict(int), []
    for c, *a in rows(text):
        if c == "month":
            days = int(a[0])
        elif c == "plan":
            plans[a[0]] = int(a[1])
        elif c == "sub":
            subs.append((a[0], a[1], int(a[2]), int(a[3]), int(a[4])))
        elif c == "seats":
            seats[a[0], a[1], int(a[2])] = int(a[3])
        elif c == "coupon":
            pct[a[0], a[1]] = int(a[2])
        elif c == "credit":
            credit[a[0]] += int(a[1])

    def seat_days(s):
        who, plan, lo, hi, n = s
        total = 0
        for d in range(lo, min(hi, days) + 1):
            past = [x for x in range(lo, d + 1) if (who, plan, x) in seats]
            total += seats[who, plan, max(past)] if past else n
        return total

    tot = [0, 0, 0]
    for who in OrderedDict.fromkeys(s[0] for s in subs):
        o.append(who)
        supply = 0
        for s in (s for s in subs if s[0] == who):
            exact, off = F(plans[s[1]] * seat_days(s), days), pct.get(s[:2], 0)
            line = f"  {s[1]} {s[2]}-{s[3]} 인원일 {seat_days(s)} 요금 {floor(exact)}"
            cut = floor(exact * F(100 - off, 100))
            o.append(line + (f" 할인 {off}% 할인가 {cut}" if off else ""))
            supply += cut
        vat = floor(F(supply, 10))
        due = supply + vat
        if due < 1000:
            o.append(f"  소액 {due} 청구 안 함")
            tot[2] += due
            continue
        tot[0] += supply
        tot[1] += vat
        o.append(f"  공급가 {supply} 세액 {vat} 청구 {due}")
        if credit[who]:
            c = min(credit[who], due)
            o.append(f"  크레딧 사용 {c} 남음 {credit[who] - c} 납부 {due - c}")
    for p in plans:
        mine = [s for s in subs if s[1] == p]
        if mine:
            o.append(f"요금제 {p} 계약 {len(mine)} 인원일 {sum(map(seat_days, mine))}")
    o.append(f"합계 공급가 {tot[0]} 세액 {tot[1]} 미청구 {tot[2]}")
    return out(o)


def m05(text):
    def t(s):
        h, m = s.split(":")
        return int(h) * 60 + int(m)

    ls, where, legs, o = [], {}, {}, []
    for c, *a in rows(text):
        if c == "class":
            ls.append(("월화수목금".index(a[3]), t(a[4]), len(ls), t(a[5]), a[0], a[1], a[2]))
        elif c == "room":
            where[a[0]] = a[1]
        elif c == "travel":
            legs[frozenset(a[:2])] = int(a[2])
    s = sorted(ls)
    pairs = [(a, b) for i, a in enumerate(s) for b in s[i + 1:] if a[0] == b[0]]
    hit = [(a, b) for a, b in pairs if b[1] < a[3]]
    o += [f"교사충돌 {a[5]} {a[4]} {b[4]}" for a, b in hit if a[5] == b[5]]
    o += [f"교실충돌 {a[6]} {a[4]} {b[4]}" for a, b in hit if a[6] == b[6]]
    for a, b in pairs:
        if a[5] == b[5] and b[1] >= a[3]:
            ha, hb = where.get(a[6]), where.get(b[6])
            walk = 0 if ha is None or hb is None or ha == hb else legs.get(frozenset((ha, hb)), 0)
            if a[3] + walk > b[1]:
                o.append(f"이동부족 {a[5]} {a[4]} {b[4]} {a[3] + walk - b[1]}분")
    n = len(o)
    for who in sorted({x[5] for x in ls}):
        own = [x for x in ls if x[5] == who]
        o.append(f"{who} 수업 {len(own)}개 {len({x[0] for x in own})}일 {sum(x[3] - x[1] for x in own)}분")
    for r in sorted({x[6] for x in ls}):
        busy = {(x[0], m) for x in ls if x[6] == r for m in range(x[1], x[3])}
        o.append(f"교실 {r} 사용 {len(busy)}분")
    return out([*o, f"충돌 {n}건"])


def m06(text):
    fee, ps, o, total = {"시내": 0, "시외": 1000, "제주": 3000, "도서": 5000}, [], [], 0
    for _, who, day, region, g, w, d, h in rows(text):
        ps.append((len(ps) + 1, who, int(day), region, max(int(g), int(w) * int(d) * int(h) // 6)))
    for who in OrderedDict.fromkeys(p[1] for p in ps):
        own = [p for p in ps if p[1] == who]
        o.append(f"{who} {len(own)}개")
        base = extra = plain = 0
        for p in own:
            b = 4000
            left = p[4] - 2000
            while left > 0:
                b, left = b + 500, left - 1000
            group = [q for q in own if q[2:4] == p[2:4]]
            e = fee[p[3]] if min(group, key=lambda q: (-q[4], q[0])) == p else 0
            o.append(f"  #{p[0]} {p[2]}일 {p[3]} {p[4]}g 기본 {b} 추가 {e}")
            base, extra, plain = base + b, extra + e, plain + fee[p[3]]
        cut = floor(F(base, 10)) if len(own) >= 5 else 0
        days = [p[2] for p in own]
        pick = sum(2000 for d in set(days) if days.count(d) < 3)
        o.append(f"  기본 {base} 추가 {extra} 할인 {cut} 수거 {pick} 합계 {base + extra - cut + pick}")
        if plain > extra:
            o.append(f"  합배송 절감 {plain - extra}")
        total += base + extra - cut + pick
    for r in fee:
        ws = [p[4] for p in ps if p[3] == r]
        if ws:
            o.append(f"{r} {len(ws)}개 {sum(ws)}g")
    return out([*o, f"총액 {total}"])


def m07(text):
    loans, o, everything = OrderedDict(), [], 0
    for c, n, *a in rows(text):
        if c == "loan":
            loans[n] = {"p": int(a[0]), "r": {1: int(a[1])}, "n": int(a[2]), "pre": defaultdict(int), "exact": False}
        elif c == "rate":
            loans[n]["r"][int(a[0])] = int(a[1])
        elif c == "prepay":
            loans[n]["pre"][int(a[0])] += int(a[1])
        elif c == "exact":
            loans[n]["exact"] = True
    for name, l in loans.items():
        n, bal, carry, paid = l["n"], l["p"], F(0), []
        o.append(f"[{name}] 원금 {bal} 회차 {n}")
        part = bal // n
        for k in range(1, n + 1):
            exact = F(bal * l["r"][max(x for x in l["r"] if x <= k)], 10000) / 12 + carry
            i = floor(exact)
            carry = exact - i if l["exact"] else F(0)
            a = bal if k == n else part
            bal -= a
            paid.append((k, a, i))
            o.append(f"  {k}회 원금 {a} 이자 {i} 납부 {a + i} 잔액 {bal}")
            e = min(l["pre"].get(k, 0), bal)
            if e:
                bal -= e
                o.append(f"  {k}회 중도상환 {e} 수수료 {floor(F(12, 1000) * e * F(n - k, n))} 잔액 {bal}")
                if bal == 0:
                    break
                part = bal // (n - k)
        if n > 12:
            for y in range(0, len(paid), 12):
                o.append(f"  {y // 12 + 1}년차 이자 {sum(x[2] for x in paid[y:y + 12])}")
        s = sum(x[2] for x in paid)
        top = max(paid, key=lambda x: (x[1] + x[2], -x[0]))
        o.append(f"  이자합 {s} 최대납부 {top[0]}회 {top[1] + top[2]}")
        everything += s
    if len(loans) > 1:
        o.append(f"전체 이자 {everything}")
    return out(o)


def m08(text):
    names, games, top, drop, direct = [], [], 0, 0, False
    for c, *a in rows(text):
        if c == "team":
            names.append(a[0])
        elif c == "game":
            games.append((a[0], int(a[1]), a[2], int(a[3])))
        elif c == "forfeit":
            games.append((a[0], 0, a[1], 3))
        elif c == "top":
            top = int(a[0])
        elif c == "drop":
            drop = int(a[0])
        elif c == "rule":
            direct = True

    def stats(t, among):
        mine = [(x, y) if h == t else (y, x) for h, x, w, y in games if t in (h, w) and h in among and w in among]
        w, d, l = (sum(f(x, y) for x, y in mine) for f in (lambda x, y: x > y, lambda x, y: x == y, lambda x, y: x < y))
        gf = sum(x for x, _ in mine)
        return {"w": w, "d": d, "l": l, "gf": gf, "gd": gf - sum(y for _, y in mine), "p": 3 * w + d}

    all_ = {t: stats(t, names) for t in names}
    level = {t: [x for x in names if all_[x]["p"] == all_[t]["p"]] for t in names}
    mini = {t: stats(t, level[t]) for t in names}

    def key(t):
        a, m = all_[t], mini[t]
        return (-a["p"], *((-m["p"], -m["gd"]) if direct else ()), -a["gd"], -a["gf"], t)

    order, o = sorted(names, key=key), []
    for i, t in enumerate(order, 1):
        a = all_[t]
        o.append(f"{i} {t} {a['w'] + a['d'] + a['l']}경기 {a['w']}승 {a['d']}무 {a['l']}패 득점 {a['gf']} "
                 f"득실 {'+' if a['gd'] > 0 else ''}{a['gd']} 승점 {a['p']}")
    if top:
        o.append("진출 " + " ".join(order[:top]))
    if drop:
        o.append("강등 " + " ".join(order[::-1][:drop]))
    if direct:
        for p in sorted({all_[t]["p"] for t in names}, reverse=True):
            tied = [t for t in order if all_[t]["p"] == p]
            if len(tied) > 1:
                o.append(f"동률 {p}점 " + " ".join(f"{t}({mini[t]['p']}/{mini[t]['gd']})" for t in tied))
    o.append(f"경기 {len(games)} 골 {sum(g[1] + g[3] for g in games)} 무승부 {sum(g[1] == g[3] for g in games)}")
    return out(o)


def m09(text):
    pts, spent, odd, o = OrderedDict(), defaultdict(int), defaultdict(int), []  # pts: one earning day per point

    def live(who, day):
        return sorted(d for d in pts[who] if day - d <= 30)

    def take(who, day, n):
        used = live(who, day)[:n]
        for d in used:
            pts[who].remove(d)
        return used

    def buy(who, day, amount):
        money = odd[who] + amount
        n = money // 1000 * (15 if spent[who] >= 100000 else 10)
        spent[who] += amount
        odd[who] = money % 1000
        pts[who] += [day] * n
        o.append(f"적립 {who} {n}" if n else f"적립 없음 {who}")

    for c, day, *a in rows(text):
        day = int(day)
        for who in a[:2 if c == "gift" else 1]:
            pts.setdefault(who, [])
        if c == "buy":
            buy(a[0], day, int(a[1]))
        elif c == "end":
            for who in pts:
                left = live(who, day)
                tail = f" 소멸 {left[0] + 30}일 {left.count(left[0])}" if left else ""
                o.append(f"{who} 잔액 {len(left)}{tail}")
        else:
            n = int(a[-1])
            if len(live(a[0], day)) < n:
                o.append(f"부족 {a[0]} {len(live(a[0], day))}")
                continue
            used = take(a[0], day, n)
            if c == "gift":
                pts[a[1]] += used
                o.append(f"선물 {a[0]} {a[1]} {n}")
            else:
                o.append(f"사용 {a[0]} {n}")
            if c == "pay":
                buy(a[0], day, int(a[1]) - n)
    return out(o)


MODELS = {f"change-{i:02}": f for i, f in enumerate((m01, m02, m03, m04, m05, m06, m07, m08, m09), 1)}
