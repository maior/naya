enum Shape {
    Circle { r: i64 },
    Rect { w: i64, h: i64 },
    Empty,
}

fn area(s: &Shape) -> i64 {
    match s {
        Shape::Circle { r } => 3 * r * r,
        Shape::Rect { w, h } => w * h,
        Shape::Empty => 0,
    }
}

fn main() {
    let shapes = vec![
        Shape::Circle { r: 2 },
        Shape::Rect { w: 3, h: 4 },
        Shape::Empty,
        Shape::Circle { r: 1 },
    ];
    let mut sum = 0;
    for s in &shapes {
        let a = area(s);
        println!("{}", a);
        sum += a;
    }
    println!("{}", sum);
}
