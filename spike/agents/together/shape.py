"""Is the change nothing but refusals put in front of what stopped? Lines are compared without their indentation; the compiler has checked the rest."""
import difflib
import re

GUARD=re.compile(r'if (?P<c>.+) \{'); THROW=re.compile(r'throw ".*"|return Response\(4\d\d, toJson\(\w+\(".*"\)\)\)')
def shape(old,new):
    a,b=([l.strip() for l in t.rstrip().split('\n')] for t in (old,new))
    for op,i,j,k,m in difflib.SequenceMatcher(None,a,b,autojunk=False).get_opcodes():
        if op=='equal': continue
        got=[l for l in b[k:m] if l]
        if op=='insert':
            if got[0]=='}' and i<len(a) and a[i]=='}': got=got[1:]+['}']  # the same lines, told one lower
            g=GUARD.fullmatch(got[0]) if len(got)==3 else None
            if not(g and THROW.fullmatch(got[1]) and got[2]=='}'):  return f'line {k+1}: more than a refusal was put in: {got}'
            if re.search(r'\w+\(|(?<![=!<>])=(?!=)',re.sub(r'\.(size|isEmpty\(\)|trim\(\))','',g['c'])): return f'line {k+1}: the condition does something: {g["c"]}'
        elif op=='replace' and j-i==m-k:
            for x,y in zip(a[i:j],b[k:m]):
                sig=x.startswith('fn ') and y==re.sub(r' (\{|=)',r' throws \1',x,count=1)
                way=x.startswith('"') and y.startswith(x+' catch e -> Response(409, ')
                if not(sig or way): return f'line {k+1}: a line that was there is another one now: {y}'
        else: return f'line {i+1}: lines were taken out or written anew'
