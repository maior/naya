"""What was there: a server that keeps what an account sends in a day within the limit, with FastAPI.

    python before.py [ledger.jsonl [8080]]
"""
import json
import os
import sys
from threading import Lock

import uvicorn
from fastapi import FastAPI, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

LIMIT = 9_000_000  # what an account can send in a day


class Payment(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    id: str = Field(min_length=1)
    account: str = Field(min_length=1)
    amount: int = Field(ge=1, le=1_000_000_000_000)


class Book:
    def __init__(self, ledger):
        self.ledger, self.paid, self.sent = ledger, {}, {}
        self.lock = Lock()  # FastAPI answers several requests at once, each in a thread of its own
        if os.path.exists(ledger):
            with open(ledger, encoding="utf-8", newline="\n") as f:
                for line in f:
                    self.count(Payment.model_validate_json(line))

    def count(self, p):
        self.sent[p.account] = self.sent.get(p.account, 0) + p.amount
        self.paid[p.id] = p

    def write(self, p):
        with open(self.ledger, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(p.model_dump(), ensure_ascii=False, separators=(",", ":")) + "\n")

    def account(self, name):
        sent = self.sent.get(name, 0)
        return {"account": name, "sent": sent, "left": LIMIT - sent}


app = FastAPI()


def failed(status, why):
    return JSONResponse({"error": why}, status)


@app.exception_handler(RequestValidationError)
def unreadable(_, e):
    return failed(400, "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()))


@app.post("/payments", status_code=201)
def pay(p: Payment, response: Response):
    book = app.state.book
    with book.lock:
        before = book.paid.get(p.id)
        if before and before != p:
            return failed(409, "this id belongs to another payment")
        if before:
            response.status_code = 200
            return book.account(p.account)
        if p.amount > LIMIT - book.sent.get(p.account, 0):
            return failed(409, "over the limit of the day")
        try:
            book.write(p)
        except OSError as e:
            return failed(500, f"cannot write the ledger: {e.strerror}")
        book.count(p)
        return book.account(p.account)


@app.get("/accounts/{name}")
def account(name: str):
    with app.state.book.lock:
        return app.state.book.account(name)


if __name__ == "__main__":
    ledger, port = (sys.argv[1:] + ["ledger.jsonl", "8080"][len(sys.argv) - 1:])[:2]
    app.state.book = Book(ledger)
    uvicorn.run(app, port=int(port), log_level="warning")
