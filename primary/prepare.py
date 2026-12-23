from collections import Counter,defaultdict
from pathlib import Path
import subprocess,sys,tempfile,os,secrets
import build_blinded_3a_v12 as b
import outcomes_3b as out

def groups(es,mode):
    g,c,p,_=b.rebuild(es)
    if mode=='u':
        for t in g:t.bridged=False
        return g,bool(c)
    q=Counter()
    gg,_,_,risk,_=b.bridges(es,g,c,p,'main' if mode=='m' else 'a',b.W,b.DEAD,b.timeok,q)
    return gg,risk
def reform(gs):
    lookup={e.idx:g for g in gs for e in g.parts};out={}
    for name,sets in b.batch_diag(gs)[1].items():
        for q in sets:
            u=lookup[q[0].idx];v=lookup[q[-1].idx]
            if q[0].idx==min(e.idx for e in u.parts if e.team==q[0].team):
                out[name,u.first.idx,q[0].team]=(v,len(q))
    return out
def worker(job):
    number,m,teammap=job
    try:
        raw=(V/'events'/f'{m.mid}.json').read_bytes()
        lr=(V/'lineups'/f'{m.mid}.json').read_bytes()
        main=b.process(m,raw,lr)
        meta=dict(game=number,competition_id=m.c,season_id=m.y,source_group=b.group(m.c),side1=teammap[m.teams[0]],side2=teammap[m.teams[1]],readable=int(not main.rawbad),clean=int(not main.bad))
        if main.rawbad:return meta,[],{},{}
        a=b.process(m,raw,lr,'a');u=b.process(m,raw,lr,'unmerged')
        rr=b.lineup(lr)[0];es,H,_,bad=b.validate(raw,m.teams,rr,Counter());assert not bad
        gs,risk=groups(es,'m');ag,_=groups(es,'a');ug,_=groups(es,'u')
        views={x:{g.first.idx:g for g in v} for x,v in [('m',gs),('a',ag),('u',ug)]}
        alt=reform(gs)
        injury=any(e.ty==b.SUB and e.reason==b.INJ for e in es if e.p in (1,2)) and any(e.ty in ('Injury Stoppage','Player Off') for e in es if e.p in (1,2))
        meta.update(a_clean=int(not a.bad),u_clean=int(not u.bad),no_risk=int(not risk),no_card=int(not main.cards),no_injury=int(not injury),no_clock=int(not main.p2['reversals']),regular=int(b.knockout(m.c,m.stage)=='0'))
        book=defaultdict(set);saved={};need=Counter()
        def add(label,records,mode='m',rule=None):
            for r in records:
                tid=r['_team'];idx=r['_index'];f=teammap[tid]
                g=views[mode][idx];endgroup=g
                if rule:
                    endgroup,n=alt[rule,idx,tid];assert n==r['A']+1
                anchor=endgroup.nxt
                assert g.first.p==2 and endgroup.ok and anchor.r and anchor.p==2
                if not rule:assert 0<=anchor.t-g.first.t<=120000
                key=f'{number}_{mode}_{idx}_{f}_'+(rule if rule else 'x')
                book[key].add(label)
                if key in saved:continue
                if not set(b.COLS)<=set(r):
                    assert rule
                    hist,counts=b.prefix(raw,es,H[1],g.first,m.teams)
                    assert hist and set(b.COLS)<=set(r)|set(hist[tid])
                    r=dict(r,**hist[tid]);need['prefix_for_split']+=1
                d={k:r[k] for k in b.COLS if k not in ('row_uid','match_cluster_id')}
                d.update(token=key,game=number,team_code=f,mode=mode,rule=rule or 'x',stop_index=idx,anchor_stop=endgroup.first.idx,anchor=anchor.idx,t0_ms=anchor.t,h2_ms=H[2],
                    direction=r.get('_dir'),old_direction=r.get('_old_dir'),bridge=endgroup.kind if endgroup.bridged else 'none',extra_W=0)
                if endgroup.bridged:
                    left,right=endgroup.old_halves
                    assert left.last.idx<anchor.idx<right.first.idx and left.last.t<=anchor.t<=right.first.t
                    d['extra_W']=int(any(t.ty in b.W-{'Tactical Shift'} for t in es[right.last.j+1:right.end]))
                saved[key]=d
        add('Main',main.rows)
        for label in ('S1','S2_complete','S2_legacy_complete','S3a_strict_9a','S3_strict','S7a','S7b','S7c','S7d','S7f_strict_clock','S8a','S8b','S10b'):
            add(label,main.branches[label])
        add('S3b_p1a_only',a.rows,'a');add('S3c_v10_unmerged',u.rows,'u')
        add('S3d_minute',main.branches['S3_minute'],rule='minute')
        add('S3e_chain120',main.branches['S3_chain120'],rule='chain120')
        for k,row in saved.items():row['branches']='|'.join(sorted(book[k]))
        stats={n:main.stat[n] for n in ('match_stops','team_batches','halftime_batches','shared_stops','regular_moves','ordinary_batches','p2_band_batches','batch_size_1','batch_size_2','batch_size_3+')}
        for rule in ('minute','chain120'):
            for z in ('same','merge','split','both'):
                stats[rule+'_'+z]=sum(v for (key,unit,a0,a1),v in main.transition.items() if rule==key and unit=='team_batch' and a1==z)
        stats['prefix_for_split']=need['prefix_for_split']
        return meta,list(saved.values()),stats,dict(main.p1)
    except Exception as exc:
        import traceback
        raise RuntimeError('Closed ledger error at line '+str(traceback.extract_tb(exc.__traceback__)[-1].lineno)+' '+type(exc).__name__) from None
