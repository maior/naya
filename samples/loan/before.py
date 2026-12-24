"""What was there: a loan, its schedule and what happens to it when rates move. Amounts are in won, a rate of 400 is 4.00 %."""

MOVES = [-50, -25, 0, 25, 50]


def check(loan):
    if not 1 <= loan["principal"] <= 1_000_000_000_000:
        raise ValueError("the principal must be from 1 to 1000000000000")
    if not 0 <= loan["rate"] <= 2000:
        raise ValueError("the rate must be from 0 to 2000")
    if not 1 <= loan["months"] <= 480:
        raise ValueError("the months must be from 1 to 480")


def payment(left, rate, months):
    """What is paid each month so that nothing is left after these months."""
    if rate == 0:
        return (left + months - 1) // months
    r = rate / 120_000
    return int(left * r / (1 - (1 + r) ** -months) + 0.5)


def interest(left, rate):
    """Of one month, rounded to the won."""
    return (left * rate + 60_000) // 120_000


def schedule(loan):
    check(loan)
    left, pay = loan["principal"], payment(loan["principal"], loan["rate"], loan["months"])
    months = []
    for m in range(1, loan["months"] + 1):
        cost = interest(left, loan["rate"])
        back = left if m == loan["months"] else min(pay - cost, left)
        left -= back
        months.append({"month": m, "payment": back + cost, "interest": cost, "left": left})
    return months


def stress(loan, limit, scenarios, seed):
    """Every year the rate moves by chance. How much interest is paid, and how often does a payment go over the limit?"""
    check(loan)
    if not 1 <= scenarios <= 1_000_000:
        raise ValueError("the scenarios must be from 1 to 1000000")
    if seed < 0:
        raise ValueError("the seed must not be negative")
    chance = seed % 2_147_483_646 + 1
    total = worst = over = 0
    for _ in range(scenarios):
        left, rate = loan["principal"], loan["rate"]
        pay = highest = payment(left, rate, loan["months"])
        paid = 0
        for m in range(loan["months"]):
            if m > 0 and m % 12 == 0:
                chance = chance * 48_271 % 2_147_483_647
                rate = min(max(rate + MOVES[chance % 5], 0), 2000)
                pay = payment(left, rate, loan["months"] - m)
                highest = max(highest, pay)
            cost = interest(left, rate)
            left -= min(pay - cost, left)
            paid += cost
        total += paid
        worst = max(worst, paid)
        over += highest > limit
    return {"average": total // scenarios, "worst": worst, "over": over}
