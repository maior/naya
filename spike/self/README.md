# Naya, written in Naya: two trials

What they are for and what they showed: [docs/cli-design.md](../../docs/cli-design.md) (in Korean).

| File | What it does |
|---|---|
| `front.naya`, `outside.rs` | the front of the command `naya`: names the commands, helps with a misspelt one, passes the rest on |
| `lexer.naya` | the first part of the compiler: source to words, as `spike/naya/nayac/lexer.py` |
| `same.py` | compares the two lexers over all samples and examples |

```console
naya exe lexer.naya -o lexer
python3 same.py
```
