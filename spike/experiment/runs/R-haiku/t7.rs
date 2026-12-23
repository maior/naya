struct User {
    name: String,
    age: i32,
}

fn oldest(users: &[User]) -> Option<&User> {
    users.iter().max_by_key(|u| u.age)
}

fn main() {
    let users = vec![
        User { name: "김".to_string(), age: 34 },
        User { name: "이".to_string(), age: 19 },
        User { name: "박".to_string(), age: 41 },
        User { name: "최".to_string(), age: 27 },
    ];

    if let Some(u) = oldest(&users) {
        println!("{} {}", u.name, u.age);
    }
}
