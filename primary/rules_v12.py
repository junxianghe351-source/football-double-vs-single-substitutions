"""Approved structural rules. No file paths, event performance or outcome values."""
from collections import Counter,defaultdict
from types import SimpleNamespace as NS
from decimal import Decimal,ROUND_HALF_EVEN
from math import isfinite
RISKS={'SHORT','FIRST_NOT_R','LONG_GAP','NO_EXPLICIT_R_BETWEEN','RESTART_DELAY','OPENING','PATTERN','P1a','P1b','COMPETING_R','P1_CHAIN'}
S='Substitution';B='Ball Receipt*';SHIFT='Tactical Shift'
def clocks(es,accept=True):
    """P2' requires a whole-match conjunction. An invalid time becomes None, no correction."""
    out=Counter();idx=[];high=defaultdict(int);last={}
    subs=[e for e in es if e.p<=2 and e.ty==S]
    for k,v in enumerate(es):
        if v.p>2:continue
        u=last.get(v.p);z=es[k+1] if k+1<len(es) else None
        if u and u.t>v.t:
            out['reversals']+=1
            ok1=u.p==v.p==1
            ok2=u.ty=='Pass' and u.t>2700000 and u.t>=high[u.p]
            ok3=v.ty==B and 0<v.t<5000 and v.id in u.rel and u.id in v.rel
            ok4=bool(z and z.p==u.p and z.t>=u.t)
            near=any(t.p==v.p and (min(abs(u.t-t.t),abs(v.t-t.t))<=15000 or min(abs(u.idx-t.idx),abs(v.idx-t.idx))<=10) for t in subs)
            anchor=bool(u.r and next((a.ty for a in reversed(es[:u.j]) if a.p==u.p and a.ty not in ('Tactical Shift','Bad Behaviour','Injury Stoppage','Player Off','Player On')),None)==S)
            wide=ok1 and ok2 and ok3 and ok4 and not near and not anchor
            keep=wide and z.ty=='Half End'
            for flag,x in [('not_period1',not ok1),('bad_left',not ok2),('bad_receipt',not ok3),('no_resume',not ok4),('near_sub',near),('direct_restart',anchor),('resume_only_not_end',wide and not keep),('wide_pass',wide),('edge_pass',keep)]:
                out[flag]+=int(x)
            if keep:idx.append(v)
        high[v.p]=max(high[v.p],v.t);last[v.p]=v
    if out['reversals']:
        out['wide_all']=int(out['wide_pass']==out['reversals'])
        out['narrow_all']=int(len(idx)==out['reversals'])
        if accept and out['narrow_all']:
            for v in idx:v.t=None;v.invalid=True
            out['INVALID_CLOCK_NA']=len(idx)
    return out
def priority(e,ss,shifts,endindex,pose,tag):
    """Separate known outfield status from direction. Never move post-anchor shifts backward."""
    before=[z for z in shifts if z.j<endindex]
    latest=before[-1] if before else None
    ok=bool(latest and latest.j>ss[-1].j and all(a.incoming in latest.formation for a in ss))
    old=pose if pose in range(2,26) else None
    if pose is None or pose==1:return None,old
    if ok:
        n=latest.formation.get(e.incoming)
        if n in range(2,26):return n,old
    return old,old
