// The shop's database. It keeps what it is told; every rule about orders is in the Naya code.
use crate::{Order, Product};
use rusqlite::{params, Connection, OptionalExtension};

fn open(path: &str) -> rusqlite::Result<Connection> {
    let db = Connection::open(path)?;
    db.execute_batch("PRAGMA busy_timeout = 5000;")?;
    Ok(db)
}

// Makes the tables when they are not there, so that the functions that only read need not.
pub fn prepare(path: &str) -> Result<(), String> {
    let work = || {
        open(path)?.execute_batch(
            "CREATE TABLE IF NOT EXISTS product (name TEXT PRIMARY KEY, price INTEGER NOT NULL, stock INTEGER NOT NULL CHECK (stock >= 0));
             CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY, item TEXT NOT NULL, count INTEGER NOT NULL,
                 total INTEGER NOT NULL, parcel TEXT NOT NULL, state TEXT NOT NULL, at INTEGER NOT NULL);",
        )
    };
    work().map_err(|e: rusqlite::Error| e.to_string())
}

pub fn products(path: &str) -> Result<Vec<Product>, String> {
    let work = || -> rusqlite::Result<Vec<Product>> {
        let db = open(path)?;
        let mut q = db.prepare("SELECT name, price, stock FROM product ORDER BY name")?;
        let rows = q.query_map([], |r| Ok(Product { name: r.get(0)?, price: r.get(1)?, stock: r.get(2)? }))?;
        rows.collect()
    };
    work().map_err(|e| e.to_string())
}

pub fn put_product(path: &str, p: &Product) -> Result<(), String> {
    let work = || open(path)?.execute("INSERT OR REPLACE INTO product VALUES (?1, ?2, ?3)", params![p.name, p.price, p.stock]);
    work().map(|_| ()).map_err(|e| e.to_string())
}

pub fn find_order(path: &str, id: i64) -> Result<Option<Order>, String> {
    let work = || {
        open(path)?
            .query_row("SELECT id, item, count, total, parcel, state, at FROM orders WHERE id = ?1", [id], |r| {
                Ok(Order { id: r.get(0)?, item: r.get(1)?, count: r.get(2)?, total: r.get(3)?, parcel: r.get(4)?, state: r.get(5)?, at: r.get(6)? })
            })
            .optional()
    };
    work().map_err(|e: rusqlite::Error| e.to_string())
}

// The order and the stock it leaves are kept together or not at all. An id of 0 is a new order.
pub fn save_order(path: &str, o: &Order, left: &Product) -> Result<i64, String> {
    let work = || -> rusqlite::Result<i64> {
        let mut db = open(path)?;
        let tx = db.transaction()?;
        let id = if o.id == 0 { None } else { Some(o.id) };
        tx.execute("INSERT OR REPLACE INTO orders VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)", params![id, o.item, o.count, o.total, o.parcel, o.state, o.at])?;
        let id = tx.last_insert_rowid();
        tx.execute("UPDATE product SET stock = ?2 WHERE name = ?1", params![left.name, left.stock])?;
        tx.commit()?;
        Ok(id)
    };
    work().map_err(|e| e.to_string())
}
