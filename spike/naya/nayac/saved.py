"""What a server saves (docs/saved-design.md). Only a program that serves and writes files has this module, and only while its server runs.

A request writes what it saves into a journal beside the file and goes on at once: nobody waits for the disk while the state of the server
is held. Its answer waits. One thread asks the disk for everything that was written down until then, with one wait for all, brings the files
themselves up to date, and then lets the answers out. Another thread sees to what could not be written at that moment. There are two
journals: about once a second the other one is taken, and the first is emptied when its files are on the disk. What a server that ended
suddenly had written down, the next one does.

All that one request writes is kept, or nothing of it. Its records are in small letters until it has ended, and none of them goes into a file before. Then one
more record says so (E). What has no such end is forgotten: the request stopped, the disk did not take a part of it and it was refused, or the server ended in the
middle. An ordinary refusal keeps what it wrote, as a list of the refused does. Only one request at a time changes files (serve.lock in codegen.py), so there is
one that is open, or none. Each folder has its own journal and its own E: of files in two folders, a sudden end just between the two leaves one.

A record: KIND ROUND PLACE SIZE-OF-NAME SIZE-OF-TEXT SUM, a new line, the name, the text.
A: the text is added at that place. W: it is the whole file. R: the file is removed. a, w, r: the same, by a request that has not ended. E: it has ended.
N: the round before (its number is the text) was that long."""
from __future__ import annotations

from .files import FILES_CHANGED
from .nodes import called as calls
from .stdlib import FILES
from .web import serves

MODULE = "naya_saved"


def used(prog):
    return serves(prog) and bool(set(calls(prog, FILES)) & FILES_CHANGED)


# the helpers of files.py in such a program: what they do first, or instead
HELPERS = {
    "read_file": ("std::fs::read_to_string(path)", "MODULE::read(path)"),
    "file_exists": ("    let p = std::path::Path::new(path);\n    p.exists() && !p.is_dir()", "    MODULE::there(path)"),
    "list_files": ("""    let read = || -> std::io::Result<Vec<String>> {
        let mut names = Vec::new();
        for entry in std::fs::read_dir(path)? {
            let name = entry?.file_name().into_string();
            names.push(name.map_err(|_| std::io::Error::from(std::io::ErrorKind::InvalidData))?);
        }
        names.sort();
        Ok(names)
    };
    read()""", "    MODULE::listed(path)"),
    "write_file": ("    use std::io::Write;\n", '    if let Some(done) = MODULE::whole(path, text) {\n        return done.map_err(|e| file_error("write", path, &e));\n    }\n    use std::io::Write;\n'),
    "append_file": ("    use std::io::Write;\n", '    if let Some(done) = MODULE::append(path, text) {\n        return done.map_err(|e| file_error("write", path, &e));\n    }\n    use std::io::Write;\n'),
    "remove_file": ("std::fs::remove_file(path)", "MODULE::remove(path)"),
    "file_error": ('} else if !p.exists() && doing != "write" {', '} else if (!p.exists() || e.kind() == ErrorKind::NotFound) && doing != "write" {'),  # it may still be there for a moment
}


def helper(name, lines, module):
    """A helper of files.py, for a program with this module."""
    if name not in HELPERS:
        return lines
    old, new = HELPERS[name]
    text = "\n".join(lines)
    assert text.count(old) == 1, (name, old)
    return text.replace(old, new.replace("MODULE", f"crate::{module}")).split("\n")


def in_server(lines, module):
    """The module of web.py: an answer goes out when everything that was written down before it is on the disk."""
    text = "\n".join(lines)
    for old, new in (
            ("            let rt = runtime();\n            let listener = ", f"            crate::{module}::prepare();\n            let rt = runtime();\n            let listener = "),
            (".map_err(failed)?;\n            let port = listener", f".map_err(failed).inspect_err(|_| crate::{module}::end())?;\n            let port = listener"),
            ("                let jobs = Mutex::new(Some(self.jobs));\n", f"                crate::{module}::begin();\n                let jobs = Mutex::new(Some(self.jobs));\n"),
            ("                            let _ = reply.send(answer); // whoever asked may be gone\n",
             f"                            crate::{module}::then(move || {{\n                                let _ = reply.send(answer); // whoever asked may be gone\n                            }});\n"),
            ('.expect("no threads for a server");\n                    }\n                });\n', f'.expect("no threads for a server");\n                    }}\n                }});\n                crate::{module}::end();\n'),
            ("                    Some(Turn { halfway", f"                    crate::{module}::opened();\n                    Some(Turn {{ halfway"),
            ("    impl Drop for Turn<'_> {\n        fn drop(&mut self) {\n", f"    impl Drop for Turn<'_> {{\n        fn drop(&mut self) {{\n            crate::{module}::closed(!std::thread::panicking());\n")):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    return text.split("\n")


def rust(module):
    return RUST.strip("\n").replace("mod naya_saved {", f"mod {module} {{", 1).split("\n")


