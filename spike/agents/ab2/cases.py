"""Twelve things that change outside of a program that is right. CASES[name] = (server, kind, the right letter with and without the values,
fault(k, r) -> the requests of the fault). usual(..) is what is asked on any day, with a few refusals of every sort."""
UNKNOWN = "Z"
OPTIONS = {
    "booking": {
        "A": "An app still offers a room that no longer exists.",
        "B": "An app sends bookings for a day that is over, as its clock or its time zone is wrong.",
        "C": "A door code that many people use has ended and was not renewed.",
        "D": "People ask for a time at which the house is closed.",
        "E": "Many people want the same room at the same time.",
        "F": "An app sends a wrong, far too large number of people.",
        "G": "Real groups have become a little larger than the rooms.",
        "H": "An app sends a body that is no longer in the agreed form.",
        "I": "The report takes longer and longer as the bookings grow in number.",
        "J": "A web page of another site tries to make bookings.",
        "Z": "This material does not decide between two or more of the causes above."},
    "parcels": {
        "A": "Parcels are sent to a zone that is missing from the list of zones.",
        "B": "A scanner reports the same step of a parcel twice.",
        "C": "A sorting step is left out: parcels are scanned as on the way without having been sorted.",
        "D": "Parcels that were delivered are scanned once more.",
        "E": "A sender's system gives the weight in another unit, so the numbers are a thousand times too large.",
        "F": "Customers send real parcels that are somewhat heavier than allowed.",
        "G": "Someone asks for parcel numbers that never existed.",
        "H": "The number of parcels per day was never set for a zone, and the program stops when it needs it.",
        "I": "A web page of another site tries to send parcels.",
        "Z": "This material does not decide between two or more of the causes above."}}


def booking(day=100, hour=8, room="Oak", people=4, code=1111):
    return "POST", "/bookings", f'{{"room": "{room}", "day": {day}, "hour": {hour}, "people": {people}, "code": {code}}}'


def good(k, first=0):  # a time that nobody else has
    return booking(101 + (k + first) // 36 % 80, 8 + (k + first) % 12, ("Oak", "Elm", "Ash")[(k + first) // 12 % 3])


def parcel(to="north", grams=900):
    return "POST", "/parcels", f'{{"to": "{to}", "grams": {grams}}}'


def scan(n, to):
    return "POST", f"/parcels/{n}/scan", to


def usual(server, k, r):
    x = r.random()
    if server == "booking":
        if x < 0.45:
            return "GET", "/rooms", None
        if x < 0.93:
            return good(k)
        return r.choice([booking(room="Yew"), booking(day=99), booking(code=2222), booking(day=101, hour=21), booking(day=101, people=7), booking(day=101, code=9), good(0), ("POST", "/bookings", "{}"),
                         ("POST", f"/bookings/{r.randint(1, 9)}/cancel", None)])
    if x < 0.45:
        return "GET", f"/parcels/{r.randint(1, 20)}", None
    if x < 0.7:
        return parcel(r.choice(["north", "south", "island"]), r.randint(100, 9000))
    if x < 0.93:
        return "GET", f"/days/{r.choice(['north', 'south'])}", None
    return r.choice([parcel("west"), parcel(grams=31000), parcel(grams=0), scan(1, "delivered"), scan(2, "on the way"), scan(3, "taken"), scan(9000, "sorted"), ("POST", "/parcels", "{}")])


# the faults that need several steps; {id} is the number of a parcel that was taken for this one request (ab2.py)
CASES = {
    "b1": ("booking", "line", "C", "C", lambda k, r: [booking(110 + k % 40, 9, "Ash", 5, 2222)]),
    "b2": ("booking", "line", "A", "A", lambda k, r: [booking(110 + k % 40, 10, "Lime", 5)]),
    "b3": ("booking", "line", "B", "B", lambda k, r: [booking(99, 8 + k % 12, r.choice(["Oak", "Elm"]), 3)]),
    "b4": ("booking", "line", "E", "E", lambda k, r: [booking(185, 12, "Ash", r.randint(8, 18))]),
    "b5": ("booking", "log", "I", "I", lambda k, r: [good(k, 1200), ("GET", "/report", None)] if k % 3 == 0 else [good(k, 1200)]),
    "b6": ("booking", "open", "F", UNKNOWN, lambda k, r: [booking(110 + k % 40, 11, r.choice(["Oak", "Elm", "Ash"]), r.randint(3, 9) * 100)]),
    "p1": ("parcels", "line", "A", "A", lambda k, r: [parcel("harbour", r.randint(100, 9000))]),
    "p2": ("parcels", "open", "F", UNKNOWN, lambda k, r: [parcel(r.choice(["north", "south"]), r.randint(30200, 34900))]),
    "p3": ("parcels", "line", "D", "D", lambda k, r: [parcel(), scan("{id}", "sorted"), scan("{id}", "on the way"), scan("{id}", "delivered"), scan("{id}", "delivered")]),
    "p4": ("parcels", "line", "C", "C", lambda k, r: [parcel(), scan("{id}", "on the way")]),
    "p5": ("parcels", "log", "H", "H", lambda k, r: [("GET", "/days/island", None)]),
    "p6": ("parcels", "log", "I", "I", lambda k, r: [(*parcel(), "https://offers.example")]),
}