def frameinfo(ms):
    tm=sorted({k for m in ms for k in m.teams})
    return {k:i+1 for i,k in enumerate(tm)}
def perjob(job):
    num,m,tm,ds=job
    if not ds:return []
    try:
        teams={tm[v]:v for v in m.teams}
        raw=(V/'events'/f'{m.mid}.json').read_bytes()
        es,hs,_,bad=b.validate(raw,m.teams,b.lineup((V/'lineups'/f'{m.mid}.json').read_bytes())[0],Counter())
        assert not bad
        mask=bytearray(len(es))
        for v in es:
            if v.p==2:mask[v.src]=1
        data=b.proj(raw,'|'+out.FIELDS,bytes(mask))
        ctx=out.prepare([e for e in data if e]);assert len(ctx[0])==sum(mask)
        views={};subs={}
        for mode in set(z['mode'] for z in ds):
            gg,_=groups(es,mode)
            views[mode]={g.first.idx:g for g in gg}
            subs[mode]=[]
            for g in gg:
                if g.first.p!=2 or g.ht:continue
                for who in g.teams:
                    parts=[e for e in g.parts if e.team==who]
                    subs[mode].append((g.first.idx,who,len(parts),parts[0].t,parts[0].idx,[e.reason for e in parts]))
        cache={};rs=[]
        for z in ds:
            mode=z['mode'];g=views[mode][int(z['anchor_stop'])]
            f=teams[int(z['team_code'])];o=next(t for t in m.teams if t!=f)
            r=g.nxt;t=r.t;i=r.idx;H=hs[2]
            assert (t,i,H)==tuple(int(z[k]) for k in ('t0_ms','anchor','h2_ms'))
            if g.bridged:
                u,v=g.old_halves;assert u.last.idx<i<v.first.idx and u.last.t<=t<=v.first.t
            elif not g.last.idx<i:raise ValueError('anchor')
            if int(z['locked']):out.check_clock((min(t+900000,H)-t)/1000)
            k=mode,i,f,g.last.idx
            if k not in cache:
                cache[k]=out.measure(ctx,f,o,t,i,H,{e.idx for e in g.parts},subs[mode],g.last.idx)
            rs.append(dict(token=z['token'],**cache[k]))
        return rs
    except Exception as exc:
        import traceback
        raise RuntimeError('STOP: '+type(exc).__name__+' at '+str(traceback.extract_tb(exc.__traceback__)[-1].lineno)) from None

def prepare(checkout,dest):
    global V
    if not __debug__:raise RuntimeError('Assertions are required')
    root=Path(__file__).resolve().parents[1]
    assert not dest.is_relative_to(root) and not dest.is_relative_to(checkout)
    def git(*args):return subprocess.check_output(['git','-C',str(checkout),*args]).decode().strip()
    assert git('rev-parse','HEAD')=='4b73468fc5b0f1950f9f66fada70ad3a4f9327cb'
    assert not git('status','--porcelain','--untracked-files=no','--','data')
    V=checkout/'data'
    os.umask(0o077)
    dest.mkdir(parents=True,exist_ok=False)
    frame=[];records=[]
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        b.init(b.compile_lib(tmp),secrets.token_bytes(32))
        ms=[]
        for r in b.readcsv(root/'competition_seasons.csv'):
            c,y=int(r['competition_id']),int(r['season_id'])
            batch=[b.meta_record(e) for e in b.proj((V/'matches'/str(c)/(str(y)+'.json')).read_bytes(),b.META)]
            assert len(batch)==int(r['indexed_matches']) and all((m.c,m.y)==(c,y) for m in batch)
            ms+=batch
        ms.sort(key=lambda m:(m.c,m.y,m.mid))
        assert len(ms)==len({m.mid for m in ms})==1141
        teams=frameinfo(ms)
        for i,m in enumerate(ms):
            meta,ledger,_,_=worker((i+1,m,teams))
            if not meta['clean']:continue
            frame.append(dict(competition_id=m.c,season_id=m.y,match_cluster_id=str(i+1)))
            selected=[d for d in ledger if 'Main' in d['branches'].split('|')]
            for d in selected:
                d['match_cluster_id']=str(i+1)
                d['row_uid']=d['token']
            records.extend(selected)
        keep,ng=b.sparse(records)
        assert (len(frame),len(records),len(keep),ng)==(1089,1590,1570,23)
        assert len({x['game'] for x in keep})==863 and sum(x['A'] for x in keep)==701
        groups_by_match=defaultdict(list)
        for z in keep:
            z['locked']=1
            groups_by_match[z['game']].append(z)
        output=[]
        for n,batch in sorted(groups_by_match.items()):
            values=perjob((n,ms[n-1],teams,batch))
            assert len(values)==len(batch)
            for d,r in zip(batch,values):
                assert d['token']==r['token'] and r['Y'] is not None
                output.append(dict({k:d[k] for k in b.COLS},Y=r['Y']))
        assert len(output)==1570
        b.save(dest/'primary.csv',output)
        b.save(dest/'frame.csv',frame)
        print('Private inputs ready. Keep both files outside the release.')
if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('Arguments: checkout and new private output directory')
    prepare(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
