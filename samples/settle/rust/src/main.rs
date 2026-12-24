//! The same batch in Rust written by hand. The fields stay in the text of the file, nothing is copied.
use std::collections::{BTreeMap, HashMap, HashSet};
use std::fmt::Write;
use std::fs;
use std::process::ExitCode;

const LIMIT: i64 = 9_000_000; // what an account can send in a day

struct Payment<'a> {
    id: &'a str,
    account: &'a str,
    amount: i64,
    country: &'a str,
}

impl<'a> Payment<'a> {
    fn parse(line: &'a str) -> Result<Self, &'static str> {
        let fields: Vec<&str> = line.split(',').collect();
        let &[id, account, amount, country] = fields.as_slice() else {
            return Err("the line must have 4 fields");
        };
        let amount = amount
            .parse()
            .ok()
            .filter(|n| !amount.starts_with('+') && (1..=1_000_000_000_000).contains(n))
            .ok_or("the amount must be a whole number from 1 to 1000000000000")?;
        Ok(Payment {
            id,
            account,
            amount,
            country,
        })
    }

    fn fee(&self) -> i64 {
        let fee = ((self.amount * 25 + 5000) / 10_000).clamp(10, 5000);
        if self.country == "KR" {
            fee
        } else {
            fee * 2
        }
    }
}

#[derive(Default)]
struct Day<'a> {
    sent: HashMap<&'a str, i64>,
    paid: HashSet<&'a str>,
    refused: BTreeMap<&'static str, usize>,
    amounts: i64,
    fees: i64,
}

impl<'a> Day<'a> {
    fn pay(&mut self, line: &'a str) -> Result<i64, &'static str> {
        let p = Payment::parse(line)?;
        if self.paid.contains(p.id) {
            return Err("this id is already paid");
        }
        let sent = self.sent.get(p.account).copied().unwrap_or(0);
        if sent + p.amount > LIMIT {
            return Err("over the limit of the day");
        }
        self.sent.insert(p.account, sent + p.amount);
        self.paid.insert(p.id);
        let fee = p.fee();
        self.amounts += p.amount;
        self.fees += fee;
        Ok(fee)
    }
}

fn run(source: &str, target: &str) -> Result<(), String> {
    let text = fs::read_to_string(source).map_err(|e| format!("cannot read {source}: {e}"))?;
    let mut day = Day::default();
    let mut out = String::from("line,id,fee,result\n");
    for (at, line) in text.split('\n').enumerate() {
        let line = line.trim();
        if line.is_empty() {
            continue;
        }
        let (fee, result) = match day.pay(line) {
            Ok(fee) => (fee, "paid"),
            Err(why) => {
                *day.refused.entry(why).or_default() += 1;
                (0, why)
            }
        };
        let id = line.split(',').next().unwrap_or_default();
        writeln!(out, "{},{id},{fee},{result}", at + 1).map_err(|e| e.to_string())?;
    }
    let new = format!("{target}.new"); // a run that is stopped leaves the old result whole
    fs::write(&new, out)
        .and_then(|()| fs::rename(&new, target))
        .map_err(|e| format!("cannot write {target}: {e}"))?;
    let refused: usize = day.refused.values().sum();
    let paid = day.paid.len();
    println!("{} lines: {paid} paid, {refused} refused", paid + refused);
    println!("amount {}, fees {}", day.amounts, day.fees);
    for (why, n) in &day.refused {
        println!("refused, {why}: {n}");
    }
    Ok(())
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let source = args.first().map_or("payments.csv", String::as_str);
    let target = args.get(1).map_or("settled.csv", String::as_str);
    match run(source, target) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("{e}");
            ExitCode::FAILURE
        }
    }
}
