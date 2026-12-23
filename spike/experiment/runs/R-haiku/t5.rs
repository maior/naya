fn main() -> Result<(), Box<dyn std::error::Error>> {
    let nums = ["12", "30", "7"];

    let mut total: i32 = 0;
    for s in nums.iter() {
        let n: i32 = s.parse()?;
        total += n;
    }
    println!("{}", total);

    let bad: i32 = "x1".parse()?;
    println!("{}", bad);

    Ok(())
}
