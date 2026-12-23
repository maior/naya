struct Account {
    owner: String,
    balance: i64,
}

fn transfer(list: &mut Vec<Account>, from: &str, to: &str, amount: i64) -> Result<(), String> {
    if amount <= 0 {
        return Err(format!("잘못된 금액: {}", amount));
    }
    let fi = list.iter().position(|a| a.owner == from);
    let ti = list.iter().position(|a| a.owner == to);
    let fi = match fi {
        Some(i) => i,
        None => return Err(format!("없는 계좌: {}", from)),
    };
    let ti = match ti {
        Some(i) => i,
        None => return Err(format!("없는 계좌: {}", to)),
    };
    if list[fi].balance < amount {
        return Err(format!("잔액 부족: {}", from));
    }
    list[fi].balance -= amount;
    list[ti].balance += amount;
    Ok(())
}

fn show(list: &[Account]) {
    let parts: Vec<String> = list
        .iter()
        .map(|a| format!("{} {}", a.owner, a.balance))
        .collect();
    println!("{}", parts.join(", "));
}

fn main() -> Result<(), String> {
    let mut list = vec![
        Account { owner: "김".to_string(), balance: 100 },
        Account { owner: "이".to_string(), balance: 50 },
        Account { owner: "박".to_string(), balance: 0 },
    ];
    transfer(&mut list, "김", "이", 30)?;
    show(&list);
    transfer(&mut list, "이", "박", 70)?;
    show(&list);
    transfer(&mut list, "박", "김", 100)?;
    show(&list);
    Ok(())
}
