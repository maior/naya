"""The API of the site "예제로 배우는 Naya", on 127.0.0.1:9037.

    GET  /api/examples   every topic with its programs and what they print (examples.json, written by packaging/examples.py)
    GET  /api/documents  the development documents (documents.py); /api/documents/NAME one of them, /api/documents/NAME/page a drawn one
    POST /api/run        {"files": [{"name": "main.naya", "text": ".."}, ..]}: checks and runs a program; the first file is the program
"""
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import documents
import psutil
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

HERE = Path(__file__).resolve().parent
WORKER = HERE / "worker.py"
SECONDS = 8
MEMORY = 512 * 1024 * 1024
LONGEST_OUTPUT = 100_000
LARGEST_REQUEST = 1_000_000
AT_ONCE = threading.BoundedSemaphore(4)
NAME = re.compile(r"[A-Za-z_]\w*\.(naya|rs)|[A-Za-z_]\w*\.files(/[\w-][\w.-]*)+|[A-Za-z_]\w*\.web/[\w-][\w.-]*\.http", re.ASCII)


class File(BaseModel):
    name: str = Field(max_length=100)
    text: str = Field(max_length=65_536)

    @field_validator("name")
    @classmethod
    def stays_here(cls, name):
        if not NAME.fullmatch(name):
            raise ValueError("a file is named like util.naya, main.files/data.csv or main.web/1.http")
        return name


class Program(BaseModel):
    files: list[File] = Field(min_length=1, max_length=8)

    @field_validator("files")
    @classmethod
    def starts_with_a_program(cls, files):
        if not files[0].name.endswith(".naya") or len({f.name for f in files}) < len(files):
            raise ValueError("the first file is the program, and no two have one name")
        return files


app = FastAPI(title="예제로 배우는 Naya", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.include_router(documents.router)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def not_too_large(request: Request, go_on):
    size = request.headers.get("content-length", "0")
    if request.method == "POST" and ("content-length" not in request.headers or not size.isdigit() or int(size) > LARGEST_REQUEST):
        return JSONResponse({"detail": "프로그램이 너무 큽니다."}, 413)
    return await go_on(request)


@app.get("/api/examples")
def examples():
    return json.loads((HERE / "examples.json").read_text(encoding="utf-8"))


def watched(p, given):
    """The worker's output, or why it was stopped."""
    out = {}
    talk = threading.Thread(target=lambda: out.update(zip(("stdout", "stderr"), p.communicate(given))))
    talk.start()
    ends, why = time.monotonic() + SECONDS, None
    while talk.is_alive():
        talk.join(0.03)
        try:
            if psutil.Process(p.pid).memory_info().rss > MEMORY:
                why = "메모리를 너무 많이 써서 멈췄습니다."
        except psutil.Error:
            pass
        if why is None and time.monotonic() > ends:
            why = f"{SECONDS}초가 넘어 멈췄습니다. 끝나지 않는 반복이 있는지 보세요."
        if why and talk.is_alive():
            p.kill()
            talk.join()
            return None, why
    return out, None


@app.post("/api/run")
def run(program: Program):
    if not AT_ONCE.acquire(timeout=30):
        raise HTTPException(503, "지금 실행 중인 프로그램이 많습니다. 잠시 뒤에 다시 눌러 주세요.")
    try:
        p = subprocess.Popen([sys.executable, "-I", str(WORKER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out, why = watched(p, program.model_dump_json().encode())
    finally:
        AT_ONCE.release()
    if why:
        return {"kind": "stopped", "why": why, "output": "", "rust": ""}
    if p.returncode:
        print(out["stderr"].decode("utf-8", "replace"), file=sys.stderr)
        raise HTTPException(500, "Naya가 이 프로그램을 처리하지 못했습니다. 사이트를 띄운 터미널에 까닭이 적혀 있습니다.")
    return json.loads(out["stdout"])
