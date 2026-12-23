pub fn root(n: i64) -> Result<i64, String> {
    if n < 0 {
        return Err("no root of a negative number".to_string());
    }
    Ok((n as f64).sqrt() as i64)
}