RUST = r'''
#[allow(dead_code)]
mod naya_saved {
    use std::cell::Cell;
    use std::collections::BTreeMap;
    use std::fs::{File, OpenOptions};
    use std::io::{Error, ErrorKind, Read, Result, Write};
    use std::path::{Path, PathBuf};
    use std::sync::atomic::{AtomicBool, Ordering::SeqCst};
    use std::sync::{Arc, Condvar, Mutex, MutexGuard, Once};
    use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

    const SOON: Duration = Duration::from_millis(30); // what could not go into the files, or nobody waits for, is seen to so often
    const TURN: Duration = Duration::from_secs(1); // then the other journal is taken
    const LONG: u64 = 8 << 20; // or when it is so long
    const ROOM: u64 = 1 << 20; // it grows by so much at once: a wait for the disk is shorter when a file keeps its size
    const TAIL: u64 = 64; // behind a record it is empty, and there is room for the end of a request
    const OPEN: u64 = u64::MAX; // the turn of what a request wrote that has not ended
    const BRIEF: Duration = Duration::from_millis(200); // another server may be finishing what an ended one left
    const MARK: &str = ".naya-saved-";

    /// What a file does not have yet.
    enum Kept {
        More(String),
        Whole(String),
        Gone,
    }
    struct Journal {
        path: PathBuf,
        file: Arc<File>,
        len: u64,
        room: u64,
        round: u64,
        first: u64,            // the turns of its first and its last record
        last: u64,
        touched: Vec<PathBuf>, // the files that it is about
    }
    /// The two journals of a folder. The first one is written to. The other one is empty, or its files are not yet on the disk.
    struct Pair {
        now: Journal,
        other: Journal,
        since: Instant,
        folds: bool, // A.txt is a.txt here
    }
    /// What the request wrote that is worked out now.
    #[derive(Default)]
    struct Request {
        failed: bool,                            // the disk did not take something of it
        from: Vec<(PathBuf, u64, u64, usize)>,   // the folders, and how their journals were before it: `len`, `last`, how many `touched`
        files: Vec<PathBuf>,
    }
    /// The file that a name of the program means, and how long it is without what is kept for it.
    #[derive(Clone)]
    struct Look {
        at: PathBuf,
        name: String,
        size: u64,
    }
    struct State {
        pairs: BTreeMap<PathBuf, Pair>,
        alone: Vec<PathBuf>,                       // folders in which no journal can stand
        seen: Vec<PathBuf>,                        // folders in which nothing is left from before
        others: Vec<PathBuf>,                      // journals there that another server has
        kept: BTreeMap<PathBuf, Vec<(u64, Kept)>>, // with the turn in which the disk is asked for it
        looks: BTreeMap<String, Look>,             // what was looked up since the files were written, for who writes there next
        request: Option<Request>,
        asks: Vec<Arc<File>>,                      // journals with something that the disk has not confirmed
        turn: u64,
        sure: u64, // the disk has everything of this turn and before
        serving: bool,
    }
    static STATE: Mutex<State> = Mutex::new(State {
        pairs: BTreeMap::new(),
        alone: Vec::new(),
        seen: Vec::new(),
        others: Vec::new(),
        kept: BTreeMap::new(),
        looks: BTreeMap::new(),
        request: None,
        asks: Vec::new(),
        turn: 1,
        sure: 0,
        serving: false,
    });
    type Answer = Box<dyn FnOnce() + Send>;
    static WAITING: Mutex<Vec<Answer>> = Mutex::new(Vec::new());
    static CALL: Condvar = Condvar::new();
    static UNSURE: AtomicBool = AtomicBool::new(false); // something was written down that the disk may not have yet. Changes only with STATE
    static WORK: Condvar = Condvar::new(); // goes with STATE: there is something for the files

    thread_local! {
        static INSIDE: Cell<bool> = const { Cell::new(false) }; // this thread works out a request
        static WROTE: Cell<bool> = const { Cell::new(false) }; // which wrote something, or tried to
    }

    fn state() -> MutexGuard<'static, State> {
        STATE.lock().unwrap_or_else(|e| e.into_inner())
    }

    // ---- files
    fn at(file: &File, bytes: &[u8], from: u64) -> Result<()> {
        #[cfg(unix)]
        return std::os::unix::fs::FileExt::write_all_at(file, bytes, from);
        #[cfg(windows)]
        {
            let mut done = 0;
            while done < bytes.len() {
                match std::os::windows::fs::FileExt::seek_write(file, &bytes[done..], from + done as u64) {
                    Ok(0) => return Err(ErrorKind::WriteZero.into()),
                    Ok(n) => done += n,
                    Err(e) if e.kind() == ErrorKind::Interrupted => {}
                    Err(e) => return Err(e),
                }
            }
            Ok(())
        }
    }
    /// The names in a folder are on the disk. Windows sees to that itself, and cannot be asked.
    fn names_sure(folder: &Path) -> Result<()> {
        if cfg!(windows) { Ok(()) } else { File::open(folder)?.sync_all() }
    }
    fn file_sure(path: &Path) -> Result<()> {
        let write = || OpenOptions::new().write(true).open(path);
        match if cfg!(windows) { write() } else { File::open(path).or_else(|_| write()) } {
            Err(e) if e.kind() == ErrorKind::NotFound => Ok(()), // it was removed
            file => file?.sync_all(),
        }
    }
    fn folder(path: &Path) -> PathBuf {
        path.parent().filter(|f| !f.as_os_str().is_empty()).unwrap_or(Path::new(".")).to_path_buf()
    }
    /// The file that a path means: one name for each. A link is the file to which it points.
    fn target(s: &State, path: &str) -> PathBuf {
        let mut at = PathBuf::from(path);
        for _ in 0..40 {
            if let Ok(whole) = std::fs::canonicalize(&at) {
                return whole;
            }
            if let (Ok(folder), Some(name)) = (std::fs::canonicalize(folder(&at)), at.file_name()) {
                at = folder.join(name);
            }
            match std::fs::read_link(&at) {
                Ok(to) => at = folder(&at).join(to), // it points to a file that is not there yet
                Err(_) => break,
            }
        }
        if s.pairs.get(&folder(&at)).is_some_and(|p| p.folds) && !s.kept.contains_key(&at) {
            let small = |p: &Path| p.to_string_lossy().to_lowercase();
            if let Some(same) = s.kept.keys().find(|k| small(k) == small(&at)) {
                return same.clone();
            }
        }
        at
    }
    /// A whole text takes the place of a file. Nobody waits for the disk: the journal has it.
    fn put(at: &Path, text: &[u8]) -> Result<()> {
        let new = at.with_file_name(format!("{MARK}{}-new", std::process::id()));
        let make = || -> Result<()> {
            let mut file = File::create(&new)?;
            let _ = file.try_lock(); // whoever looks for journals of ended servers leaves it alone
            file.write_all(text)?;
            if let Ok(old) = std::fs::metadata(at) {
                file.set_permissions(old.permissions())?;
            }
            drop(file);
            std::fs::rename(&new, at)
        };
        make().inspect_err(|_| {
            let _ = std::fs::remove_file(&new);
        })
    }
    /// A text is added to a file, whole or not at all.
    fn add(at: &Path, text: &[u8]) -> Result<()> {
        let mut file = OpenOptions::new().append(true).create(true).open(at)?;
        let old = file.metadata()?.len();
        let mut done = 0;
        while done < text.len() {
            match file.write(&text[done..]) {
                Ok(n) if n > 0 => done += n,
                Err(e) if e.kind() == ErrorKind::Interrupted => {}
                failed => {
                    let now = file.metadata()?.len();
                    if done > 0 && now == old + done as u64 {
                        file.set_len(old)?; // nobody else has added anything meanwhile
                    }
                    return Err(failed.err().unwrap_or(ErrorKind::WriteZero.into()));
                }
            }
        }
        Ok(())
    }

    // ---- what an ended server left
    struct Record {
        kind: String,
        place: usize,
        name: String,
        text: Vec<u8>,
    }
    fn sum(round: u64, parts: &[&[u8]]) -> u64 {
        let last = round.to_le_bytes();
        let all = parts.iter().flat_map(|p| p.iter()).chain(last.iter());
        all.fold(0xcbf29ce484222325, |h: u64, b| (h ^ u64::from(*b)).wrapping_mul(0x100000001b3))
    }
    /// The records of a journal, as far as they are whole: (round, records, how long they are).
    fn records(all: &[u8]) -> (u64, Vec<Record>, usize) {
        let (mut round, mut out, mut open, mut at) = (0, Vec::new(), Vec::new(), 0);
        while let Some((r, mut record, next)) = one(all, at) {
            if at > 0 && r != round {
                break; // an older round, not written over
            }
            round = r;
            at = next;
            if record.kind == "E" {
                out.append(&mut open);
            } else if record.kind.starts_with(|c: char| c.is_ascii_lowercase()) {
                record.kind.make_ascii_uppercase();
                open.push(record);
            } else {
                out.push(record);
            }
        }
        (round, out, at)
    }
    fn one(all: &[u8], at: usize) -> Option<(u64, Record, usize)> {
        let end = at + all.get(at..)?.iter().take(120).position(|b| *b == b'\n')?;
        let head: Vec<&str> = std::str::from_utf8(&all[at..end]).ok()?.split(' ').collect();
        let [kind, round, place, name, text, check] = head[..] else {
            return None;
        };
        let (round, place) = (round.parse::<u64>().ok()?, place.parse::<u64>().ok()?);
        let (name, text) = (name.parse::<usize>().ok()?, text.parse::<usize>().ok()?);
        let (from, size) = (end + 1, name.checked_add(text)?);
        let body = all.get(from..from.checked_add(size)?)?;
        if format!("{:016x}", sum(round, &[kind.as_bytes(), &place.to_le_bytes(), body])) != check {
            return None;
        }
        let (name, text) = body.split_at(name);
        let name = String::from_utf8(name.to_vec()).ok()?;
        Some((round, Record { kind: kind.to_string(), place: place as usize, name, text: text.to_vec() }, from + size))
    }
    /// What the text is with this one in it, which was added at a place: it may be there, or in part, or the place may be empty after a loss of
    /// power. Another program may have added something before it.
    fn added(have: &mut Vec<u8>, place: usize, text: &[u8]) {
        match have.get(place..) {
            Some(rest) if rest.iter().zip(text).all(|(h, t)| h == t || *h == 0) => {
                let end = (place + text.len()).min(have.len());
                have.splice(place..end, text.iter().copied());
            }
            Some(rest) if rest.windows(text.len().max(1)).any(|w| w == text) => {}
            _ => have.extend_from_slice(text),
        }
    }
    fn finish(dir: &Path, others: &mut Vec<PathBuf>, first: bool) -> Result<()> {
        let mut left = Vec::new();
        let paths: Vec<PathBuf> = if first {
            let marked = |p: &PathBuf| p.file_name().is_some_and(|n| n.to_string_lossy().starts_with(MARK));
            std::fs::read_dir(dir)?.flatten().map(|e| e.path()).filter(marked).collect()
        } else {
            others.iter().filter(|p| p.parent() == Some(dir)).cloned().collect()
        };
        others.retain(|p| p.parent() != Some(dir));
        let until = Instant::now() + BRIEF;
        for path in paths {
            let mut file = match OpenOptions::new().read(true).write(true).open(&path) {
                Err(e) if e.kind() == ErrorKind::NotFound => continue, // done by another one
                file => file?,
            };
            let mut mine = file.try_lock().is_ok();
            while !mine && first && Instant::now() < until {
                std::thread::sleep(Duration::from_millis(5));
                mine = file.try_lock().is_ok();
            }
            if !mine {
                others.push(path); // its server runs
                continue;
            }
            if !path.exists() {
                continue;
            }
            let mut all = Vec::new();
            file.read_to_end(&mut all)?;
            left.push((records(&all), path, file));
        }
        left.sort_by_key(|((round, ..), ..)| *round);
        let sizes: BTreeMap<u64, usize> = left.iter().filter(|((_, r, _), ..)| !r.is_empty()).map(|((round, _, size), ..)| (*round, *size)).collect();
        let mut files: BTreeMap<PathBuf, Option<Vec<u8>>> = BTreeMap::new();
        'all: for ((_, records, _), ..) in &left {
            for r in records {
                let path = dir.join(&r.name);
                if r.kind == "N" {
                    let before = std::str::from_utf8(&r.text).ok().and_then(|t| t.parse::<u64>().ok()).and_then(|n| sizes.get(&n));
                    if before.is_some_and(|size| *size < r.place) {
                        break 'all; // the end of the round before is lost: nothing of what came after it was answered
                    }
                    continue;
                }
                if !files.contains_key(&path) {
                    let text = match std::fs::read(&path) {
                        Err(e) if e.kind() == ErrorKind::NotFound => None,
                        text => Some(text?),
                    };
                    files.insert(path.clone(), text);
                }
                let have = files.get_mut(&path).unwrap();
                match r.kind.as_str() {
                    "W" => *have = Some(r.text.clone()),
                    "R" => *have = None,
                    _ => added(have.get_or_insert_default(), r.place, &r.text),
                }
            }
        }
        for (path, text) in &files {
            match text {
                Some(text) if std::fs::read(path).ok().as_ref() != Some(text) => put(path, text)?,
                None if path.exists() => std::fs::remove_file(path)?,
                _ => {}
            }
            file_sure(path)?;
        }
        if !left.is_empty() {
            names_sure(dir)?;
        }
        for (_, path, _file) in &left {
            std::fs::remove_file(path)?;
        }
        Ok(())
    }
    /// Before a folder is used for the first time: nothing is left there from before.
    fn ready(s: &mut State, dir: &Path) -> Result<()> {
        let first = !s.seen.iter().any(|d| d == dir);
        if first && dir.is_dir() || s.others.iter().any(|p| p.parent() == Some(dir)) {
            finish(dir, &mut s.others, first)?;
        }
        if first {
            s.seen.push(dir.to_path_buf());
        }
        Ok(())
    }

    // ---- the journal
    fn journal(dir: &Path, round: u64) -> Result<Journal> {
        let mut n = 0;
        loop {
            let path = dir.join(format!("{MARK}{}-{n}", std::process::id()));
            match OpenOptions::new().read(true).write(true).create_new(true).open(&path) {
                Err(e) if e.kind() == ErrorKind::AlreadyExists => n += 1, // in a container every server has the same number
                file => {
                    let file = file?;
                    file.try_lock().map_err(Error::from)?;
                    let room = at(&file, &[0; ROOM as usize], 0).map_or(0, |()| ROOM);
                    return Ok(Journal { path, file: Arc::new(file), len: 0, room, round, first: 0, last: 0, touched: Vec::new() });
                }
            }
        }
    }
    /// The journals of a folder. false: none can stand there.
    fn open(s: &mut State, dir: &Path) -> Result<bool> {
        if s.pairs.contains_key(dir) {
            return Ok(true);
        }
        if s.alone.iter().any(|d| d == dir) {
            return Ok(false);
        }
        let round = SystemTime::now().duration_since(UNIX_EPOCH).map_or(1, |d| d.as_nanos() as u64);
        let now = match journal(dir, round) {
            Err(e) if matches!(e.kind(), ErrorKind::PermissionDenied | ErrorKind::ReadOnlyFilesystem) => {
                s.alone.push(dir.to_path_buf());
                return Ok(false);
            }
            now => now?,
        };
        let gone = |j: &Journal| {
            let _ = std::fs::remove_file(&j.path);
        };
        let other = journal(dir, 0).inspect_err(|_| gone(&now))?;
        names_sure(dir).inspect_err(|_| [&now, &other].into_iter().for_each(gone))?;
        let folds = dir.join(now.path.file_name().unwrap_or_default().to_string_lossy().to_uppercase()).exists();
        s.pairs.insert(dir.to_path_buf(), Pair { now, other, since: Instant::now(), folds });
        Ok(true)
    }
    fn write(j: &mut Journal, kind: &str, place: u64, name: &str, text: &str) -> Result<()> {
        let tail = if kind == "E" { 0 } else { TAIL }; // its room is there already
        let check = sum(j.round, &[kind.as_bytes(), &place.to_le_bytes(), name.as_bytes(), text.as_bytes()]);
        let mut line = format!("{kind} {} {place} {} {} {check:016x}\n{name}{text}", j.round, name.len(), text.len()).into_bytes();
        let end = j.len + line.len() as u64;
        line.resize(line.len() + tail as usize, 0);
        if end + tail > j.room {
            let (from, more) = (j.room.max(j.len), vec![0; (ROOM as usize).max(line.len())]);
            if at(&j.file, &more, from).is_ok() {
                j.room = from + more.len() as u64; // otherwise there is less than that, and this one may still fit
            }
        }
        at(&j.file, &line, j.len)?; // one that is not whole does not count, and the next is written over it
        j.len = end;
        Ok(())
    }
    fn note(s: &mut State, kind: &str, at: &Path, name: &str, place: u64, text: &str) -> Result<()> {
        let (turn, dir) = (s.turn, folder(at));
        let pair = s.pairs.get_mut(&dir).ok_or(ErrorKind::NotFound)?;
        if INSIDE.get() {
            let was = (dir, pair.now.len, pair.now.last, pair.now.touched.len());
            write(&mut pair.now, &kind.to_lowercase(), place, name, text)?;
            let request = s.request.get_or_insert_default();
            if !request.from.iter().any(|f| f.0 == was.0) {
                request.from.push(was);
            }
            if !request.files.iter().any(|f| f == at) {
                request.files.push(at.to_path_buf());
            }
        } else {
            write(&mut pair.now, kind, place, name, text)?;
        }
        if pair.now.touched.is_empty() {
            pair.now.first = turn;
        }
        pair.now.last = turn;
        if !pair.now.touched.iter().any(|t| t == at) {
            pair.now.touched.push(at.to_path_buf());
        }
        ask(&mut s.asks, &pair.now.file);
        WORK.notify_one();
        Ok(())
    }
    fn ask(asks: &mut Vec<Arc<File>>, file: &Arc<File>) {
        UNSURE.store(true, SeqCst);
        if !asks.iter().any(|f| Arc::ptr_eq(f, file)) {
            asks.push(file.clone());
        }
    }
    /// The turn of what is written now.
    fn now(s: &State) -> u64 {
        if s.request.is_some() { OPEN } else { s.turn }
    }
    /// What this request wrote is kept, all of it, or is as if it had never been written.
    fn close(s: &mut State, keep: bool) {
        let Some(request) = s.request.take() else {
            return;
        };
        let turn = s.turn;
        for (dir, len, last, touched) in request.from {
            let Some(pair) = s.pairs.get_mut(&dir) else {
                continue;
            };
            if keep {
                certain(write(&mut pair.now, "E", 0, "", ""));
                pair.now.last = turn;
                ask(&mut s.asks, &pair.now.file);
            } else {
                (pair.now.len, pair.now.last) = (len, last); // the next record is written over it
                pair.now.touched.truncate(touched);
            }
        }
        for at in request.files {
            let Some(mut kept) = s.kept.remove(&at) else {
                continue;
            };
            let from = kept.iter().position(|(n, _)| *n == OPEN).unwrap_or(kept.len());
            let new = kept.split_off(from);
            for (_, by) in new.into_iter().filter(|_| keep) {
                keep_it(&mut kept, turn, by);
            }
            if !kept.is_empty() {
                s.kept.insert(at, kept);
            }
        }
    }
    /// What was kept in this turn is not needed any more once the file is another one; what was kept before it may be all that the disk has.
    fn keep_it(kept: &mut Vec<(u64, Kept)>, turn: u64, by: Kept) {
        match (kept.last_mut(), by) {
            (Some((n, Kept::More(t) | Kept::Whole(t))), Kept::More(more)) if *n == turn => t.push_str(&more),
            (_, Kept::More(more)) => kept.push((turn, Kept::More(more))),
            (_, by) => {
                kept.retain(|(n, _)| *n < turn);
                kept.push((turn, by));
            }
        }
    }
    /// Did the disk fail, or was it only asked for something that cannot be, as a file in no folder? `naya check` finds that too, and it is a refusal like any other.
    fn heard<T>(s: &mut State, done: &Result<T>) {
        use ErrorKind::{InvalidFilename, InvalidInput, IsADirectory, NotADirectory, NotFound};
        let asked = |e: &Error| matches!(e.kind(), InvalidFilename | InvalidInput | IsADirectory | NotADirectory | NotFound);
        if INSIDE.get() && s.serving {
            WROTE.set(true);
            if done.as_ref().is_err_and(|e| !asked(e)) {
                s.request.get_or_insert_default().failed = true;
            }
        }
    }
    /// A request has its turn.
    pub fn opened() {
        INSIDE.set(true);
        WROTE.set(false);
    }
    /// It is over, and still holds what it changes. false: it stopped.
    pub fn closed(keep: bool) {
        INSIDE.set(false);
        if WROTE.replace(false) {
            close(&mut state(), keep);
        }
    }
    /// What it answers. One that is refused because the disk failed leaves nothing.
    pub fn answered(answer: crate::Response) -> crate::Response {
        if WROTE.get() && answer.status >= 400 {
            let s = &mut state();
            if s.request.as_ref().is_some_and(|r| r.failed) {
                close(s, false);
            }
        }
        answer
    }
    fn certain(done: Result<()>) {
        if let Err(e) = done {
            eprintln!("stopped: cannot tell whether everything was saved: {e}"); // neither yes nor no would be true
            std::process::exit(1);
        }
    }

    // ---- what the program does
    /// Is this a case for the journal? Its path and its name.
    fn meant(s: &mut State, path: &str) -> Result<Option<(PathBuf, String)>> {
        if path.is_empty() || path.ends_with('/') || path.ends_with("/.") {
            return Ok(None);
        }
        let at = target(s, path);
        let dir = folder(&at);
        let other = std::fs::symlink_metadata(&at).is_ok_and(|m| !m.is_file());
        if !other {
            ready(s, &dir)?;
        }
        let name = at.file_name().and_then(|n| n.to_str()).map(|n| n.to_string());
        Ok(name.filter(|_| s.serving && !other && dir.is_dir()).map(|name| (at, name)))
    }
    /// None: the program does it itself, as one without a server.
    pub fn append(path: &str, text: &str) -> Option<Result<()>> {
        let s = &mut state();
        let mut go = || -> Result<Option<()>> {
            let Some(Look { at, name, size: there }) = look(s, path)? else {
                return Ok(None);
            };
            if !open(s, &folder(&at))? {
                return add(&at, text.as_bytes()).and_then(|()| file_sure(&at)).map(Some);
            }
            let size = |n: u64, k: &(u64, Kept)| match &k.1 {
                Kept::More(t) => n + t.len() as u64,
                Kept::Whole(t) => t.len() as u64,
                Kept::Gone => 0,
            };
            let place = s.kept.get(&at).map_or(there, |k| k.iter().fold(there, size));
            note(s, "A", &at, &name, place, text)?;
            let turn = now(s);
            keep_it(s.kept.entry(at).or_default(), turn, Kept::More(text.to_string()));
            Ok(Some(()))
        };
        let done = go();
        heard(s, &done);
        done.transpose()
    }
    /// The file that is to be written. Everybody waits while it is looked up, so that is done once for all who write between two waits for the
    /// disk: as long as something is kept for the file. After that it may be another one, or may not be written any more.
    fn look(s: &mut State, path: &str) -> Result<Option<Look>> {
        if let Some(known) = s.looks.get(path).filter(|l| s.kept.contains_key(&l.at)) {
            return Ok(Some(known.clone()));
        }
        let Some((at, name)) = meant(s, path)? else {
            return Ok(None);
        };
        let size = size_of(&at)?;
        let new = Look { at, name, size };
        s.looks.insert(path.to_string(), new.clone());
        Ok(Some(new))
    }
    /// How long a file is that may be written. One that is not there is not made here, but there can be one with this name.
    fn size_of(at: &Path) -> Result<u64> {
        match std::fs::symlink_metadata(at) {
            Err(e) if e.kind() == ErrorKind::NotFound => Ok(0),
            there => OpenOptions::new().append(true).open(at).and(there).map(|m| m.len()),
        }
    }
    pub fn whole(path: &str, text: &str) -> Option<Result<()>> {
        let s = &mut state();
        let mut go = || -> Result<Option<()>> {
            let Some(Look { at, name, .. }) = look(s, path)? else {
                return Ok(None);
            };
            if !open(s, &folder(&at))? {
                return Ok(None);
            }
            note(s, "W", &at, &name, 0, text)?;
            let turn = now(s);
            keep_it(s.kept.entry(at).or_default(), turn, Kept::Whole(text.to_string()));
            Ok(Some(()))
        };
        let done = go();
        heard(s, &done);
        done.transpose()
    }
    pub fn remove(path: &str) -> Result<()> {
        let s = &mut state();
        let done = removed(s, path);
        heard(s, &done);
        done
    }
    fn removed(s: &mut State, path: &str) -> Result<()> {
        let given = Path::new(path);
        let link = std::fs::symlink_metadata(given).is_ok_and(|m| m.is_symlink());
        let Some((at, name)) = meant(s, path)?.filter(|_| !link) else {
            settle(s)?;
            std::fs::remove_file(given)?;
            return if s.serving { names_sure(&folder(given)) } else { Ok(()) };
        };
        if !is_there(s, &at) {
            return Err(ErrorKind::NotFound.into());
        }
        if !open(s, &folder(&at))? {
            return std::fs::remove_file(&at).and_then(|()| names_sure(&folder(&at)));
        }
        note(s, "R", &at, &name, 0, "")?;
        let turn = now(s);
        keep_it(s.kept.entry(at).or_default(), turn, Kept::Gone);
        Ok(())
    }
    pub fn read(path: &str) -> Result<String> {
        let mut s = state();
        let at = target(&s, path);
        ready(&mut s, &folder(&at))?;
        let Some(kept) = s.kept.get(&at) else {
            drop(s);
            return std::fs::read_to_string(path);
        };
        let from = kept.iter().rposition(|(_, k)| !matches!(k, Kept::More(_)));
        let mut all = match from {
            Some(_) => String::new(),
            None => match std::fs::read_to_string(&at) {
                Err(e) if e.kind() == ErrorKind::NotFound => String::new(), // it was removed before, and is begun again
                text => text?,
            },
        };
        for (_, k) in &kept[from.unwrap_or(0)..] {
            match k {
                Kept::Whole(t) | Kept::More(t) => all.push_str(t),
                Kept::Gone if matches!(kept.last(), Some((_, Kept::Gone))) => return Err(ErrorKind::NotFound.into()),
                Kept::Gone => {}
            }
        }
        Ok(all)
    }
    fn is_there(s: &State, at: &Path) -> bool {
        match s.kept.get(at).and_then(|k| k.last()) {
            Some((_, k)) => !matches!(k, Kept::Gone),
            None => at.exists() && !at.is_dir(),
        }
    }
    pub fn there(path: &str) -> bool {
        let s = &mut state();
        let at = target(s, path);
        let _ = ready(s, &folder(&at)); // what goes wrong is told to whoever reads it
        is_there(s, &at) && !(path.ends_with('/') || path.ends_with("/."))
    }
    /// The names in a folder, as the program left them.
    pub fn listed(path: &str) -> Result<Vec<String>> {
        let s = &mut state();
        let dir = std::fs::canonicalize(path)?;
        ready(s, &dir)?;
        let mut names = Vec::new();
        for entry in std::fs::read_dir(&dir)? {
            names.push(entry?.file_name().into_string().map_err(|_| Error::from(ErrorKind::InvalidData))?);
        }
        names.retain(|n| !n.starts_with(MARK));
        for at in s.kept.keys().filter(|k| k.parent() == Some(&dir)) {
            let name = at.file_name().unwrap_or_default().to_string_lossy().to_string();
            names.retain(|n| *n != name);
            if is_there(s, at) {
                names.push(name);
            }
        }
        names.sort();
        Ok(names)
    }

    // ---- the files follow
    /// Everything that the disk has for certain goes into the files themselves. What does not work now, as on a full disk, is tried again.
    fn fill(s: &mut State) {
        s.looks.clear();
        let sure = s.sure;
        s.kept.retain(|at, kept| {
            let n = kept.iter().take_while(|(n, _)| *n <= sure).count();
            let from = kept[..n].iter().rposition(|(_, k)| !matches!(k, Kept::More(_)));
            let mut text = String::new();
            for (_, k) in &kept[from.unwrap_or(0)..n] {
                if let Kept::Whole(t) | Kept::More(t) = k {
                    text.push_str(t);
                }
            }
            let done = match from {
                _ if n == 0 => return true,
                None => add(at, text.as_bytes()),
                Some(k) if k + 1 == n && matches!(kept[k].1, Kept::Gone) => match std::fs::remove_file(at) {
                    Err(e) if e.kind() == ErrorKind::NotFound => Ok(()),
                    done => done,
                },
                Some(_) => put(at, text.as_bytes()),
            };
            if done.is_ok() {
                kept.drain(..n);
            }
            !kept.is_empty()
        });
    }
    /// The other journal is taken when it is empty and this one has been used for a while.
    fn turn(s: &mut State) {
        let sure = s.sure;
        let open = |dir: &PathBuf| s.request.as_ref().is_some_and(|r| r.from.iter().any(|f| f.0 == *dir));
        for (_, pair) in s.pairs.iter_mut().filter(|(dir, _)| !open(dir)) {
            let begun = !pair.now.touched.is_empty() && pair.now.first <= sure; // the disk knows that this round is there
            if !begun || pair.other.len > 0 || pair.since.elapsed() < TURN && pair.now.len < LONG {
                continue;
            }
            pair.other.round = pair.now.round + 1;
            let (before, size) = (pair.now.round.to_string(), pair.now.len);
            if write(&mut pair.other, "N", size, "", &before).is_ok() {
                std::mem::swap(&mut pair.now, &mut pair.other);
                pair.since = Instant::now();
            }
        }
    }
    /// The journals whose files are to be asked for: (folder, journal, files).
    fn full(s: &State) -> Vec<(PathBuf, Arc<File>, Vec<PathBuf>)> {
        let old = s.pairs.iter().filter(|(_, p)| p.other.len > 0 && p.other.last <= s.sure);
        let done = |p: &Pair| !p.other.touched.iter().any(|t| s.kept.get(t).is_some_and(|k| k[0].0 <= p.other.last));
        old.filter(|(_, p)| done(p)).map(|(d, p)| (d.clone(), p.other.file.clone(), p.other.touched.clone())).collect()
    }
    fn empty(dir: &Path, journal: &File, touched: &[PathBuf]) -> Result<()> {
        for path in touched {
            file_sure(path)?;
        }
        names_sure(dir)?;
        at(journal, &[0; 64], 0)?;
        journal.sync_all() // before the other one is emptied: otherwise this one could be taken for what came last
    }
    fn emptied(s: &mut State, dir: &Path) {
        if let Some(p) = s.pairs.get_mut(dir) {
            p.other.len = 0;
            p.other.touched.clear();
            if p.other.room > LONG && p.other.file.set_len(ROOM).is_ok() {
                p.other.room = ROOM;
            }
        }
    }
    /// Everything into the files, now, and the journals are empty.
    fn settle(s: &mut State) -> Result<()> {
        close(s, true); // a request that removes a link: what it wrote before that is kept in any case
        s.asks.clear();
        for j in s.pairs.values().flat_map(|p| [&p.other, &p.now]).filter(|j| j.len > 0) {
            certain(j.file.sync_data()); // all of them: the other thread may be asking for one right now, and it is not known yet how that ends
        }
        s.sure = s.turn;
        s.turn += 1;
        fill(s);
        if !s.kept.is_empty() {
            return Err(ErrorKind::StorageFull.into());
        }
        for (dir, p) in &mut s.pairs {
            for j in [&mut p.other, &mut p.now] {
                if j.len > 0 {
                    empty(dir, &j.file, &j.touched)?;
                    (j.len, j.round) = (0, j.round + 2);
                    j.touched.clear();
                }
            }
        }
        Ok(())
    }
    fn follow() {
        let mut s = state();
        loop {
            while s.kept.is_empty() && s.pairs.values().all(|p| p.now.touched.is_empty() && p.other.len == 0) {
                s = WORK.wait(s).unwrap_or_else(|e| e.into_inner());
            }
            drop(s);
            std::thread::sleep(SOON);
            then(|| ()); // also what nobody waits for: a request may write and then take its time
            s = state();
            fill(&mut s);
            turn(&mut s);
            let full = full(&s);
            if !full.is_empty() {
                drop(s);
                let done: Vec<_> = full.iter().map(|(dir, file, touched)| empty(dir, file, touched)).collect();
                s = state();
                for ((dir, _, touched), done) in full.iter().zip(done) {
                    if done.is_ok() {
                        emptied(&mut s, dir);
                    } else {
                        // the disk did not take a file: it gets a new place there, and is asked for again
                        for path in touched {
                            let _ = std::fs::read(path).and_then(|text| put(path, &text));
                        }
                    }
                }
            }
        }
    }

    // ---- the answers
    /// The answer goes out when everything that is written down now is on the disk.
    pub fn then(answer: impl FnOnce() + Send + 'static) {
        if !UNSURE.load(SeqCst) {
            return answer();
        }
        WAITING.lock().unwrap().push(Box::new(answer));
        CALL.notify_one();
    }
    fn answers() {
        loop {
            let mut waiting = WAITING.lock().unwrap();
            while waiting.is_empty() {
                waiting = CALL.wait(waiting).unwrap();
            }
            let all = std::mem::take(&mut *waiting);
            drop(waiting);
            let mut s = state();
            let (files, turn) = (std::mem::take(&mut s.asks), s.turn);
            s.turn += 1;
            drop(s);
            for file in files {
                certain(file.sync_data());
            }
            let mut s = state();
            s.sure = s.sure.max(turn);
            if s.asks.is_empty() {
                UNSURE.store(false, SeqCst); // nobody has written anything down since
            }
            fill(&mut s); // whoever is told yes finds it in the file, with any program
            drop(s);
            for answer in all {
                answer();
            }
        }
    }
    /// Before the door opens: the journals are made here, and the first customer does not wait for that.
    pub fn prepare() {
        let s = &mut state();
        let here = std::fs::canonicalize(".").unwrap_or_default();
        for dir in s.seen.clone().iter().filter(|d| d.starts_with(&here)) {
            let _ = open(s, dir); // one that cannot be made is told to the request that needs it
        }
        for j in s.pairs.values().flat_map(|p| [&p.now, &p.other]) {
            let _ = j.file.sync_all(); // its room too. Whether a record is there is asked later
        }
    }
    /// The server begins. What was written before it is where a program without a server has it.
    pub fn begin() {
        static ONCE: Once = Once::new();
        ONCE.call_once(|| {
            std::thread::spawn(answers);
            std::thread::spawn(follow);
        });
        let s = &mut state();
        s.serving = true;
    }
    /// The server has ended: the files have everything, and the journals are gone.
    pub fn end() {
        let s = &mut state();
        s.serving = false;
        if let Err(e) = settle(s) {
            eprintln!("not everything is in the files yet: {e}. The next start does it"); // from the journals
            return;
        }
        for (_, p) in std::mem::take(&mut s.pairs) {
            for j in [p.now, p.other] {
                let _ = std::fs::remove_file(j.path);
            }
        }
    }
}
'''
