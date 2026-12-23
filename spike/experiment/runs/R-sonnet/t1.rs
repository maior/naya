struct User {
    name: String,
    age: i64,
}

fn main() {
    let users = vec![
        User { name: "김".to_string(), age: 34 },
        User { name: "이".to_string(), age: 19 },
        User { name: "박".to_string(), age: 41 },
        User { name: "최".to_string(), age: 27 },
    ];
    let total: i64 = users.iter().map(|u| u.age).sum();
    println!("{}", total / users.len() as i64);
    for u in users.iter().filter(|u| u.age > 30) {
        println!("{}", u.name);
    }
}
