"""What was there: takes the payments of a day, works out the fees and says of every line what became of it.

    python before.py [payments.csv [settled.csv]]
"""
import os
import re
import sys

LIMIT = 9_000_000  # what an account can send in a day
AMOUNT = "the amount must be a whole number from 1 to 1000000000000"


def fee(amount, country):
    f = min(max((amount * 25 + 5000) // 10_000, 10), 5000)
    return f if country == "KR" else f * 2


def settle(lines):
    """-> the lines of the result, and what to print"""
    sent, paid, refused = {}, set(), {}
    out, amounts, fees = ["line,id,fee,result"], 0, 0
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        fields = line.strip().split(",")
        cost, result = 0, "paid"
        if len(fields) != 4:
            result = "the line must have 4 fields"
        elif not re.fullmatch("[0-9]+", fields[2]) or not 1 <= int(fields[2]) <= 1_000_000_000_000:
            result = AMOUNT
        elif fields[0] in paid:
            result = "this id is already paid"
        elif sent.get(fields[1], 0) + int(fields[2]) > LIMIT:
            result = "over the limit of the day"
        else:
            ident, account, amount, country = fields[0], fields[1], int(fields[2]), fields[3]
            cost = fee(amount, country)
            paid.add(ident)
            sent[account] = sent.get(account, 0) + amount
            amounts += amount
            fees += cost
        if result != "paid":
            refused[result] = refused.get(result, 0) + 1
        out.append(f"{number},{fields[0]},{cost},{result}")
    said = [f"{len(out) - 1} lines: {len(paid)} paid, {sum(refused.values())} refused", f"amount {amounts}, fees {fees}"]
    return out, said + [f"refused, {why}: {refused[why]}" for why in sorted(refused)]


def main(source="payments.csv", target="settled.csv"):
    with open(source, encoding="utf-8", newline="\n") as f:
        out, said = settle(f)
    with open(target + ".new", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    os.replace(target + ".new", target)  # a run that is stopped leaves the old result whole
    print("\n".join(said))


if __name__ == "__main__":
    main(*sys.argv[1:3])
