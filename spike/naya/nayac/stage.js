// A server that runs, as a picture: for the page beside the code (panel.html) and for that of the keeper (../../agents/live.html), which put it into
// themselves where they say so (live.page). What is shown comes from live.py (Sight). Picture(open): open(function) when somebody presses one.
const PICTURE={ko:{good:'답함',held:'거절',stop:'멈춤',more:n=>`그리지 않은 함수 ${n}개`,agent:'에이전트',s:n=>`${n}초`,for:n=>`${n}초째`,took:n=>`${n}초 만에 막음`,ago:n=>n<60||n%60?`${n}초 전`:`${n/60}분 전`,nowt:'지금',unit:n=>`점 하나에 ${n.toLocaleString()}건`,time:n=>`최근 ${n}초의 요청과 에이전트`,flow:'요청이 지나는 길',line:'이 함수의 코드로 가기',unknown:'까닭은 기록에 없음'},
en:{good:'answered',held:'refused',stop:'stopped',more:n=>n==1?'1 function is not drawn':`${n} functions are not drawn`,agent:'Agent',s:n=>`${n} s`,for:n=>`for ${n} s`,took:n=>`held after ${n} s`,ago:n=>n<60||n%60?`${n} s ago`:`${n/60} min ago`,nowt:'now',unit:n=>`a dot is ${n.toLocaleString()} requests`,time:n=>`Requests and the agent, last ${n} s`,flow:'The way of a request',line:'Go to the code of this function',unknown:'the record has no reason'}};
const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
const svg=(box,inner)=>{const d=el('div');d.innerHTML=`<svg viewBox="${box}" aria-hidden="true">${inner}</svg>`;return d.firstChild}; // only drawings of this file and names that went through safe()
const safe=s=>String(s).replace(/[&<>"']/g,c=>`&#${c.charCodeAt(0)};`);
function Picture(open){const $=i=>document.getElementById(i),calm=matchMedia('(prefers-reduced-motion:reduce)'),was={};
const part=(id,of,make)=>{const now=JSON.stringify(of);if(was[id]===now)return;was[id]=now;const f=document.activeElement?.dataset?.k;$(id).replaceChildren(...make());$(id).hidden=!$(id).childNodes.length;if(f)$(id).querySelector(`[data-k="${CSS.escape(f)}"]`)?.focus({preventScroll:true})}; // made anew only when it is another one
// ---- a server that runs: above, the way of a request and the function in trouble; below, the last seconds and the agent. Both are joined at the moment it happened
const ENDS=['good','held','stop'],RANK={bad:0,warn:1,held:2},INK={bad:'var(--bad)',held:'var(--ok)',warn:'var(--warn)'};let lines={},dots=[],last={},wide=0,O=null,W=null,picked=null,shown=[],L=null,clock=null,ray=false; // L: where the picture below has its place
const chosen=(o,all)=>all.find(a=>a.id===picked)||all.filter(a=>a.id||a.tone).sort((a,b)=>(RANK[a.tone]??3)-(RANK[b.tone]??3)||b.counts.reduce((x,y)=>x+y)-a.counts.reduce((x,y)=>x+y))[0];
const UNITS=[1,10,100,1e3,1e4,1e5].flatMap(n=>[n,2*n,5*n]);
const line=(d,c,w,more='')=>`<path d="${d}" fill="none" stroke="${c}" stroke-width="${w}" stroke-linejoin="round" ${more}/>`;
function stage(a,t){const root=$('stage'),w=root.clientWidth||$('flow').clientWidth,live=O.live,x=a.box,fns=a.boxes.length?a.boxes:[{fn:' ',name:a.name}],m=fns.length,need=Math.ceil(Math.max(...ENDS.map((k,i)=>long(`${t[k]} ${a.counts[i].toLocaleString()}`)))+24),flat=(w-need)/m>=124,hi=x?Math.max(fns.findIndex(b=>b.fn===x.fn),a.boxes.length?-1:0):-1,
    kind=x&&(x.tone=='bad'?'stop':x.tone=='held'?'held':a.outs.some(o=>o.fn===x.fn&&o.kind=='held')?'held':''),rest=live?'':'stroke-dasharray="4 5"',ink=x&&INK[x.tone],back=[],front=[];lines={};root.className=flat?'':'slim';root.replaceChildren();
  const s=svg(`0 0 ${w} 1`,'');s.id='lines';s.removeAttribute('viewBox');root.append(s);
  const put=(e,l,top,ww,h)=>{e.style.cssText=`left:${l}px;top:${top}px;width:${ww}px;${h?`height:${h}px`:''}`;root.append(e);return e};
  const node=(b,i,l,top,ww,h)=>{const e=el(b.fn==' '?'div':'button',`node ${i===hi?x.tone:live?hi>=0&&i>hi&&x.tone!='warn'?'dim':'':'off'}`);e.append(el('span','',b.name));if(b.fn!=' '){e.dataset.fn=b.fn;e.dataset.k='fn '+b.fn;e.title=`${b.name}\n${t.line}`;e.onclick=()=>open(b)}put(e,l,top,ww,h)};
  const end=(k,n,l,top,ww,hot)=>{const e=el('div','end '+(hot?x.tone:live&&(n||k=='good')&&!(hi>=0&&x.tone=='bad'&&k!='stop')?'':'off'),t[k]);e.dataset.end=k;if(O.trace.length)e.append(el('b','',n.toLocaleString()));put(e,l,top,ww,flat?28:26)};
  const way=(key,d,hot)=>{const g=`data-w="${safe(key)}" ${rest}`;hot?front.push(line(d,ink,3.2,g)):back.push(line(d,'var(--line)',2.2,g))};
  const box=(l,top,ww)=>{const b=a.boxes.find(b=>b.fn===x.fn),e=el(b?'button':'div',x.tone);e.id='box';if(b){e.dataset.k='box';e.title=t.line;e.onclick=()=>open(x.line?{...b,file:x.file,line:x.line}:b)}e.append(el('b','',x.title));if(x.why)e.append(el('span','',x.why));e.append(el(x.why?'span':'p',x.why?'':'mute',x.note));put(e,l,top,ww);return e.offsetHeight};
  let H,from=null;
  if(flat){const ew=Math.max(need,Math.min(150,w/(m+1)-20)),nw=Math.min(150,(w-ew)/m-20),nh=42,y=72,right=w-ew-1,at=i=>nw/2+1+i*(right-1)/m,up=y-52,low=y+52;H=low+16;
    const rail={held:i=>`M${at(i)} ${y-nh/2}V${up+8}q0 -8 8 -8H${right}`,stop:i=>`M${at(i)+nw/4} ${y+nh/2}V${low-8}q0 8 8 8H${right}`};
    fns.forEach((b,i)=>way(b.fn+(fns[i+1]?.fn??'.good'),`M${at(i)+nw/2} ${y}H${i<m-1?at(i+1)-nw/2:right}`,i<hi));
    const seen=new Set(kind&&hi>=0?[fns[hi].fn+'.'+kind]:[]);for(const o of a.outs){const i=fns.findIndex(b=>b.fn===o.fn);if(i>=0&&!seen.has(o.fn+'.'+o.kind)){seen.add(o.fn+'.'+o.kind);way(o.fn+'.'+o.kind,rail[o.kind](i))}}
    if(kind&&hi>=0)way(fns[hi].fn+'.'+kind,rail[kind](hi),true);
    fns.forEach((b,i)=>node(b,i,at(i)-nw/2,y-nh/2,nw,nh));ENDS.forEach((k,i)=>end(k,a.counts[i],right,[y,up,low][i]-14,ew,k===kind&&hi>=0));
    if(x){const cw=Math.min(310,w),cx=hi<0?w/2:at(hi),room=cx+nw/4-14-cw,beside=hi>=0&&room>=0,l=beside?room:Math.max(0,Math.min(cx-cw/2,w-cw)),top=beside?y+nh/2+20:low+28,h=box(l,top,cw);if(hi>=0)front.push(line(`M${Math.min(cx,l+cw-20)} ${y+nh/2}V${top}`,ink,2));H=Math.max(H,top+h);from=[Math.max(l+20,Math.min(cx,l+cw-20)),top+h,l,cw]}}
  else{const bw=Math.min(230,w*.55),nh=26,pl=bw+22,pw=Math.min(Math.max(need,120),w-pl-(x?14:0));let y=1;const mine=(i,k)=>a.outs.filter(o=>o.kind===k&&(o.fn===fns[i].fn)).reduce((n,o)=>n+o.count,0);
    fns.forEach((b,i)=>{const ends=[];if(i==m-1){ends.push(['good',a.counts[0],true])}
      for(const k of['held','stop']){let n=mine(i,k),known=n>0||i===hi&&k===kind;if(i==m-1){const left=a.counts[ENDS.indexOf(k)]-fns.reduce((p,_,j)=>p+mine(j,k),0);if(left>0)n+=left}if(known||n)ends.push([k,n,known])}
      const mid=y+nh/2,h=Math.max(nh,ends.length*30-4);if(i<m-1)way(b.fn+fns[i+1].fn,`M${bw/2} ${y+nh}V${y+h+9}`,i<hi);
      ends.forEach(([k,n,known],j)=>{const yy=mid+j*30,hot=i===hi&&k===kind;if(known)way(b.fn+'.'+k,j?`M${bw} ${mid}H${bw+4}q7 0 7 7V${yy-7}q0 7 7 7H${pl}`:`M${bw} ${mid}H${pl}`,hot);end(k,n,pl,yy-13,pw,hot)});node(b,i,1,y,bw,nh);y+=h+9;
      if(i===hi){const h2=box(1,y-1,w-2);front.push(line(`M${bw/2} ${mid+nh/2}V${y-1}`,ink,2));from=[w-6,y-1+h2,1,w-2];y+=h2+8}});
    if(x&&hi<0){const h2=box(1,y,w-2);from=[w-6,y+h2,1,w-2];y+=h2+10}H=y-9;}
  const g=(id,h)=>`<g id="${id}">${h}</g>`;L={w,flat,top:H+(flat?16:12),tall:flat?186:136,from,box:x};root.style.height=(O.trace.length?L.top+L.tall:H+2)+'px';
  s.innerHTML=g('back',back.join('')+front.join(''))+g('join','')+g('dots','')+g('time','');s.querySelectorAll('[data-w]').forEach(e=>lines[e.dataset.w]=e);
  if(O.trace.length){const e=el('div');e.id='now';root.append(e)}time();
  root.setAttribute('role','group');root.setAttribute('aria-label',`${t.flow}: ${[a.name,...a.boxes.map(b=>b.name)].join(' → ')}${x?`. ${x.title}. ${x.why}`:''}`)}
const pen=document.createElement('canvas').getContext('2d'),long=x=>{pen.font='13px system-ui';return pen.measureText(x).width+6};
// the clock: that of this computer, or, when the server runs on another one, what has passed since its last word
const tell=o=>{const d=Date.now()-o.at;return O.live?d>-1500&&d<8000?Date.now():o.at+Math.min(5000,performance.now()-clock.seen):o.at+5000};
function time(){const o=O,t=W;if(!L||!o||!o.trace.length||!$('time'))return;const a=chosen(o,o.addresses),{w,flat,top,tall,from,box}=L,now=tell(o),nx=Math.round(w*(flat?.76:.62)),old=box?(now-box.at)/1000+8:0,win=[90,180,300].find(n=>old<n)||90,sc=nx/win/1000,X=q=>nx-(now-q)*sc,half=flat?34:26,mid=top+half+4,edge=mid+half+7,base=top+tall-32,work=Math.min(base-(flat?20:16),edge+(flat?24:14)),r=flat?2.9:2.3,gap=r*2+1.7,span=5000,cw=span*sc;let h='',join='';
  // requests: those of five seconds stand together, for nobody knows more of when they came
  const cols=a.bars.map((b,k)=>[o.at-(a.bars.length-1-k)*span,b]).filter(([q])=>X(q+span)>0),per=q=>Math.max(1,Math.floor((Math.min(cw,nx-X(q))-1)/gap)),rows=Math.floor(half*2/gap),fits=n=>cols.every(([,b])=>Math.ceil((Math.ceil(b[0]/n)+Math.ceil(b[1]/n))/Math.max(1,Math.floor((cw-1)/gap)))<=rows);
  const unit=UNITS.find(fits)||UNITS.at(-1);
  for(const[q,b]of cols){const g=Math.ceil(b[0]/unit),n=g+Math.ceil(b[1]/unit),p=Math.max(per(q),Math.ceil(n/rows)),k=Math.ceil(n/p),x0=X(q),wide=Math.max(gap,Math.min(cw,nx-x0));
    for(let i=0;i<n;i++){const x=x0+(Math.floor(i/k)+.5)*wide/Math.min(p,Math.ceil(n/k)),y=mid+(i%k-(k-1)/2)*gap;if(x>0)h+=`<circle class="${i<g?'g':'h'}" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r}"/>`}
    if(b[2]){const x=Math.max(9,x0+wide/2);h+=`<circle cx="${x}" cy="${mid}" r="10" fill="var(--bg)" stroke="var(--ok)" stroke-width="2.4"/><circle class="s" data-stop="${b[2]}" cx="${x}" cy="${mid}" r="5.5"/>`}}
  // the agent: one line that goes to the trouble, works on it, and stays there or goes back
  const Y={watch:base,work,hold:edge,wait:edge,end:base},T=o.trace,end=T.at(-1);let x=Math.max(0,X(T[0].at)),y=base,d=`M${x} ${y}`;
  if(x>4)h+=line(`M0 ${base}H${x}`,'var(--line)',2,'stroke-dasharray="2 6"');
  const goes=T.filter((e,i)=>!i||Y[e.is]!==Y[T[i-1].is]||e.is=='end'),bend=flat?22:14; // where its line turns
  goes.forEach((e,i)=>{const x1=X(e.at),x2=i<goes.length-1?X(goes[i+1].at):nx,to=Y[e.is];if(x2<0){y=to;d=`M0 ${y}`;x=0;return}const a0=Math.max(0,Math.min(nx,x1)),room=Math.max(0,Math.min(x2,nx)-a0),turn=Math.min(bend,room);d=`M${a0} ${y}`;
    if(x1>=0&&y!==to){if(e.is=='work'&&y===base)d+=`L${a0+turn*.45} ${mid+13}L${a0+turn} ${to}`;else d+=`C${a0+turn/2} ${y} ${a0+turn/2} ${to} ${a0+turn} ${to}`}else d=`M${a0} ${to}`;d+=`H${Math.max(a0+turn,Math.min(x2,nx))}`;
    h+=line(d,e.is=='end'?'var(--held)':'var(--ok)',e.is=='watch'||e.is=='end'?2.6:4,`stroke-linecap="round" data-is="${e.is}"${e.is=='end'?' stroke-dasharray="2 7"':''}`);y=to});
  T.forEach((e,i)=>{const x1=X(e.at),x2=i<T.length-1?X(T[i+1].at):nx,back=i&&T[i-1].is=='work';if(x1<0||e.is!='work'&&!(e.is=='hold'))return;const first=T.findIndex(q=>q.is=='work'),at=e.is=='hold'?x1:Math.max(x1,Math.min(X(T[first].at)+bend,nx)),lv=e.is=='hold'&&back?Y.work:Y[e.is];
    if(x2-x1>9||e.is=='hold')h+=`<circle cx="${at}" cy="${lv}" r="4.4" fill="var(--bg)" stroke="var(--ok)" stroke-width="2.2"/>`;
    const sec=Math.round((T[i+1]?.at-e.at)/1000);let text=e.is=='hold'?t.took(Math.max(1,Math.round((e.at-(T[first]?.at??e.at))/1000))):e.step?`${e.step}${i<T.length-1&&sec?` ${t.s(sec)}`:''}`:'';if(text&&e.is=='hold'&&first<0)text='';if(text&&x2-at>long(text)&&(e.is=='hold'||i<T.length-1))h+=`<text class="b" x="${at+(e.is=='hold'?14:0)}" y="${lv+20}">${safe(text)}</text>`});
  const hot=end.is=='work'||end.is=='wait',hc=end.is=='end'?'var(--held)':hot?'var(--bad)':'var(--ok)',hy=Y[end.is];if(ray&&!calm.matches)h+=line(`M${nx-3} ${mid-8}L${nx} ${hy}M${nx-6} ${mid+8}L${nx} ${hy}`,'var(--ok)',1.4,'class="ray"');ray=false;
  h+=(o.live&&end.is!='end'&&!calm.matches?`<circle id="pulse" cx="${nx}" cy="${hy}" r="13" fill="${hc}"/>`:'')+`<circle cx="${nx}" cy="${hy}" r="${end.is=='end'?6:7.5}" fill="${end.is=='end'?'var(--bg)':hc}" stroke="${hc}" stroke-width="2"/>`;
  for(let q=0,n=win>90?60:30;q<win;q+=n){const x=nx-q*1000*sc;if(x>(q?30:0))h+=`<path d="M${x} ${top+tall-20}v5" stroke="var(--held)"/><text x="${x}" y="${top+tall-2}" text-anchor="middle">${q?t.ago(q):t.nowt}</text>`}
  if(box&&from){const near=cols.filter(([q,b])=>b[2]&&Math.abs(q+span/2-box.at)<span*1.5).sort((p,q)=>Math.abs(p[0]+span/2-box.at)-Math.abs(q[0]+span/2-box.at))[0],k=box.tone=='bad'&&near||cols.find(([q])=>box.at>=q&&box.at<q+span),dx=box.tone=='held'?X(box.at):k?Math.max(9,X(k[0])+Math.max(gap,Math.min(cw,nx-X(k[0])))/2):-1,dy=box.tone=='held'?edge:mid-(box.tone=='bad'?11:half);if(dx>0){const c=INK[box.tone],[fx,fy]=from,x0=flat?Math.max(from[2]+20,Math.min(from[2]+from[3]-20,dx)):fx;join=line(`M${x0} ${fy}V${top-8}H${dx}V${dy}`,c,2,'data-join="1"')}}
  const g=$('time');g.innerHTML=h;$('join').innerHTML=join;g.setAttribute('role','img');g.setAttribute('aria-label',`${t.time(win)}. ${ENDS.map((k,i)=>`${t[k]} ${cols.reduce((n,[,b])=>n+b[i],0)}`).join(', ')}. ${t.agent}: ${o.now.title}`);
  const e=$('now'),b=el('b','',o.now.title);e.replaceChildren(b,o.now.since?t.for(Math.max(0,Math.round((now-o.now.since)/1000))):o.now.say);e.style.cssText=`left:${nx+(flat?18:15)}px;width:${w-nx-(flat?18:15)}px`;e.style.top=Math.min(hy-10,top+tall-2-e.offsetHeight)+'px';
  part('key',[unit,o.live,t.good],()=>[...ENDS.map((k,i)=>{const e=el('span');e.append(el('i','ghs'[i]),t[k]);return e}),...(unit>1?[el('span','',t.unit(unit))]:[])])}
setInterval(()=>{if(O?.live&&!document.hidden)time()},1000);
// what came since the last look, as dots; when it is much, only some of them
function came(a){const l=last[a.id],outs=Object.fromEntries(a.outs.map(o=>[`${o.fn} ${o.kind}`,o.count]));last[a.id]={c:a.counts,outs};if(!l||calm.matches||document.hidden)return;
  ray=l.c.some((n,i)=>a.counts[i]>n);const chain=a.boxes.length?a.boxes.map(b=>b.fn):[' '],tail=chain.at(-1),add=(n,kind,fn)=>{const p=chain.includes(fn)?fn:tail,way=chain.slice(0,chain.indexOf(p)+1).map((k,i,all)=>i<all.length-1?k+all[i+1]:k+'.'+kind);for(let i=0;i<Math.min(n,12);i++)dots.push({way,kind,i:0,d:-(i+Math.random())/Math.min(n,12)*220})};
  add(a.counts[0]-l.c[0],'good',tail);for(const o of a.outs)add(o.count-(l.outs[`${o.fn} ${o.kind}`]||0),o.kind,o.fn)}
// how each repair, or each try, goes through its gates (live.judged, made.judged): a row for each, a column for each gate, a dot for everything that was tried there
let stood={};const SIGN={ok:'M5 9.3l2.8 2.8L13 6.2',no:'M6 6l6 6M12 6l-6 6',ask:'M9 4.4a1.9 1.9 0 1 1-.01 0M4.8 13.1a4.3 3.3 0 0 1 8.4 0'};
const sign=is=>svg('0 0 18 18',`<circle cx="9" cy="9" r="8"/>${SIGN[is]?`<path d="${SIGN[is]}"/>`:''}`);
function tried(x){const n=Math.max(x.of,x.dots.length),per=n>150?Math.min(48,Math.ceil(n/12)):n>40?24:Math.min(n,12),g=n>150?6:n>40?9:12;let h='';
  for(let i=0;i<n;i++)h+=`<circle class="${x.dots[i]||'left'}" cx="${i%per*g+g/2}" cy="${Math.floor(i/per)*g+g/2}" r="${g*.36}"/>`;const e=svg(`0 0 ${per*g} ${Math.ceil(n/per)*g}`,h);e.classList.add('j-tried');e.style.maxWidth=per*g+'px';return e}
function judge(v){if(!v)stood={};part('judge',v,()=>{if(!v)return[];const top=el('div','j-top'),grid=el('div'),key=el('div','key'),new_={};top.append(el('h2','',v.title));if(v.say)top.append(el('p','mute',v.say));grid.style.setProperty('--cols',`minmax(0,${v.rows.some(r=>r.say)?1.1:.45}fr) ${v.gates.map((_,i)=>`minmax(0,${v.rows.some(r=>r.at[i].of>40)?1.75:1}fr)`).join(' ')} minmax(96px,.75fr)`);
  const head=el('div','j-gates');head.setAttribute('aria-hidden','true');head.append(el('span'),...v.gates.map(g=>el('b','',g)),el('span'));grid.append(head);
  v.rows.forEach((r,n)=>{const way=el('div','j-way'),name=el('div','j-who');name.append(el('h3','',r.name));if(r.say)name.append(el('p','mute',r.say));way.append(name);
    r.at.forEach((x,i)=>{const d=el('div','j-at'),say=el('span','',x.say),k=`${n} ${i}`;new_[k]=x.is;d.dataset.is=x.is;if(stood[k]!=null&&stood[k]!==x.is)d.classList.add('new');const g=el('b','',v.gates[i]);d.append(sign(x.is),g,say);if(x.of)d.append(tried(x));way.append(d)});
    const e=el('div','j-became',r.end?.say||'');e.dataset.is=r.end?.is||'';new_[n]=e.dataset.is;if(stood[n]!=null&&stood[n]!==e.dataset.is)e.classList.add('new');way.append(e);grid.append(way)});stood=new_;
  key.append(...v.keys.map(([m,w])=>{const e=el('span');e.append(el('i','m'+m),w);return e}));return[top,grid,...(v.keys.length>1?[key]:[])]})}
let then=0;function frame(t){const dt=Math.min((t-then)/1000,.05);then=t;const g=$('dots');if(g&&dots.length){const v=Math.max(240,wide/2.6);let h='';dots=dots.filter(d=>{d.d+=v*dt;for(let e=lines[d.way[d.i]];e;){const n=e.getTotalLength();if(d.d<n){if(d.d>0){const p=e.getPointAtLength(d.d);h+=`<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${d.kind=='stop'?4.4:3.4}" fill="var(--${d.kind=='stop'?'bad':d.kind=='held'?'held':'go'})"/>`}return true}d.d-=n;e=lines[d.way[++d.i]]}return false});g.innerHTML=h}requestAnimationFrame(frame)}
requestAnimationFrame(frame);
// ---- all of it: head {tone,title,say}, and o, the "ops" of live.py; none when nothing runs
function head(v,go,note){part('head',[v.tone,v.title,v.say,!!go],()=>{const h=$('head');h.className=v.tone+(go?' go':'');h.title=go?note:'';h.onclick=go||null;return[el('i'),el('h1','',v.title),el('p','',v.say)]})}
function show(o,ko,more=[]){O=o;W=PICTURE[ko?'ko':'en'];shown=[o,ko,more];if(!o)picked=null;const t=W;
  part('numbers',o?.numbers,()=>(o?.numbers||[]).map(n=>{const d=el('div',n.hot?'hot':''),b=el('b','',n.value.toLocaleString());if(n.unit)b.append(el('small','',' '+n.unit));d.append(el('span','',n.label),b);return d}));
  const all=o?[...o.addresses,...more]:[],a=o&&all.length?chosen(o,all):null,on=a&&o.addresses.includes(a);
  part('tabs',all.length>1?[all.map(x=>[x.id,x.name,x.tone,x.counts]),a.id,t.good]:null,()=>all.length>1?all.map(x=>{const b=el('button');b.dataset.k='at '+x.id;b.title=x.address;b.setAttribute('aria-pressed',x.id===a.id);b.append(el('i',x.tone),el('span','',x.name),el('u','mute',o.trace.length?x.counts.reduce((p,q)=>p+q).toLocaleString():''));b.onclick=()=>{picked=x.id;api.changed()};return b}):[]);
  const tab=$('tabs').querySelector('[aria-pressed=true]');if(tab&&was.tab!==a.id+$('tabs').clientWidth){was.tab=a.id+$('tabs').clientWidth;$('tabs').scrollLeft=tab.offsetLeft-$('tabs').offsetLeft-24}
  $('flow').hidden=!on;if(on){wide=$('flow').clientWidth;if(clock?.at!==o.at)clock={at:o.at,seen:performance.now()};const key=JSON.stringify([{...a,bars:0},wide,o.live,t.good]);if(was.stage!==key){was.stage=key;const f=document.activeElement?.dataset?.k;stage(a,t);if(f?.startsWith('fn '))$('stage').querySelector(`[data-k="${CSS.escape(f)}"]`)?.focus({preventScroll:true})}
    o.addresses.forEach(x=>x.id===a.id?(came(x),time()):(last[x.id]={c:x.counts,outs:Object.fromEntries(x.outs.map(q=>[`${q.fn} ${q.kind}`,q.count]))}))}else L=null;
  return a}
new ResizeObserver(()=>{if(O&&$('flow').clientWidth!==wide)api.changed()}).observe(document.body);
const api={head,show,judge,changed:()=>show(...shown)};return api}
