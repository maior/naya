struct User {
    name: String,
    age: i64,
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
    for n in ["박", "정"] {
        match find(&users, n) {
            Some(u) => println!("{}", u.age),
            None => println!("없음"),
        }
    }
}
