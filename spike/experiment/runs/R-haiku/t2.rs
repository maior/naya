struct User {
    name: String,
    age: i32,
}

fn find<'a>(users: &'a [User], name: &str) -> Option<&'a User> {
    users.iter().find(|u| u.name == name)
}

fn main() {
    let users = vec![
        User { name: "김".to_string(), age: 34 },
        User { name: "이".to_string(), age: 19 },
        User { name: "박".to_string(), age: 41 },
        User { name: "최".to_string(), age: 27 },
    ];

    match find(&users, "박") {
        Some(u) => println!("{}", u.age),
        None => println!("없음"),
    }

    match find(&users, "정") {
        Some(u) => println!("{}", u.age),
        None => println!("없음"),
    }
}
