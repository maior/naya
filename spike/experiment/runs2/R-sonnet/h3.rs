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

fn main() {
    let mk = |n: &str, b: Option<&str>| Employee {
        name: n.to_string(),
        boss: b.map(|s| s.to_string()),
    };
    let list = vec![
        mk("최", None),
        mk("김", Some("최")),
        mk("박", Some("김")),
        mk("이", Some("김")),
        mk("정", Some("박")),
    ];
    for e in &list {
        println!("{}", chain(&list, &e.name));
    }
    println!("{}", chain(&list, "한"));
    let n = list
        .iter()
        .filter(|e| e.boss.as_deref() == Some("김"))
        .count();
    println!("김의 직속 부하: {}", n);
    let mut best_name = &list[0].name;
    let mut best_depth = depth(&list, best_name);
    for e in &list {
        let d = depth(&list, &e.name);
        if d > best_depth {
            best_depth = d;
            best_name = &e.name;
        }
    }
    println!("가장 깊은 사람: {} ({})", best_name, best_depth);
}
