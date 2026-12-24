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
