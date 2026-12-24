"""A stop is put right while the server runs. The front holds the port and remembers, in memory only, what was asked and answered.
Run it in an empty folder: python3 .../heal.py 2 (each server twice; with "wrong" instead of a number: the four wrong repairs)."""
import http.client
import json
import os
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from shape import shape

ROOT=os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))); NAYA=[sys.executable,ROOT+'/spike/naya/naya.py']; GUIDE=Path(ROOT,'spike/agent/guide.md').read_text(encoding='utf-8')
HERE=Path(ROOT,'spike/agents/together'); CASES=['divide','average','index','overflow']; REQ=json.loads((HERE/'results-2026-12-24.json').read_text(encoding='utf-8'))['requests: usual, one that stops, one that is answered']
class Worker:
    def __init__(s,exe):
        s.p=subprocess.Popen([os.path.abspath(exe)],stderr=subprocess.PIPE,text=True); s.port=int(re.search(r':(\d+) ',s.p.stderr.readline())[1]); s.why=''
        threading.Thread(target=s.read,daemon=True).start()
    def read(s):
        for l in s.p.stderr: s.why+=l
    def ask(s,q):
        m,p=q.split(' ',1); c=http.client.HTTPConnection('127.0.0.1',s.port,timeout=5); c.request(m,p); r=c.getresponse(); return r.status,r.read().decode()
    def end(s): s.p.kill(); s.p.wait()
class Front:
    def __init__(s,exe): s.w=Worker(exe); s.log=[]; s.lock=threading.Lock()
    def ask(s,q):
        with s.lock: a=s.w.ask(q); s.log.append((q,a)); return a
def gate(src,new,front,d):
    """None and the ready server when the change does nothing but turn stops into refusals with a reason; or why not."""
    keep=[l.strip() for l in src.split('\n') if re.match(r'\s*// (req|test|call)',l)]; have=[l.strip() for l in new.split('\n')]
    if not all(l in have for l in keep): return 'a requirement or a test was changed',None
    os.makedirs(d,exist_ok=True); Path(d,'s.naya').write_text(new,encoding='utf-8')
    env={**os.environ,'CARGO_TARGET_DIR':os.path.abspath(d.split('/')[0]+'/target')}
    ps=[subprocess.Popen([*NAYA,*a],cwd=d,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True) for a in (['verify','s.naya','--out','o1'],['exe','s.naya','--out','o2','-o','v2'])]
    said=[p.communicate(timeout=100)[0] for p in ps]
    if ps[0].returncode or ps[1].returncode: return 'its tests do not pass: '+said[0][-300:],None
    w=Worker(d+'/v2'); done=0
    def follow():
        nonlocal done
        while done<len(front.log):
            q,a=front.log[done]; b=w.ask(q); done+=1
            if a[0]!=500 and a!=b: return f'{q}: was {a}, now {b}'
            if a[0]==500 and not (400<=b[0]<500 and len(b[1])>12): return f'{q}: stopped before, now {b}, which no requirement says'
    why=follow()
    if not why:
        with front.lock:  # the last few, while nobody is served
            t=time.time(); why=follow()
            if not why: old,front.w=front.w,w; old.end(); front.held=time.time()-t; return None,w
    w.end(); return why,None
def ask(src,line,why):
    text=f'''This server is running, and a request to {line} stopped: {why}
Put it right with the smallest change. A request that stopped must from now on be refused with status 409 and the reason, in the way this program refuses other things. Invent no value: what the right answer would be is for a person to decide. Every request that was answered so far must get the same answer as before. Leave every "// req", "// test" and "// call" line as it is. Answer with the whole file in one code block and nothing else.

{src}'''
    p=subprocess.run(['claude','-p','--model','claude-sonnet-5-6','--tools','','--strict-mcp-config','--setting-sources','','--system-prompt','You repair programs in Naya, a small language described here.\n\n'+GUIDE,'--output-format','json','--no-session-persistence'],input=text,cwd='empty',capture_output=True,text=True,timeout=150)
    g=json.loads(p.stdout); r=next(x for x in (g if isinstance(g,list) else [g]) if x['type']=='result'); m=re.search(r'```\w*\n(.*?)```',r['result'],re.DOTALL); return (m[1] if m else r['result']),r['total_cost_usd']
def one(case,k,patch=None):
    src=Path(case,'s.naya').read_text(encoding='utf-8'); usual,bad,good=REQ[case]; f=Front(case+'/v1'); on=True; got=[]
    for i in range(12): f.ask(usual[i%4])
    def traffic():
        i=0
        while on: got.append(f.ask(usual[i%4])[0]); i+=1; time.sleep(.05)
    th=threading.Thread(target=traffic); th.start(); first=f.ask(bad); t0=time.time(); time.sleep(.1)
    out={'case':case,'k':k,'first':first[0],'tries':[]}; usd=0; why=re.findall(r'panicked at .*\n(.*)',f.w.why); why=why[-1] if why else ''
    note=''
    for n in range(1 if patch else 2):
        new,c=(patch(src),0) if patch else ask(src,re.sub(r'/\d+$|/pear$|/elm$','/..',bad),why+note); usd+=c; a=time.time()-t0
        no,_=gate(src,new,f,f'{case}/{k}-{n}'); out['tries'].append({'ai_s':round(a,1),'no':no,'shape':shape(src,new),'done_s':round(time.time()-t0,1)})
        if not no: break
        note=f'\nAn earlier try was thrown away: {no}'
    out|={'healed':not no,'usd':round(usd,4),'then':f.ask(bad),'held_ms':round(getattr(f,'held',0)*1000),'good':f.ask(good)}; on=False; th.join(); out|={'served_meanwhile':len(got),'not_served':sum(x>=500 for x in got)}; f.w.end(); return out
def prepare(case):
    Path(case).mkdir(exist_ok=True); Path(case,'s.naya').write_text((HERE/f'{case}.naya').read_text(encoding='utf-8'),encoding='utf-8')
    subprocess.run([*NAYA,'exe','s.naya','-o','v1'],cwd=case,env={**os.environ,'CARGO_TARGET_DIR':os.path.abspath(case+'/target')},check=True,capture_output=True)
def put(a,b): return lambda s:s.replace(a,b,1) if a in s else sys.exit('nothing to change: '+a)
BOX='            return Response(200, toJson(f.left / f.perBox))'; NO='            if f.perBox == 0 {\n                %s\n            }\n'+BOX
WRONG=[('divide','answers 0 boxes instead of refusing',put(BOX,NO%'return Response(200, toJson(0))')),
('divide','also lets more be sold than is left',lambda s:put('count < 1 || f.left < count','f.left < count')(put(BOX,NO%'throw "${name} has no boxes"')(s))),
('average','also takes the average with other numbers',put('            var sum = 0','            if s.stars.size == 0 {\n                throw "no stars yet"\n            }\n            var sum = 1')),
('index','drops the test that is in the way',put('// test T2 R1: 200 "ben"\n',''))]
if __name__=='__main__':
    Path('empty').mkdir(exist_ok=True); how=sys.argv[1]
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(prepare,CASES))
        if how=='wrong':
            for k,(c,what,p) in enumerate(WRONG): r=one(c,f'w{k}',p)['tries'][0]; print(f"{what}\n  tests and past requests: {r['no'] or 'LET THROUGH'}\n  shape: {r['shape'] or 'LET THROUGH'}")
        else:
            for rs in ex.map(lambda c:[one(c,k) for k in range(int(how))],CASES):
                for r in rs: print(json.dumps(r,ensure_ascii=False))
