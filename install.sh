#!/bin/sh
# Installs Naya on macOS and Linux, and before it what it needs: Rust.
#
#     curl -fsSL https://raw.githubusercontent.com/maior/naya/main/install.sh | sh
#
# It asks nothing: it says what it will do and does it. Rust comes from https://rustup.rs and is left alone when it is
# there. Naya goes to ~/.naya (NAYA_HOME names another place). Run it again to update. To remove Naya, delete that folder
# and the line with .naya/bin in the file of your shell, such as ~/.zshrc.
set -eu

say() { printf '%s\n' "$*"; }
fail() { printf 'error: %s\n' "$*" >&2; exit 1; }
get() { curl --proto '=https' --tlsv1.2 -fsSL "$1" -o "$2" || fail "cannot download $1"; }

linker() {
    if [ "$(uname)" = Darwin ]; then
        # /usr/bin/cc is on every Mac, also where it only asks for the tools
        xcode-select -p >/dev/null 2>&1 || fail "Rust needs Apple's command line tools. Run this, wait until it is done, and start again:
    xcode-select --install"
    elif ! command -v cc >/dev/null 2>&1; then
        fail "Rust needs a C compiler to link programs. Install one and start again:
    Debian, Ubuntu:  sudo apt install build-essential
    Fedora:          sudo dnf install gcc
    Arch:            sudo pacman -S base-devel"
    fi
}

# sets rust: ok, none (no Rust at all) or empty (rustup without a Rust)
look_for_rust() {
    command -v cargo >/dev/null 2>&1 || PATH="$PATH:${CARGO_HOME:-$HOME/.cargo}/bin"  # just installed: not on PATH yet
    if version=$(rustc --version 2>/dev/null) && command -v cargo >/dev/null 2>&1; then
        minor=$(printf '%s' "$version" | cut -d. -f2)
        [ "$minor" -ge 91 ] || fail "this is $version, and Naya needs 1.91 or newer. Update it and start again:
    rustup update
(A Rust that did not come from rustup is updated the way it was installed.)"
        rust=ok
    elif command -v rustup >/dev/null 2>&1; then
        rust=empty
    elif command -v cargo >/dev/null 2>&1; then
        fail "$(command -v cargo) is there but does not work: $(rustc --version 2>&1 || true)"
    else
        rust=none
    fi
}

install_rust() {
    say "Installing Rust ..."
    if [ "$rust" = none ]; then
        get https://sh.rustup.rs "$tmp/rustup-init"
        sh "$tmp/rustup-init" -y --profile minimal --component rustfmt || fail "Rust was not installed"
    else
        rustup toolchain install stable --profile minimal --component rustfmt || fail "Rust was not installed"
        rustup default stable || fail "Rust was not installed"
    fi
    look_for_rust
    [ "$rust" = ok ] || fail "Rust was installed but is not found"
}

# sets python: one that is new enough and can make a place of its own, or nothing
look_for_python() {
    for python in python3 python3.14 python3.13 python3.12 python3.11; do
        if command -v "$python" >/dev/null 2>&1 && "$python" -c 'import sys, venv, ensurepip; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then
            return
        fi
    done
    python=
}

make_place() {
    mkdir -p "$home"
    if [ -n "$python" ]; then
        "$python" -m venv --clear "$home/venv" || fail "cannot make $home/venv"
    else
        say "Getting a Python for Naya alone ..."
        get https://astral.sh/uv/install.sh "$tmp/uv-init"
        UV_UNMANAGED_INSTALL="$home/uv" sh "$tmp/uv-init" || fail "uv, which gets the Python, was not installed"
        UV_PYTHON_INSTALL_DIR="$home/python" UV_CACHE_DIR="$tmp/uv" "$home/uv/uv" venv --quiet --clear --seed --managed-python --python 3.11 "$home/venv" || fail "cannot get a Python"
    fi
}

set_path() {
    case ":$PATH:" in *":$home/bin:"*) return ;; esac
    case "${SHELL:-}" in
        */zsh) file=${ZDOTDIR:-$HOME}/.zshrc ;;
        */bash) if [ "$(uname)" = Darwin ]; then file=$HOME/.bash_profile; else file=$HOME/.bashrc; fi ;;
        *) file=$HOME/.profile ;;
    esac
    line="export PATH=\"$home/bin:\$PATH\""
    if ! grep -qsF "$line" "$file"; then
        # a last line without its end would swallow this one
        if [ -s "$file" ] && [ -n "$(tail -c 1 "$file")" ]; then say >> "$file"; fi
        say "$line" >> "$file"
    fi
    say "Its place is on PATH through $file."
}

try_it() {
    say "Building a first program ..."
    printf '// req R1: Greets.\n// test T1 R1: Hello, Naya!\nfn main() {\n    print("Hello, Naya!")\n}\n' > "$tmp/hello.naya"
    (cd "$tmp" && "$home/bin/naya" verify hello.naya) || fail "Naya is installed, but the first program was not built. Please report it with the lines above: https://github.com/maior/naya/issues"
}

main() {
    home=${NAYA_HOME:-$HOME/.naya}
    command -v curl >/dev/null 2>&1 || fail "this needs curl"
    linker
    look_for_rust
    look_for_python
    other=$(command -v naya || true)

    say "This will"
    case $rust in
        ok) say "  - use the Rust that is here: $version" ;;
        empty) say "  - install Rust with the rustup that is here" ;;
        none) say "  - install Rust from https://sh.rustup.rs, in ${CARGO_HOME:-$HOME/.cargo} and ${RUSTUP_HOME:-$HOME/.rustup}" ;;
    esac
    [ -n "$python" ] || say "  - get a Python for Naya alone, in $home (none here is 3.11 or newer and complete)"
    say "  - install Naya in $home"
    say "  - build a small program to see that all of it works"
    say

    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    [ "$rust" = ok ] || install_rust
    make_place
    say "Installing Naya ..."
    "$home/venv/bin/python" -m pip install --quiet --disable-pip-version-check --upgrade "${NAYA_PACKAGE:-naya-lang}" || fail "Naya was not installed"
    mkdir -p "$home/bin"
    for n in naya naya-lens naya-mcp; do ln -sf "$home/venv/bin/$n" "$home/bin/$n"; done
    try_it

    say
    say "$("$home/bin/naya" --version): Naya is ready."
    set_path
    case "$other" in '' | "$home/bin/naya") ;; *) say "There is another naya, $other. A new terminal takes the one in $home/bin." ;; esac
    say "Open a new terminal, then:  naya new hello"
    say "The first ten minutes:    https://github.com/maior/naya/blob/main/docs/start.md"
    say "The same in Korean:       https://github.com/maior/naya/blob/main/docs/start.ko.md"
}

main "$@"
