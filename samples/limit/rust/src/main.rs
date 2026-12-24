//! The same server in Rust written by hand, with axum. The requests share the book, so it is behind a lock.
use std::collections::HashMap;
use std::error::Error;
use std::fs::{self, OpenOptions};
use std::io::{ErrorKind, Write};
use std::sync::{Arc, Mutex, MutexGuard};

use axum::extract::{Path, State};
use axum::http::StatusCode;
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use serde::{Deserialize, Serialize};

const LIMIT: i64 = 9_000_000; // what an account can send in a day

#[derive(Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Payment {
    id: String,
    account: String,
    amount: i64,
}

impl Payment {
    fn read(body: &[u8]) -> Result<Self, String> {
        let p: Payment = serde_json::from_slice(body).map_err(|e| e.to_string())?;
        if p.id.is_empty() || p.account.is_empty() {
            return Err("id and account must not be empty".into());
        }
        if !(1..=1_000_000_000_000).contains(&p.amount) {
            return Err("the amount must be a whole number from 1 to 1000000000000".into());
        }
        Ok(p)
    }
}

#[derive(Serialize)]
struct Account {
    account: String,
    sent: i64,
    left: i64,
}

#[derive(Serialize)]
struct Problem {
    error: String,
}

enum Refusal {
    Unreadable(String),
    Refused(&'static str),
    Broken(std::io::Error),
}

impl IntoResponse for Refusal {
    fn into_response(self) -> Response {
        let (status, error) = match self {
            Refusal::Unreadable(why) => (StatusCode::BAD_REQUEST, why),
            Refusal::Refused(why) => (StatusCode::CONFLICT, why.to_string()),
            Refusal::Broken(e) => (
                StatusCode::INTERNAL_SERVER_ERROR,
                format!("cannot write the ledger: {e}"),
            ),
        };
        (status, Json(Problem { error })).into_response()
    }
}

struct Book {
    ledger: String,
    paid: HashMap<String, Payment>,
    sent: HashMap<String, i64>,
}

impl Book {
    fn open(ledger: String) -> Result<Self, Box<dyn Error>> {
        let text = match fs::read_to_string(&ledger) {
            Err(e) if e.kind() == ErrorKind::NotFound => String::new(),
            other => other?,
        };
        let mut book = Book {
            ledger,
            paid: HashMap::new(),
            sent: HashMap::new(),
        };
        for line in text.lines() {
            book.count(Payment::read(line.as_bytes())?);
        }
        Ok(book)
    }

    fn count(&mut self, p: Payment) {
        *self.sent.entry(p.account.clone()).or_default() += p.amount;
        self.paid.insert(p.id.clone(), p);
    }

    fn write(&self, p: &Payment) -> std::io::Result<()> {
        let line = serde_json::to_string(p)? + "\n";
        let mut file = OpenOptions::new()
            .append(true)
            .create(true)
            .open(&self.ledger)?;
        file.write_all(line.as_bytes())
    }

    fn account(&self, name: &str) -> Account {
        let sent = self.sent.get(name).copied().unwrap_or(0);
        Account {
            account: name.to_string(),
            sent,
            left: LIMIT - sent,
        }
    }

    fn pay(&mut self, p: Payment) -> Result<(StatusCode, Account), Refusal> {
        if let Some(before) = self.paid.get(&p.id) {
            if *before != p {
                return Err(Refusal::Refused("this id belongs to another payment"));
            }
            return Ok((StatusCode::OK, self.account(&p.account)));
        }
        if p.amount > self.account(&p.account).left {
            return Err(Refusal::Refused("over the limit of the day"));
        }
        self.write(&p).map_err(Refusal::Broken)?;
        let account = p.account.clone();
        self.count(p);
        Ok((StatusCode::CREATED, self.account(&account)))
    }
}

type Shared = Arc<Mutex<Book>>;

fn lock(book: &Shared) -> MutexGuard<'_, Book> {
    book.lock().expect("a request ended in the middle")
}

async fn pay(
    State(book): State<Shared>,
    body: axum::body::Bytes,
) -> Result<(StatusCode, Json<Account>), Refusal> {
    let p = Payment::read(&body).map_err(Refusal::Unreadable)?;
    // one guard for the check and the entry: with two, another request can come in between
    let (status, account) = lock(&book).pay(p)?;
    Ok((status, Json(account)))
}

async fn account(State(book): State<Shared>, Path(name): Path<String>) -> Json<Account> {
    Json(lock(&book).account(&name))
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn Error>> {
    let mut args = std::env::args().skip(1);
    let ledger = args.next().unwrap_or_else(|| "ledger.jsonl".into());
    let port: u16 = args.next().map_or(Ok(8080), |p| p.parse())?;
    let book: Shared = Arc::new(Mutex::new(Book::open(ledger)?));
    let app = Router::new()
        .route("/payments", post(pay))
        .route("/accounts/{name}", get(account))
        .with_state(book);
    let listener = tokio::net::TcpListener::bind(("127.0.0.1", port)).await?;
    axum::serve(listener, app).await?;
    Ok(())
}