def bridges(es,old,cards,pairs,mode,W,dead,timeok,q):
    """Rebuild candidates once on untouched groups, then resolve only approved boundaries."""
    cand=[];competing=set();byidx={e.id:e for e in es}
    q['old_stops']=len(old)
    q['old_windows']=sum(len(g.teams) for g in old if not g.ht)
    oldpeople=Counter(e.team for g in old for e in g.parts)
    oldwins=Counter(t for g in old if not g.ht for t in g.teams)
    q['old_over5']=int(max(oldpeople.values(),default=0)>5)
    q['old_over3']=int(max(oldwins.values(),default=0)>3)
    q['old_clean']=int(not(q['old_over3'] or q['old_over5']))
    for i,(left,right) in enumerate(zip(old,old[1:])):
        if left.ht or right.ht or left.first.p!=right.first.p:continue
        a,u,v=left.first,left.last,right.first
        raw=es[u.j+1:v.j];G=[x for x in raw if x.ty not in W]
        if len(G)!=1 or G[0].ty!='Pass' or G[0].pa not in dead:continue
        r=G[0];n=right.nxt
        assert r is left.nxt
        lag=v.t-r.t
        q['single_D']+=1
        bi=bool(n and n.ty==B and n.p==r.p and n.team==r.team and n.id in r.rel and r.id in n.rel)
        unique=bi and sum(k in byidx and byidx[k].ty==B for k in r.rel)==1 and sum(k in byidx and byidx[k].ty=='Pass' and byidx[k].pa in dead for k in n.rel)==1
        d=int((Decimal(str(r.dur))*1000).quantize(Decimal(1),rounding=ROUND_HALF_EVEN)) if type(r.dur) in (float,int) and isfinite(r.dur) else -1
        within=0<=r.t-a.t<=120000
        ca=bool(unique and d>0 and n.t!=None and u.t<=r.t<v.t<n.t and lag<d and abs(n.t-r.t-d)<=1 and all(x.t<n.t for x in right.parts))
        cb=bool(u.t<=r.t<=v.t and lag<1000)
        if not(ca or cb):continue
        ma={x.ty for x in es[a.j:right.end] if x.j!=r.j and x.ty not in (S,SHIFT)}
        mb={x.ty for x in es[a.j:right.last.j+1] if x.j!=r.j and x.ty not in (S,SHIFT)}
        compete=bool(n and n.r)
        q['over120']+=int(not within)
        q['competing_R']+=int(compete)
        if not within:continue
        if compete:
            if (ca and not ma) or (mode=="main" and cb and not mb):competing.add(i)
            if u.j in pairs:pairs[u.j][1].add('COMPETING_R')
            cards.append((u,v,{'COMPETING_R'},'UNKNOWN',r));continue
        qa=ca and not ma;qb=cb and not mb
        cand.append(NS(i=i,a=qa,b=qb,ca=ca,cb=cb,u=u,v=v,r=r,ma=ma,mb=mb,lag=lag,bi=bi,unique=unique,d=d,n=n))
    valid={e.i for e in cand if e.a or (mode=='main' and e.b)}
    joins={};claims=set();kinds={}
    for e in cand:
        k=e.i;u,v,r=e.u,e.v,e.r
        chain=bool({k-1,k+1}&(valid|competing))
        for l,y,block in [('a',e.ca,e.ma),('b',e.cb,e.mb)]:
            if y and block and not chain:
                q['only_management_'+l]+=1
                for t in block:q['management_'+l+'_'+t]+=1
        if (e.ca and e.ma or e.cb and e.mb) and not chain:q['either_management_veto']+=1
        if (e.ca or e.cb) and not(e.a or e.b) and not chain:q['only_management_union']+=1
        if k not in valid:continue
        fl=set()
        if e.a:fl.add('P1a')
        if e.b and mode=='main':fl.add('P1b')
        if chain:fl.add('P1_CHAIN')
        if u.j in pairs:pairs[u.j][1].update(fl)
        cards.append((u,v,fl,'UNKNOWN' if chain else 'BRIDGE_'+('AB' if len(fl)==2 else next(iter(fl))),r))
        q['candidates']+=1
        if chain:q['chain_rejected']+=1;continue
        joins[k]=r;claims.add((u.j,v.j))
        label='both' if len(fl)==2 else 'a_only' if 'P1a' in fl else 'b_only'
        kinds[k]=label;q[label]+=1;q['joined']+=1
        q['same_side']+=int(u.team==v.team)
        q['gate_pair_joined']+=int(u.j in pairs)
        if label=='b_only':
            q['b_no_bilateral_same_team']+=int(not e.bi)
            q['b_no_immediate_nonadmin_BR']+=int(not e.n or e.n.ty!=B)
            q['b_first_nonadmin_not_BR']+=int(e.n is not None and e.n.ty!=B)
            q['b_at_or_beyond_duration']+=int(e.d>=0 and e.lag>=e.d)
            q['b_missing_duration']+=int(e.d<0)
            q['b_tie']+=int(e.lag==0)
            q['b_mismatch']+=int(r.mismatch)
            q['b_right_group_extends_1s']+=int(old[k+1].last.t-r.t>=1000)
            q['b_rejected_a_due_to_W']+=int(e.ca and bool(e.ma))
        if label in ('both','b_only'):q['b_first_to_rightmost_ge_1s']+=int(old[k+1].last.t-r.t>=1000)
    # All counts below are taken from pre-adjudication cards, never after removing approved edges.
    risk=any(fl&RISKS for _,_,fl,_,_ in cards)
    trigger=Counter()
    for j,(n,fs) in pairs.items():
        label=fs&RISKS;flags=label-{'P1a','P1b'}
        q['9a_before_P1']+=int(bool(flags));q['9a_P1_candidates']+=int(bool(fs&{'P1a','P1b'}))
        q['9a_added']+=int(bool(label) and not flags);q['9a_union']+=int(bool(label))
        if label:trigger['combination_'+'+'.join(sorted(label))]+=1
        if 'CROSS_MINUTE' in fs:
            q['9c_cross']+=1;q['9c_W_only']+=int(n>j+1);q['9c_raw_empty']+=int(n==j+1)
        for l in fs:q['pair_'+l]+=1
    un=set();newcards=[]
    for u,v,fl,act,n in cards:
        if v is not None and (u.j,v.j) in claims and 'SHORT' in fl:
            act='SHORT_RESOLVED_BY_P1'
        elif v is not None and fl & {'SHORT','LONG_GAP','NO_EXPLICIT_R_BETWEEN','OPENING','P1_CHAIN','COMPETING_R'}:
            un.update((u.j,v.j))
        if v is None and 'OPENING' in fl:un.add(u.j)
        newcards.append((u,v,fl,act,n))
    merged=[]
    for i,g in enumerate(old):
        if i-1 in joins:continue
        if i in joins:
            h=old[i+1];r=joins[i];parts=g.parts+h.parts
            m=NS(first=g.first,last=h.last,parts=parts,teams=sorted(set(e.team for e in parts)),ht=False,
              nxt=r,end=h.end,ok=timeok(g.first.t,r.t),flags=g.flags|h.flags,bridged=True,kind=kinds[i],old_halves=(g,h))
            assert m.first.j<r.j<m.last.j and m.first.t<=r.t
        else:m=g;m.bridged=False
        m.unresolved=any(e.j in un for e in m.parts)
        merged.append(m)
    q['new_windows']=sum(len(g.teams) for g in merged if not g.ht)
    q['window_reduction']=q['old_windows']-q['new_windows']
    q['new_stops']=len(merged);q['changed_groups']=int(bool(joins));q['changed_windows']=int(q['window_reduction']>0)
    q['risk_match']=int(risk)
    assert q['old_stops']-q['new_stops']==q['joined']
    return merged,newcards,min([g.first.j for g in merged if g.unresolved] or [10**9]),risk,trigger
