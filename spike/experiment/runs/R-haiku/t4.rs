enum Shape {
    Circle(i64),
    Rect(i64, i64),
    Empty,
}

fn area(s: &Shape) -> i64 {
    match s {
        Shape::Circle(r) => 3 * r * r,
        Shape::Rect(w, h) => w * h,
        Shape::Empty => 0,
    }
}

fn main() {
    let shapes = vec![
        Shape::Circle(2),
        Shape::Rect(3, 4),
        Shape::Empty,
        Shape::Circle(1),
    ];

    let mut total = 0;
    for s in &shapes {
        let a = area(s);
        println!("{}", a);
        total += a;
    }
    println!("{}", total);
}
