"""Track X2: the Rust behind readFile, writeFile and the other file functions. Only what a program uses is emitted.

An error is worded here, not by the operating system, whose text differs between systems.
"""
from __future__ import annotations

from .codegen_types import snake
from .stdlib import FILES

FILES_CHANGED = {"writeFile", "appendFile", "removeFile"}


def needed(called):
    """The helpers for these Naya functions, in a fixed order; those that can fail share file_error."""
    used = [n for n in FILES if n in called]
    return [snake(n) for n in used] + (["file_error"] if any(FILES[n][2] for n in used) else [])


RUST = {k: [*v.strip("\n").split("\n"), ""] for k, v in {
    "read_file": """
fn read_file(path: &str) -> Result<String, String> {
    std::fs::read_to_string(path).map_err(|e| file_error("read", path, &e))
}""",
    "file_exists": """
fn file_exists(path: &str) -> bool {
    let p = std::path::Path::new(path);
    p.exists() && !p.is_dir()
}""",
    "list_files": """
fn list_files(path: &str) -> Result<Vec<String>, String> {
    let read = || -> std::io::Result<Vec<String>> {
        let mut names = Vec::new();
        for entry in std::fs::read_dir(path)? {
            let name = entry?.file_name().into_string();
            names.push(name.map_err(|_| std::io::Error::from(std::io::ErrorKind::InvalidData))?);
        }
        names.sort();
        Ok(names)
    };
    read().map_err(|e| file_error("list", path, &e))
}""",
    # a new file beside the old one takes its place at the end, so a stop halfway leaves the old text; a link stays a link.
    # a.txt/ names a folder, but a Mac resolves it to the file
    "write_file": """
fn write_file(path: &str, text: &str) -> Result<(), String> {
    use std::io::Write;
    let write = || -> std::io::Result<()> {
        let given = std::path::Path::new(path);
        if !given.is_dir() && (path.ends_with('/') || path.ends_with("/.")) {
            return Err(std::io::ErrorKind::NotFound.into());
        }
        let target = std::fs::canonicalize(given).unwrap_or_else(|_| given.to_path_buf());
        let old = std::fs::symlink_metadata(&target).ok();
        if old.as_ref().is_some_and(|m| !m.is_file()) {
            return std::fs::write(&target, text);
        }
        if old.is_some() {
            std::fs::OpenOptions::new().write(true).open(&target)?;
        }
        let mut n = 0;
        let (new, mut file) = loop {
            let new = target.with_file_name(format!(".naya-{}-{n}", std::process::id()));
            match std::fs::File::create_new(&new) {
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => n += 1,
                made => break (new, made?),
            }
        };
        let done = file
            .write_all(text.as_bytes())
            .and_then(|()| old.map_or(Ok(()), |m| file.set_permissions(m.permissions())))
            .and_then(|()| file.sync_all())
            .and_then(|()| std::fs::rename(&new, &target));
        if done.is_err() {
            let _ = std::fs::remove_file(&new);
        }
        done
    };
    write().map_err(|e| file_error("write", path, &e))
}""",
    "append_file": """
fn append_file(path: &str, text: &str) -> Result<(), String> {
    use std::io::Write;
    std::fs::OpenOptions::new()
        .append(true)
        .create(true)
        .open(path)
        .and_then(|mut f| f.write_all(text.as_bytes()))
        .map_err(|e| file_error("write", path, &e))
}""",
    "remove_file": """
fn remove_file(path: &str) -> Result<(), String> {
    std::fs::remove_file(path).map_err(|e| file_error("remove", path, &e))
}""",
    "file_error": """
fn file_error(doing: &str, path: &str, e: &std::io::Error) -> String {
    use std::io::ErrorKind;
    let p = std::path::Path::new(path);
    let folder = p.parent().filter(|f| !f.as_os_str().is_empty());
    let why = if path.is_empty() {
        "no file name".to_string()
    } else if doing != "list" && p.is_dir() {
        "it is a folder".to_string()
    } else if e.kind() == ErrorKind::InvalidData {
        "not UTF-8 text".to_string()
    } else if e.kind() == ErrorKind::PermissionDenied {
        "not allowed".to_string()
    } else if doing == "list" && p.exists() {
        "it is not a folder".to_string()
    } else if doing == "write"
        && (folder.is_some_and(|f| !f.is_dir()) || path.ends_with('/') || path.ends_with("/."))
    {
        "no such folder".to_string()
    } else if !p.exists() && doing != "write" {
        "not found".to_string()
    } else {
        e.kind().to_string()
    };
    format!("cannot {doing} {path}: {why}")
}""",
}.items()}

# joined to a program that is built to be checked (trial.py)
INSIDE = """
mod naya_inside {
    pub fn holds(path: &str) -> bool {
        use std::path::Component;
        let mut depth = 0;
        std::path::Path::new(path).components().all(|c| {
            depth += match c {
                Component::Normal(_) => 1,
                Component::ParentDir => -1,
                Component::CurDir => 0,
                _ => return false,
            };
            depth >= 0
        })
    }
}
"""
