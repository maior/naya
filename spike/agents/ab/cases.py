"""The 12 stopped programs: a sample with one defect, the input on which it stops, and another input that only the scoring knows."""
from pathlib import Path

SAMPLES = Path(__file__).resolve().parents[3] / "samples"

JOBS = "dig 3\nbase 5 dig\nwalls 8 base\nwallpaper 2 walls\npipes 6 base\nroof 4 walls\npaint 3 pipes wallpaper roof\n"
JOBS2 = "a 2\nab 5 a\nabc 1 a ab\nb 4\nc 3 b ab\nd 2 c abc\n"
MOVES = "d1,in,pear,10,5\nd1,in,nut,8,2\nd2,out,pear,4,9\nd3,in,pear,6,7\nd3,out,pear,7,9\nd4,out,nut,7,3\nd5,lost,pear,1,0\n"
MOVES2 = "d1,in,tea,5,4\nd2,in,teapot,3,40\nd2,out,tea,5,6\nd3,in,tea,2,5\nd4,out,teapot,1,60\nd4,out,tea,3,6\nd5,lost,tea,1,0\nd6,out,cup,1,1\n"
CELLS = "a = 4\nb = 6\nc = 2\nd = a - b - c\ne = 12 / (a - b - c)\nf = -(b * c) + 2.05\n"
CELLS2 = "total = (n + 1) * n / 2 - 3 - 1\nn = 9\nrate = -total / 0.5\n"

# name: (sample, file with the defect, function, right text, wrong text, input that stops it, another input)
CASES = {
    "p1": ("planner", "planner", "parse", "for i in 2 until words.size", "for i in 1 until words.size", JOBS, JOBS2),
    "p2": ("planner", "planner", "walk", "if path.any { it == name } {", "if path.any { it == name } || done.containsKey(name) {", JOBS, JOBS2),
    "p3": ("planner", "planner", "readyAt", "if slot.end > ready {", "if slot.start > ready {", JOBS, JOBS2),
    "p4": ("planner", "planner", "find", "jobs.first { it.name == name }", "jobs.first { name.startsWith(it.name) }", JOBS2, JOBS),
    "s1": ("stockroom", "stockroom", "percent", "    if whole == 0 {\n        return 0\n    }\n", "", MOVES + "d6,out,nut,1,0\n".replace("nut", "pear") + "d7,in,cup,2,3\nd8,out,cup,2,0\n", MOVES2),
    "s2": ("stockroom", "stockroom", "take", "room.lots.filter { it.left > 0 }", "room.lots.filter { it.left > 1 }", MOVES, MOVES2),
    "s3": ("stockroom", "stockroom", "take", "if lot.item == item && open > 0 {", "if lot.item == item || open > 0 {", MOVES, MOVES2),
    "s4": ("stockroom", "stockroom", "stock", "lots.filter { it.item == item }", "lots.filter { it.item.startsWith(item) }", MOVES2, MOVES),
    "x1": ("sheet", "formula", "keep", "return r.nodes.size - 1", "return r.nodes.size", CELLS, CELLS2),
    "x2": ("sheet", "formula", "tokens", "    if word != \"\" {\n        found.add(word)\n    }\n    return found", "    return found", CELLS, CELLS2),
    "x3": ("sheet", "sheet", "parseSheet", "Cell(part[0].trim(), part[1], f)", "Cell(part[0], part[1], f)", CELLS.replace("b =", "b     ="), CELLS2.replace("n =", "n   =")),
    "x4": ("sheet", "formula", "sum", "let right = product(r)?", "let right = sum(r)?", CELLS, CELLS2),
}
INPUT = {"planner": "jobs.txt", "stockroom": "moves.csv", "sheet": "budget.txt"}
