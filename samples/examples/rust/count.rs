pub fn long_lines(path: &str, least: i64) -> Result<i64, String> {
    let text = std::fs::read_to_string(path).map_err(|e| e.to_string())?;
    Ok(text.lines().filter(|l| l.chars().count() as i64 >= least).count() as i64)
}
