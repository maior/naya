use std::io::{BufRead, IsTerminal, Write};
use std::process::{Command, Stdio};

pub fn start(program: &str, words: &[String]) -> Result<i64, String> {
    let s = Command::new(program).args(words).status().map_err(|e| e.to_string())?;
    Ok(s.code().unwrap_or(1) as i64)
}

pub fn hear(program: &str, words: &[String]) -> Result<String, String> {
    let o = Command::new(program).args(words).stderr(Stdio::inherit()).output().map_err(|e| e.to_string())?;
    String::from_utf8(o.stdout).map_err(|e| e.to_string())
}

pub fn ask_line(prompt: &str) -> Option<String> {
    print!("{prompt}");
    std::io::stdout().flush().ok()?;
    let mut s = String::new();
    match std::io::stdin().lock().read_line(&mut s) {
        Ok(n) if n > 0 => Some(s.trim_end().to_string()),
        _ => None,
    }
}

pub fn by_hand() -> bool {
    std::io::stdin().is_terminal()
}
