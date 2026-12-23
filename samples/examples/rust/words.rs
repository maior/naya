// Ordinary Rust. Naya's String comes as &str and Int is i64.
pub fn reversed(text: &str) -> String {
    text.chars().rev().collect()
}

pub fn vowels(text: &str) -> i64 {
    text.chars().filter(|c| "aeiou".contains(*c)).count() as i64
}
