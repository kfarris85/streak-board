"""Self-tuning for the Streak Board's test projection (workflow "Tune projection", Monday mornings).

    python3 scripts/tune.py <repo_root> [league ...]

Walks each league's box scores day by day (a game only ever sees earlier games), re-fits every market's settings on the
older ~72% of dates and scores them on the newest ~28%, which the fit never saw. In data/tp.json:
  - new settings replace the current ones only if they beat them on those newest games, with the 95% range (resampling whole days) above zero
  - a market with no test projection gets one only if it beats the board's old projection the same way
  - a market whose current settings are now clearly worse than the old projection is dropped
Anything unclear stays as it is. Leagues with no new games since the last tune (off-season) are skipped.
The page (tpMu / tpOver in index.html) uses the same math. Settings: [usage half-life in games (0 = whole season), rate half-life,
pull to position average, defense shrink, defense strength, teammate-out bump, spread, calibration a, b].
"""
import json,sys,os,math,collections,datetime as dt,urllib.request
import numpy as np
from scipy.special import betainc,ndtr
DATA=os.environ.get("TRACK_DATA","https://kfarris85.github.io/dashboard/data/")
def get(u):
    if not u.startswith("http"): return json.load(open(u))
    return json.loads(urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"kfarris85-streak-board"}),timeout=90).read())
HL_U=[2,4,8,1e6]; HL_R=[5,12,30,1e6]
P=lambda *ix:(lambda r:sum(r[i] for i in ix))
one=lambda r:1.
def bb(lg):
    m={'pts':(3,),'reb':(4,),'ast':(5,),'tpm':(6,),'pra':(3,4,5),'pr':(3,4),'pa':(3,5)}
    if lg=='nba': m['ra']=(4,5)
    return {k:dict(f=P(*v),u=P(2),pos=None) for k,v in m.items()}
def fb():
    return {'pass_yds':dict(f=P(3),u=one,pos=['QB']),'cmp':dict(f=P(2),u=one,pos=['QB']),'pass_td':dict(f=P(4),u=one,pos=['QB']),
     'rush_yds':dict(f=P(6),u=P(5),pos=['QB','RB']),'rec':dict(f=P(8),u=P(11),pos=['RB','WR','TE']),'rec_yds':dict(f=P(9),u=P(11),pos=['RB','WR','TE']),
     'rr_yds':dict(f=P(6,9),u=P(5,11),pos=['RB']),'atd':dict(f=P(7,10),u=P(5,11),pos=['RB','WR','TE'],line=.5)}
MK={'nba':bb('nba'),'cbb':bb('cbb'),'nfl':fb(),'cfb':fb(),
 'nhl':{'sog':dict(f=P(5),u=P(2),pos=['F','D']),'pts':dict(f=P(3,4),u=P(2),pos=['F','D'],line=.5),'ast':dict(f=P(4),u=P(2),pos=['F','D'],line=.5),'saves':dict(f=P(6),u=one,pos=['G'])},
 'mlb':{**{k:dict(f=P(*v),u=P(2),pos=['B'],line=l) for k,v,l in [('hits',(3,),.5),('hrr',(3,4,5),1.5),('rbi',(5,),.5),('runs',(4,),.5),('hr',(6,),.5)]},
  **{k:dict(f=P(i),u=u,pos=['SP']) for k,i,u in [('ks',10,P(9)),('outs',9,one),('er',11,P(9)),('ha',12,P(9))]}}}
NBK={'nba':dict(pts=20,reb=20,ast=40,tpm=8,pra=40,pr=20,pa=20,ra=20),'cbb':dict(pts=5,reb=2,ast=2,tpm=1,pra=5,pr=3,pa=5),
 'nhl':dict(sog=2,pts=3,ast=1),'nfl':dict(rush_yds=3,rec=8,rec_yds=2,rr_yds=8,atd=1,cmp=1000)}
def bucket(lg,p):
    p=(p or '').upper()
    if lg=='mlb': return 'SP' if p=='SP' else 'RP' if p=='RP' else 'B'
    if lg=='nhl': return p if p in('G','D') else 'F'
    if lg in('nba','cbb'): return p[0] if p and p[0] in 'GFC' else 'F'
    return 'RB' if p=='FB' else p
