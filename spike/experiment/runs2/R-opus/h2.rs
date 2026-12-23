struct Product {
    name: String,
    qty: i64,
}

enum Event {
    Restock(String, i64),
    Sell(String, i64),
    Remove(String),
}

fn process(inventory: &mut Vec<Product>, event: &Event) {
    match event {
        Event::Restock(name, qty) => {
            if let Some(p) = inventory.iter_mut().find(|p| &p.name == name) {
                p.qty += qty;
            } else {
                inventory.push(Product { name: name.clone(), qty: *qty });
            }
        }
        Event::Sell(name, qty) => match inventory.iter_mut().find(|p| &p.name == name) {
            None => println!("없는 상품: {}", name),
            Some(p) => {
                if p.qty < *qty {
                    println!("재고 부족: {} ({} < {})", name, p.qty, qty);
                } else {
                    p.qty -= qty;
                }
            }
        },
        Event::Remove(name) => {
            inventory.retain(|p| &p.name != name);
        }
    }
}

fn main() {
    let mut inventory = vec![
        Product { name: "사과".to_string(), qty: 5 },
        Product { name: "배".to_string(), qty: 0 },
    ];
    let events = vec![
        Event::Restock("배".to_string(), 3),
        Event::Sell("사과".to_string(), 2),
        Event::Sell("배".to_string(), 5),
        Event::Restock("귤".to_string(), 4),
        Event::Sell("감".to_string(), 1),
        Event::Remove("사과".to_string()),
        Event::Sell("귤".to_string(), 1),
    ];
    for e in &events {
        process(&mut inventory, e);
    }
    let mut total = 0;
    for p in &inventory {
        println!("{} {}", p.name, p.qty);
        total += p.qty;
    }
    println!("총 {}개", total);
}
