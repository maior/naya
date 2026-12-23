use std::error::Error;

fn main() -> Result<(), Box<dyn Error>> {
    let mut sum: i64 = 0;
    for s in ["12", "30", "7"] {
        sum += s.parse::<i64>()?;
    }
    println!("{}", sum);
    let n: i64 = "x1".parse()?;
    println!("{}", n);
    Ok(())
}
