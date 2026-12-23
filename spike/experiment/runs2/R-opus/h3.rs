struct Employee {
    name: String,
    boss: Option<String>,
}

fn find<'a>(list: &'a [Employee], name: &str) -> Option<&'a Employee> {
    list.iter().find(|e| e.name == name)
}

fn chain(list: &[Employee], name: &str) -> String {
    match find(list, name) {
        None => "없음".to_string(),
        Some(e) => match &e.boss {
            None => e.name.clone(),
            Some(b) => format!("{} > {}", e.name, chain(list, b)),
        },
    }
}

fn depth(list: &[Employee], name: &str) -> usize {
    match find(list, name) {
        None => 0,
        Some(e) => match &e.boss {
            None => 0,
            Some(b) => 1 + depth(list, b),
        },
    }
}

fn emp(name: &str, boss: Option<&str>) -> Employee {
    Employee { name: name.to_string(), boss: boss.map(|b| b.to_string()) }
}

fn main() {
    let list = vec![
        emp("최", None),
        emp("김", Some("최")),
        emp("박", Some("김")),
        emp("이", Some("김")),
        emp("정", Some("박")),
    ];
    for e in &list {
        println!("{}", chain(&list, &e.name));
    }
    println!("{}", chain(&list, "한"));
    let direct = list.iter().filter(|e| e.boss.as_deref() == Some("김")).count();
    println!("김의 직속 부하: {}", direct);
    let mut best: Option<(&Employee, usize)> = None;
    for e in &list {
        let d = depth(&list, &e.name);
        match best {
            Some((_, bd)) if d <= bd => {}
            _ => best = Some((e, d)),
        }
    }
    if let Some((e, d)) = best {
        println!("가장 깊은 사람: {} ({})", e.name, d);
    }
}
