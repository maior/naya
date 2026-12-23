enum Status {
    Pending,
    Paid(i64),
    Shipped(i64, String),
    Cancelled(String),
}

impl Status {
    fn label(&self) -> &'static str {
        match self {
            Status::Pending => "대기",
            Status::Paid(_) => "결제됨",
            Status::Shipped(_, _) => "배송됨",
            Status::Cancelled(_) => "취소됨",
        }
    }
}

struct Order {
    id: u32,
    status: Status,
}

enum Action {
    Pay(u32, i64),
    Ship(u32, String),
    Cancel(u32, String),
}

impl Action {
    fn id(&self) -> u32 {
        match self {
            Action::Pay(id, _) | Action::Ship(id, _) | Action::Cancel(id, _) => *id,
        }
    }
}

fn apply(order: &mut Order, action: &Action) {
    match action {
        Action::Pay(_, amount) => match order.status {
            Status::Pending => order.status = Status::Paid(*amount),
            _ => println!("주문 {}: 결제 불가 ({})", order.id, order.status.label()),
        },
        Action::Ship(_, tracking) => match order.status {
            Status::Paid(amount) => order.status = Status::Shipped(amount, tracking.clone()),
            _ => println!("주문 {}: 배송 불가 ({})", order.id, order.status.label()),
        },
        Action::Cancel(_, reason) => match order.status {
            Status::Pending | Status::Paid(_) => order.status = Status::Cancelled(reason.clone()),
            _ => println!("주문 {}: 취소 불가 ({})", order.id, order.status.label()),
        },
    }
}

fn main() {
    let mut orders: Vec<Order> = (1..=3).map(|id| Order { id, status: Status::Pending }).collect();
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
        if let Some(o) = orders.iter_mut().find(|o| o.id == a.id()) {
            apply(o, a);
        }
    }
    let mut revenue = 0;
    for o in &orders {
        match &o.status {
            Status::Pending => println!("주문 {}: 대기", o.id),
            Status::Paid(a) => {
                println!("주문 {}: 결제됨 {}원", o.id, a);
                revenue += a;
            }
            Status::Shipped(a, t) => {
                println!("주문 {}: 배송됨 {}원 {}", o.id, a, t);
                revenue += a;
            }
            Status::Cancelled(r) => println!("주문 {}: 취소됨 ({})", o.id, r),
        }
    }
    println!("매출: {}", revenue);
}