def elig(lg,b,H):
    n=len(H);m=lambda k,i:np.mean([r[i] for r in H[-k:]])
    if lg=='nba': return n>=8 and m(5,2)>=20
    if lg=='cbb': return n>=5 and m(5,2)>=20
    if lg=='nhl': return n>=8 and m(5,2)>=(40 if b=='G' else 12)
    if lg=='mlb': return n>=4 if b=='SP' else b=='B' and n>=10 and m(10,2)>=3
    return n>=4
def fbrole(k,b,H):
    a=lambda q,*i:np.mean([sum(r[j] for j in i) for r in H[-q:]])
    if k=='rush_yds': return a(4,5)>=(4 if b=='QB' else 8)
    if k in('rec','rec_yds'): return a(4,11)>=3.5
    if b=='QB': return a(3,2)>=10
    return a(4,5,11)>=6
def build(lg,G):
    mk=MK[lg]
    gs=sorted(G,key=lambda g:(G[g].get('d',''),g))
    hist=collections.defaultdict(list)            # pid -> rows
    opp={k:collections.defaultdict(lambda:[0.,0]) for k in mk}   # (tid,b)->[sum,n]
    lgp={k:collections.defaultdict(lambda:[0.,0.,0]) for k in mk} # b->[stat,usage,teamgames]
    tg=collections.defaultdict(list)  # tid -> list of dict pid->row
    out=[]
    byday=collections.OrderedDict()
    for g in gs: byday.setdefault(G[g]['d'],[]).append(g)
    for d,gl in byday.items():
        upd=[]
        for g in gl:
            for tid,T in G[g]['t'].items():
                rows={str(r[0]):[r[0],r[1]]+[float(x or 0) for x in r[2:]] for r in T.get('p',[])}
                upd.append((tid,str(T.get('opp')),rows))
                rec=tg[tid][-5:]
                absent=[]
                if lg in('nba','cbb') and len(tg[tid])>=4:
                    cand={p for t in rec for p in t}
                    for p in cand:
                        if p in rows: continue
                        fr=sum(p in t for t in rec)/len(rec)
                        hh=hist[p]
                        if len(hh)>=4 and np.mean([r[2] for r in hh[-10:]])>=15: absent.append((fr,hh))
                for pid,r in rows.items():
                    H=hist[pid]; b=bucket(lg,r[1])
                    if lg=='mlb': H=[x for x in H if (bucket(lg,x[1])==b)]
                    if lg=='mlb' and b=='RP': continue
                    if not elig(lg,b,H): continue
                    for k,M in mk.items():
                        if M['pos'] and b not in M['pos']: continue
                        if lg in('nfl','cfb') and not fbrole(k,b,H): continue
                        v=np.array([M['f'](x) for x in H]);u=np.array([M['u'](x) for x in H])
                        if u.sum()<=0 or u[-10:].sum()<=0: continue
                        L=lgp[k][b]
                        if L[1]<=0 or L[2]<20: continue
                        age=np.arange(len(v))[::-1]
                        W=[.5**(age/h) for h in HL_U]; Us=[(w*u).sum()/w.sum() for w in W]
                        W=[.5**(age/h) for h in HL_R]; Rn=[(w*v).sum() for w in W]; Rd=[(w*u).sum() for w in W]
                        o=opp[k][(str(T.get('opp')),b)]; lgm=L[0]/L[2]
                        vac=0.
                        if absent:
                            tm=np.mean([sum(M['f'](x) for x in t.values()) for t in rec])
                            vac=sum(fr*np.mean([M['f'](x) for x in hh[-10:]]) for fr,hh in absent)/max(tm,1e-6)
                        line=M.get('line') or max(math.floor(np.median(v))+.5,.5); hit=v>line
                        out.append((lg,k,d,g,pid,b,M['f'](r),line,*Us,*Rn,*Rd,L[0]/L[1],o[0],o[1],lgm,vac,
                          .5*u[-5:].mean()+.5*u.mean(), .6*v.sum()/u.sum()+.4*v[-10:].sum()/u[-10:].sum(), v.mean(), v[-5:].mean(), max(v.std(),.5), len(v), hit.mean(), hit[-10:].mean()))
        for tid,op,rows in upd:
            for k,M in mk.items():
                s=collections.defaultdict(float);
                for r in rows.values():
                    b=bucket(lg,r[1]);x=M['f'](r);s[b]+=x;L=lgp[k][b];L[0]+=x;L[1]+=M['u'](r)
                for b in s: o=opp[k][(op,b)];o[0]+=s[b];o[1]+=1;lgp[k][b][2]+=1
            tg[tid].append(rows)
            for p,r in rows.items(): hist[p].append(r)
    return out
