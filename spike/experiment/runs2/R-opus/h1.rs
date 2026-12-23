use std::fmt;

struct Account {
    owner: String,
    balance: i64,
}

struct TransferError(String);

impl fmt::Debug for TransferError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.0)
    }
}

impl fmt::Display for TransferError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.0)
    }
}

fn find(accounts: &[Account], name: &str) -> Result<usize, TransferError> {
    accounts
        .iter()
        .position(|a| a.owner == name)
        .ok_or_else(|| TransferError(format!("없는 계좌: {}", name)))
}

fn transfer(accounts: &mut [Account], from: &str, to: &str, amount: i64) -> Result<(), TransferError> {
    if amount <= 0 {
        return Err(TransferError(format!("잘못된 금액: {}", amount)));
    }
    let fi = find(accounts, from)?;
    let ti = find(accounts, to)?;
    if accounts[fi].balance < amount {
        return Err(TransferError(format!("잔액 부족: {}", from)));
    }
    accounts[fi].balance -= amount;
    accounts[ti].balance += amount;
    Ok(())
}

fn format_accounts(accounts: &[Account]) -> String {
    accounts
        .iter()
        .map(|a| format!("{} {}", a.owner, a.balance))
        .collect::<Vec<_>>()
        .join(", ")
}

fn main() -> Result<(), TransferError> {
    let mut accounts = vec![
        Account { owner: "김".to_string(), balance: 100 },
        Account { owner: "이".to_string(), balance: 50 },
        Account { owner: "박".to_string(), balance: 0 },
    ];
    let transfers = [("김", "이", 30), ("이", "박", 70), ("박", "김", 100)];
    for (from, to, amount) in transfers.iter() {
        transfer(&mut accounts, from, to, *amount)?;
        println!("{}", format_accounts(&accounts));
    }
    Ok(())
}
