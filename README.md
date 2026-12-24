# One maze, three languages, one Linux computer

This branch only measures. It times the same maze search in Rust, Rattle and Naya on one computer of GitHub
(x86-64 Linux), so that the three can be put side by side.

- Rust and Rattle: `src/main.rs` of https://github.com/raid-teyar/rust-vs-rattle-bfs (Apache-2.0), unchanged and pinned.
- Rattle: built from https://github.com/anthropics/rattle, pinned. `maze/stages.sh` runs its own bootstrap steps up to
  stage 3 and goes on where the last job stopped. Stages 4 and 5 rebuild the same compiler faster and compare the two,
  so they are left out.
- Naya: `maze/maze.naya`, built with the released `naya-lang` 0.22.0.

What counts was fixed before the first run: all programs print the same line; 15 rounds after 2 warm-ups, each round
starts one program later; every run is one whole process on one core; the median is the result, whoever is fastest.
The main comparison is `rustc -C opt-level=3`, Rattle at O3 with proofs on, and `naya exe`.

## Results, 25 December 2026

Median milliseconds of 15 rounds. Lower is better. The first row is the race whose terms were fixed before it ran; the
other three repeat it on new machines, which GitHub picks.

| Processor | Rattle, proofs on | Rattle, unproved | Naya | Rust O3 | Rust O3, overflow checks, panic=abort |
|---|---|---|---|---|---|
| AMD EPYC 9V74 | **1862.6** | 1956.7 | 1964.2 | 2076.6 | 1873.7 |
| AMD EPYC 9V45 | **1623.7** | 1672.4 | 1890.2 | 1873.2 | 1855.0 |
| AMD EPYC 7763 | **2085.0** | 2222.7 | 2134.5 | 2225.5 | 2088.6 |
| AMD EPYC 7763 | **2089.4** | 2223.0 | 2155.6 | 2234.6 | 2100.1 |

Rattle with proofs on was first every time. Naya took 2 to 16% longer than Rattle. Against the usual Rust build Naya was
4 to 5% faster three times and 1% slower once; the last Rust build was faster than Naya every time. An earlier run
without Rattle on an Intel Xeon 6973P-C gave Rust 2016.4, the last Rust build 1927.7 and Naya 1938.8, with a wider spread.
One maze program does not rank languages. The Rattle compiler is stage 3 of its bootstrap; that stages 4 and 5 would
emit the same program was not checked.
