import http.client
import json
import os
import re
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

B=os.environ["B"]
def srv(kind,port,**env):
    p=subprocess.Popen([f"{B}/x34-{kind}/release/{kind}",str(port)],env={**os.environ,**env},stderr=subprocess.DEVNULL)
    for _ in range(200):
        try: socket.create_connection(("127.0.0.1",port),.2).close(); return p
        except OSError: time.sleep(.02)
    raise SystemExit("no server")
def ask(port,m,path,body=None,timeout=5):
    c=http.client.HTTPConnection("127.0.0.1",port,timeout=timeout); c.request(m,path,body); r=c.getresponse(); t=r.read().decode(); c.close(); return r.status,t
def model(log,stock):  # the second implementation, one request after another
    sold=0
    for line in log.splitlines():
        t,req,status,body=line.split("\t"); m,_,*n=req.split()
        if m=="GET": want=(200,f'{{"stock":{stock},"sold":{sold}}}')
        elif stock<int(n[0]): want=(409,f'{{"error":"only {stock} left"}}')
        else: stock-=int(n[0]); sold+=int(n[0]); want=(201,f'{{"left":{stock}}}')
        if want!=(int(status),body): return f"request {t} {req}: got {status} {body}, in order {want}"
    return None
port=int(sys.argv[2]); kind=sys.argv[1]; out={}
for mode in ("right","narrow"):
    caught=over=0; first=None
    for k in range(10):
        p=srv(kind,port,MODE=mode,KEEP="1",STOCK="50")
        try:
            with ThreadPoolExecutor(40) as ex: a=list(ex.map(lambda i: ask(port,"GET","/products") if i%4==3 else ask(port,"POST","/orders","1"),range(80)))
            ok=sum(s==201 for s,_ in a); over+=ok>50; d=model(ask(port,"GET","/log")[1],50); caught+=d is not None; first=first or d
        finally: p.kill(); p.wait()
    out[mode]={"oversold runs":over,"found by replay":caught,"of":10,"first":first}
p=srv(kind,port)
try:
    t=time.time()
    with ThreadPoolExecutor(20) as ex: list(ex.map(lambda i: ask(port,"GET","/slow"),range(20)))
    out["20 slow reads at once, ms"]=round((time.time()-t)*1000)
    for c in (8,64):
        r=subprocess.run(["ab","-q","-s","5",*(["-k"] if kind=="ax" else []),"-n","60000","-c",str(c),f"http://127.0.0.1:{port}/products"],capture_output=True,text=True).stdout
        m=re.search(r"Requests per second:\s+([\d.]+)",r); out[f"ab -c {c}"]=m[1] if m else "ab got no complete result"
    def still(name,first,n):
        ss=[]
        for _ in range(n):
            s=socket.create_connection(("127.0.0.1",port),2); s.sendall(first); ss.append(s)
        time.sleep(.3); t=time.time()
        try: out[name]=f"{ask(port,'GET','/products',timeout=3)[0]} in {round((time.time()-t)*1000)} ms"
        except OSError as e: out[name]=f"NO ANSWER ({type(e).__name__})"
        out[name]+=f", threads {len(subprocess.run(['ps','-M',str(p.pid)],capture_output=True,text=True).stdout.splitlines())-1}"
        for s in ss: s.close()
        time.sleep(.3)
    still("40 clients that never finish their body",b"POST /orders HTTP/1.1\r\nHost: x\r\nContent-Length: 100\r\n\r\n1",40)
    still("200 clients that say nothing",b"GET / HT",200)
finally: p.kill(); p.wait()
print(kind,json.dumps(out,indent=1))
