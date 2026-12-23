#[derive(Clone)]
enum Status {
    Pending,
    Paid(i64),
    Shipped(i64, String),
    Cancelled(String),
}

fn status_name(s: &Status) -> &'static str {
    match s {
        Status::Pending => "대기",
        Status::Paid(_) => "결제됨",
        Status::Shipped(_, _) => "배송됨",
        Status::Cancelled(_) => "취소됨",
    }
}

struct Order {
    id: i64,
    status: Status,
}

enum Action {
    Pay(i64, i64),
    Ship(i64, String),
    Cancel(i64, String),
}

// Applies the action in place; returns an error message on failure.
fn apply(order: &mut Order, action: &Action) -> Option<String> {
    match action {
        Action::Pay(_, amount) => match order.status {
            Status::Pending => {
                order.status = Status::Paid(*amount);
                None
            }
            _ => Some(format!("주문 {}: 결제 불가 ({})", order.id, status_name(&order.status))),
        },
        Action::Ship(_, track) => match order.status.clone() {
            Status::Paid(amount) => {
                order.status = Status::Shipped(amount, track.clone());
                None
            }
            _ => Some(format!("주문 {}: 배송 불가 ({})", order.id, status_name(&order.status))),
        },
        Action::Cancel(_, reason) => match order.status {
            Status::Pending | Status::Paid(_) => {
                order.status = Status::Cancelled(reason.clone());
                None
            }
            _ => Some(format!("주문 {}: 취소 불가 ({})", order.id, status_name(&order.status))),
        },
    }
}

fn target(a: &Action) -> i64 {
    match a {
        Action::Pay(id, _) | Action::Ship(id, _) | Action::Cancel(id, _) => *id,
    }
}

fn main() {
    let mut orders: Vec<Order> = (1..=3)
        .map(|i| Order { id: i, status: Status::Pending })
        .collect();
    let actions = vec![
        Action::Pay(1, 100),
        Action::Pay(2, 50),
        Action::Ship(1, "T-1".to_string()),
        Action::Cancel(2, "고객 요청".to_string()),
        Action::Ship(3, "T-3".to_string()),
        Action::Pay(1, 30),
        Action::Cancel(1, "늦음".to_string()),
    ];
    for a in &actions {
        let id = target(a);
        let mut err = None;
        if let Some(o) = orders.iter_mut().find(|o| o.id == id) {
            err = apply(o, a);
        }
        for o in &orders {
            match &o.status {
                Status::Pending => println!("주문 {}: 대기", o.id),
                Status::Paid(m) => println!("주문 {}: 결제됨 {}원", o.id, m),
                Status::Shipped(m, t) => println!("주문 {}: 배송됨 {}원 {}", o.id, m, t),
                Status::Cancelled(r) => println!("주문 {}: 취소됨 ({})", o.id, r),
            }
        }
        if let Some(e) = err {
            println!("{}", e);
        }
    }
    let mut total = 0;
    for o in &orders {
        match &o.status {
            Status::Paid(m) | Status::Shipped(m, _) => total += *m,
            _ => {}
        }
    }
    println!("매출: {}", total);
}
