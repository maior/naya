struct Item {
    name: String,
    qty: i64,
}

fn take(item: &mut Item, n: i64) {
    item.qty -= n;
}

fn main() {
    let mut apple = Item { name: "사과".to_string(), qty: 5 };
    let mut pear = Item { name: "배".to_string(), qty: 2 };
    take(&mut apple, 3);
    take(&mut pear, 1);
    take(&mut apple, 1);
    println!("{} {}", apple.name, apple.qty);
    println!("{} {}", pear.name, pear.qty);
}
