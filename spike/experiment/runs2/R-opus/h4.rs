struct User {
    name: String,
    age: u32,
}

struct Team {
    name: String,
    members: Vec<User>,
}

fn average_age(team: &Team) -> u32 {
    if team.members.is_empty() {
        return 0;
    }
    let sum: u32 = team.members.iter().map(|u| u.age).sum();
    sum / team.members.len() as u32
}

#[allow(non_snake_case)]
fn bestTeam(teams: &[Team]) -> Option<&Team> {
    let mut best: Option<&Team> = None;
    for t in teams {
        match best {
            Some(b) if average_age(t) <= average_age(b) => {}
            _ => best = Some(t),
        }
    }
    best
}

fn oldest(team: &Team) -> Option<&User> {
    let mut best: Option<&User> = None;
    for u in &team.members {
        match best {
            Some(b) if u.age <= b.age => {}
            _ => best = Some(u),
        }
    }
    best
}

fn print_best(teams: &[Team]) {
    if let Some(t) = bestTeam(teams) {
        println!("최고 팀: {} (평균 {})", t.name, average_age(t));
        if let Some(u) = oldest(t) {
            println!("최고 팀 최고령: {} {}", u.name, u.age);
        }
    }
}

fn user(name: &str, age: u32) -> User {
    User { name: name.to_string(), age }
}

fn main() {
    let mut teams = vec![
        Team { name: "A".to_string(), members: vec![user("김", 34), user("이", 19)] },
        Team { name: "B".to_string(), members: vec![user("박", 41), user("최", 27), user("정", 30)] },
        Team { name: "C".to_string(), members: vec![user("한", 22)] },
    ];
    print_best(&teams);
    if let Some(c) = teams.iter_mut().find(|t| t.name == "C") {
        c.members.push(user("윤", 60));
    }
    print_best(&teams);
    for t in &teams {
        println!("{} {}명", t.name, t.members.len());
    }
}