def mus(A,p):
    iu,ir,m,c,w,g=p
    nu,nr=len(HL_U),len(HL_R)
    U=A['U'][:,iu]; lr=A['lr']; R=(A['Rn'][:,ir]+m*A['um']*lr)/(A['Rd'][:,ir]+m*A['um'])
    f=(A['os']+c*A['lgm'])/((A['on']+c)*A['lgm'])
    return np.maximum(U*R*np.clip(f,.5,2)**w*(1+g*A['vac']),.05)
over=lambda mu,k,line:np.clip(betainc(np.floor(line)+1,k,mu/(k+mu)),.03,.97)
def ll(p,y): return float(-np.mean(np.where(y,np.log(p),np.log(1-p))))
KG=[.7,1,1.5,2,3,5,8,12,20,35,60,1000]
def fit(A,lines,hasvac,start=None):
    y=[(A['v']>l) for l in lines]
    def loss(p,k):
        mu=mus(A,p); return sum(ll(over(mu,k,l),yy) for l,yy in zip(lines,y))/len(lines)
    cur=list(start[:6]) if start else [1,2,3,8,.5,0.];k=start[6] if start else 8;best=loss(cur,k)
    grids=[range(4),range(4),[0,1,3,6,12,25],[2,5,10,20,40],[0,.25,.5,.75,1],[0,.15,.3,.45,.6,.8] if hasvac else [0]]
    for _ in range(3):
        b0=best
        for K in KG:
            e=loss(cur,K)
            if e<best-1e-6: best,k=e,K
        for i,gr in enumerate(grids):
            for x in gr:
                t=list(cur);t[i]=x;e=loss(t,k)
                if e<best-1e-6: best,cur=e,t
        if b0-best<1e-6: break
    return cur,k
def arrays(R):
    a=lambda i:np.array([r[i] for r in R],float); b=8;nu,nr=len(HL_U),len(HL_R)
    A=dict(v=a(6),line=a(7),U=np.array([r[b:b+nu] for r in R],float),Rn=np.array([r[b+nu:b+nu+nr] for r in R],float),Rd=np.array([r[b+nu+nr:b+nu+2*nr] for r in R],float))
    j=b+nu+2*nr
    for n in('lr','os','on','lgm','vac','ou','orr','sm','l5','sd','n','rs','r10'): A[n]=a(j);j+=1
    A['um']=A['U'][:,-1]
    A['d']=np.array([r[2] for r in R])
    return A
lg_=lambda p:np.log(p/(1-p))
def platt(ps,ys):
    from scipy.optimize import minimize
    x=lg_(np.concatenate(ps));y=np.concatenate(ys).astype(float)
    f=lambda t:np.mean(np.logaddexp(0,t[0]+t[1]*x)-y*(t[0]+t[1]*x))+(.5*(t[1]-1)**2+.5*t[0]**2)*20/len(x)
    return minimize(f,[0.,1.]).x
cal=lambda p,t:np.clip(1/(1+np.exp(-(t[0]+t[1]*lg_(p)))),.03,.97)
def oldp(lg,k,A,line):
    raw=np.where(A['on']>0,A['os']/np.maximum(A['on'],1)/A['lgm'],1);F=1+(np.clip(raw,.85,1.15)-1)*.5
    if k in NBK.get(lg,{}): return over(np.maximum(A['ou']*A['orr']*F,.05),NBK[lg][k],line)
    pr=(.55*A['sm']+.45*A['l5'])*F;pn=ndtr((pr-line)/A['sd'])
    rs,r10=A['rs'],A['r10'];w=A['n']/(A['n']+8)
    return np.clip(.5+(w*(.55*r10+.45*rs)+(1-w)*pn-.5)*.85,.08,.88)

