import http.client as h
import socket
import sys
import time

port=int(sys.argv[1])
def ask():
    t=time.time()
    try:
        c=h.HTTPConnection("127.0.0.1",port,timeout=3); c.request("GET","/products"); return f"{c.getresponse().status} in {round((time.time()-t)*1000)} ms"
    except OSError as e: return f"NO ANSWER in 3 s ({type(e).__name__})"
for size in (100,5000):
    ss=[]
    for _ in range(40):
        s=socket.create_connection(("127.0.0.1",port),2); s.sendall(b"POST /orders HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\n\r\n1"%size); ss.append(s)
    time.sleep(.3); print("  40 unfinished bodies of",size,":",ask()); [s.close() for s in ss]; time.sleep(.3)
c=h.HTTPConnection("127.0.0.1",port,timeout=5); t=time.time(); n=0
while time.time()-t<2: c.request("GET","/products"); c.getresponse().read(); n+=1
print("  one kept connection:",n//2,"req/s")
