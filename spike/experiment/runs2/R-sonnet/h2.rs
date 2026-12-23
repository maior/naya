struct Item {
    name: String,
    qty: i64,
}

enum Event {
    In(String, i64),
    Sell(String, i64),
    Remove(String),
}

fn main() {
    let mut stock = vec![
        Item { name: "사과".to_string(), qty: 5 },
        Item { name: "배".to_string(), qty: 0 },
    ];
    let events = vec![
        Event::In("배".to_string(), 3),
        Event::Sell("사과".to_string(), 2),
        Event::Sell("배".to_string(), 5),
        Event::In("귤".to_string(), 4),
        Event::Sell("감".to_string(), 1),
        Event::Remove("사과".to_string()),
        Event::Sell("귤".to_string(), 1),
    ];
    for ev in events {
        match ev {
            Event::In(name, q) => {
                if let Some(it) = stock.iter_mut().find(|i| i.name == name) {
                    it.qty += q;
                } else {
                    stock.push(Item { name, qty: q });
                }
            }
            Event::Sell(name, q) => {
                if let Some(it) = stock.iter_mut().find(|i| i.name == name) {
                    if it.qty < q {
                        println!("재고 부족: {} ({} < {})", name, it.qty, q);
                    } else {
                        it.qty -= q;
                    }
                } else {
                    println!("없는 상품: {}", name);
                }
            }
            Event::Remove(name) => {
                if let Some(pos) = stock.iter().position(|i| i.name == name) {
                    stock.remove(pos);
                }
            }
        }
    }
    let mut total = 0;
    for it in &stock {
        println!("{} {}", it.name, it.qty);
        total += it.qty;
    }
    println!("총 {}개", total);
}