MIN_TRAIN,MIN_TEST,MIN_DAYS=300,200,5
def enc(p,k,t): return [HL_U[p[0]] if HL_U[p[0]]<1e5 else 0,HL_R[p[1]] if HL_R[p[1]]<1e5 else 0,*p[2:6],k,round(float(t[0]),3),round(float(t[1]),3)]
def dec(e): return [HL_U.index(e[0] or 1e6),HL_R.index(e[1] or 1e6),*e[2:6],e[6]],e[7:9]
def prob(A,e,line): p,t=dec(e); return cal(over(mus(A,p[:6]),p[6],line),t)
def gain(new,old,y,d):
    """mean log-loss gain of new over old, with its 95% range (whole days resampled)"""
    g=np.where(y,np.log(new/old),np.log((1-new)/(1-old)));u,ix=np.unique(d,return_inverse=True)
    s=np.bincount(ix,g);c=np.bincount(ix);q=np.random.default_rng(0).integers(0,len(u),(2000,len(u)));b=s[q].sum(1)/c[q].sum(1)
    return float(g.mean()),float(np.percentile(b,2.5)),float(np.percentile(b,97.5))
def tune(lg,G,cur):
    R=build(lg,G);out=dict(cur);notes=[]
    if not R: return out,notes
    days=sorted({r[2] for r in R});sp=days[int(len(days)*.72)]
    for k,M in MK[lg].items():
        RR=[r for r in R if r[1]==k]
        if len(RR)<MIN_TRAIN+MIN_TEST: continue
        A=arrays(RR);tr=A['d']<sp;T={n:x[tr] for n,x in A.items()};V={n:x[~tr] for n,x in A.items()}
        if len(T['v'])<MIN_TRAIN or len(V['v'])<MIN_TEST or len(set(V['d']))<MIN_DAYS: continue
        ls=[T['line']] if M.get('line') else [T['line'],np.maximum(np.floor(T['sm'])+.5,.5),np.maximum(np.floor(T['sm']*.8)+.5,.5)]
        now=cur.get(k);p,kk=fit(T,ls,lg in('nba','cbb'),dec(now)[0] if now else None)
        e=enc(p,kk,platt([over(mus(T,p),kk,l) for l in ls],[T['v']>l for l in ls]))
        y=V['v']>V['line'];pe=prob(V,e,V['line']);old=np.clip(oldp(lg,k,V,V['line']),.03,.97)
        base=prob(V,now,V['line']) if now else old
        g,lo,hi=gain(pe,base,y,V['d']);go=gain(pe,old,y,V['d']);act='kept' if now else 'not used'
        if lo>0 and go[0]>0: out[k]=e;act='updated' if now else 'added'
        elif now:
            c=gain(base,old,y,V['d'])
            if c[2]<0: out.pop(k);act='dropped'
        print(f"  {lg} {k:9s} n={len(y):6d} days={len(set(V['d'])):3d} vs {'current' if now else 'old    '} {g:+.4f} [{lo:+.4f},{hi:+.4f}]  vs old {go[0]:+.4f} [{go[1]:+.4f},{go[2]:+.4f}]  {act}",flush=True)
        if act in('updated','added','dropped'): notes.append([lg,k,act,round(c[0] if act=='dropped' else g,4)])
    return out,notes
if __name__=='__main__':
    ROOT=sys.argv[1];F=os.path.join(ROOT,'data','tp.json');J=json.load(open(F));now=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
    ch=[];fail=0;checked=[]
    for lg in sys.argv[2:] or list(MK):
        try:
            G=get(DATA+lg+'_box_cache.json')['games'];last=max((g.get('d','') for g in G.values()),default='')
            if not last or J['tuned'].get(lg)==last: print(lg,'no new games, skipped');continue
            J['TP'][lg],n=tune(lg,G,J['TP'].get(lg,{}));J['tuned'][lg]=last;ch+=n;checked.append(lg)
        except Exception as e:
            import traceback;traceback.print_exc();fail=1        # that league keeps its settings
    if checked:
        J['updated']=now;J['log']=(J.get('log',[])+[{'t':now,'checked':checked,'changes':ch}])[-30:]
        json.dump(J,open(F,'w'),separators=(',',':'))
    print('changes:',ch or 'none');sys.exit(fail)
