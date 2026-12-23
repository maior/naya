use std::sync::{Mutex, RwLock, atomic::{AtomicU64, Ordering}};
use std::time::Duration;
#[derive(Default)]
pub struct Shop { pub stock: i64, pub sold: i64 }
pub static SHOP: RwLock<Shop> = RwLock::new(Shop { stock: 0, sold: 0 });
pub static TICKET: AtomicU64 = AtomicU64::new(0);
pub static LOG: Mutex<Vec<(u64, String, u16, String)>> = Mutex::new(Vec::new());
fn work() { std::thread::sleep(Duration::from_millis(2)); }
fn list(s: &Shop) -> (u16, String) { (200, format!("{{\"stock\":{},\"sold\":{}}}", s.stock, s.sold)) }
fn slow(s: &Shop) -> (u16, String) { std::thread::sleep(Duration::from_millis(20)); list(s) }
fn place(s: &mut Shop, n: i64) -> (u16, String) {
    if s.stock < n { return (409, format!("{{\"error\":\"only {} left\"}}", s.stock)); }
    work(); s.stock -= n; s.sold += n; (201, format!("{{\"left\":{}}}", s.stock))
}
// MODE: right = the lock is held for the whole request; narrow = check and change lock separately (a broken compiler)
pub fn route(method: &str, path: &str, body: &str) -> (u16, String) {
    let narrow = std::env::var("MODE").as_deref() == Ok("narrow");
    let keep = std::env::var("KEEP").is_ok();
    let (t, a) = match (method, path) {
        ("GET", "/products") => { let s = SHOP.read().unwrap(); (TICKET.fetch_add(1, Ordering::SeqCst), list(&s)) }
        ("GET", "/slow") => { let s = SHOP.read().unwrap(); (TICKET.fetch_add(1, Ordering::SeqCst), slow(&s)) }
        ("POST", "/orders") => {
            let Ok(n) = body.trim().parse::<i64>() else { return (400, "{}".into()) };
            if narrow {
                let left = SHOP.read().unwrap().stock;
                if left < n { (TICKET.fetch_add(1, Ordering::SeqCst), (409, format!("{{\"error\":\"only {left} left\"}}"))) }
                else { work(); let mut s = SHOP.write().unwrap(); s.stock -= n; s.sold += n; (TICKET.fetch_add(1, Ordering::SeqCst), (201, format!("{{\"left\":{}}}", s.stock))) }
            } else { let mut s = SHOP.write().unwrap(); (TICKET.fetch_add(1, Ordering::SeqCst), place(&mut s, n)) }
        }
        ("GET", "/log") => {
            let mut l = LOG.lock().unwrap().clone(); l.sort();
            return (200, l.iter().map(|(t, r, s, b)| format!("{t}\t{r}\t{s}\t{b}\n")).collect());
        }
        _ => return (404, "{}".into()),
    };
    if keep { LOG.lock().unwrap().push((t, format!("{method} {path} {}", body.trim()), a.0, a.1.clone())); }
    a
}
pub fn start() -> u16 { SHOP.write().unwrap().stock = std::env::var("STOCK").map_or(50, |s| s.parse().unwrap()); std::env::args().nth(1).unwrap().parse().unwrap() }
