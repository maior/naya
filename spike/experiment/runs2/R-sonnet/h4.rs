struct User {
    name: String,
    age: i64,
}

struct Team {
    name: String,
    members: Vec<User>,
}

fn average(t: &Team) -> i64 {
    if t.members.is_empty() {
        return 0;
    }
    let sum: i64 = t.members.iter().map(|u| u.age).sum();
    sum / t.members.len() as i64
}

fn best_team(teams: &[Team]) -> &Team {
    let mut best = &teams[0];
    for t in teams {
        if average(t) > average(best) {
            best = t;
        }
    }
    best
}

fn oldest(t: &Team) -> &User {
    let mut best = &t.members[0];
    for u in &t.members {
        if u.age > best.age {
            best = u;
        }
    }
    best
}

fn report(teams: &[Team]) {
    let b = best_team(teams);
    println!("최고 팀: {} (평균 {})", b.name, average(b));
    let o = oldest(b);
    println!("최고 팀 최고령: {} {}", o.name, o.age);
}

fn u(name: &str, age: i64) -> User {
    User { name: name.to_string(), age }
}

fn main() {
    let mut teams = vec![
        Team { name: "A".to_string(), members: vec![u("김", 34), u("이", 19)] },
        Team { name: "B".to_string(), members: vec![u("박", 41), u("최", 27), u("정", 30)] },
        Team { name: "C".to_string(), members: vec![u("한", 22)] },
    ];
    report(&teams);
    if let Some(t) = teams.iter_mut().find(|t| t.name == "C") {
        t.members.push(u("윤", 60));
    }
    report(&teams);
    for t in &teams {
        println!("{} {}명", t.name, t.members.len());
    }
}
