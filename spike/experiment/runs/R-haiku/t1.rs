struct User {
    name: String,
    age: i32,
}

fn main() {
    let users = vec![
        User { name: "김".to_string(), age: 34 },
        User { name: "이".to_string(), age: 19 },
        User { name: "박".to_string(), age: 41 },
        User { name: "최".to_string(), age: 27 },
    ];

    let sum: i32 = users.iter().map(|u| u.age).sum();
    let avg = sum / users.len() as i32;
    println!("{}", avg);

    for u in users.iter().filter(|u| u.age > 30) {
        println!("{}", u.name);
    }
}
