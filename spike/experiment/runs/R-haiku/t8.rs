struct User {
    name: String,
    age: i32,
}

fn main() {
    let mut users = vec![
        User { name: "김".to_string(), age: 34 },
        User { name: "이".to_string(), age: 19 },
        User { name: "박".to_string(), age: 41 },
        User { name: "최".to_string(), age: 27 },
    ];

    for u in users.iter_mut() {
        u.age += 1;
    }

    for u in &users {
        println!("{} {}", u.name, u.age);
    }
}
