"""Structural eligibility, linkage and pre-stoppage predictors.
"""
from pathlib import Path
from rules_v12 import bridges,clocks,priority,RISKS
from collections import Counter,defaultdict
import os,sys,math,csv,json,hashlib,hmac,secrets,re,datetime,tempfile,ctypes,subprocess,itertools,uuid
from types import SimpleNamespace as NS
from concurrent.futures import ProcessPoolExecutor
P=Path(__file__).resolve().parent
W={'Tactical Shift','Bad Behaviour','Injury Stoppage','Player Off','Player On'}
DEAD={'Kick Off':'From Kick Off','Throw-in':'From Throw In','Corner':'From Corner','Goal Kick':'From Goal Kick','Free Kick':'From Free Kick'}
TOUCH={'Pass','Carry','Ball Receipt*','Interception','Ball Recovery','Dribble','Shot','Clearance','Goal Keeper','Miscontrol'}
INJ='Injury';SUB='Substitution';BEGIN='Half Start';END='Half End'
KEY='row_uid match_cluster_id stratum competition_id season_id source_group window_order A B_cat elig_flags'.split()
BASE='sec2 score3 gd home_list knockout policy remP_f remP_o remW_o ht_f ht_o bench_f bench_o bench_proxy_f bench_proxy_o since_f since_o none_f none_o yc_f yc_o inj_f inj_o last_owner last_zone dead_hint rF_f rF_o rPass_f rPass_o rShot_f rShot_o rShare earlyPass earlyShot earlyShare'.split()
COLS=KEY+BASE
META='match_id match_date home_team.home_team_id away_team.away_team_id competition_stage.name competition.competition_id season.season_id'
ROSTER='team_id lineup.player_id lineup.positions.from lineup.positions.from_period lineup.positions.position_id lineup.positions.position lineup.positions.start_reason'
STRUCT=('id index period timestamp minute related_events duration type.name team.id player.id position.id play_pattern.name '
 'substitution.replacement.id substitution.outcome.name tactics.lineup.player.id tactics.lineup.position.id '
 'pass.type.name shot.type.name foul_committed.card.name bad_behaviour.card.name '
 'player_off.permanent player_off.Permanent half_start.late_video_start half_end.early_video_end half_end.match_suspended '
 'half_start.Late_Video_Start half_end.Early_Video_End half_end.Match_Suspended half_start.Late_Video_Start '
 'half_start.lateVideoStart half_end.earlyVideoEnd half_end.matchSuspended late_video_start early_video_end match_suspended '
 'half_start.Late~Video~Start half_end.Early~Video~End half_end.Match~Suspended')
# 0 skip, 1 prior movement, 2 prior score, 3 state of last qualifying event.
MOVE='location pass.end_location pass.outcome.name carry.end_location duration'
SCORE='shot.outcome.name related_events duration'
PRIOR='|'+MOVE+'|'+SCORE+'|location out possession_team.id pass.outcome.name'
SRC={'43','55','223','1267'}
GNAME=['women_club','women_tournament','men_tournament']
def group(c):return GNAME[2 if str(c) in SRC else 1 if str(c) in ('72','53') else 0]
def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def sha(b):return hashlib.sha256(b).hexdigest()
def hashfile(p):return sha(p.read_bytes())
def readcsv(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def save(p,rows,cols=None):
    rows=list(rows);cols=cols or list(rows[0])
    with p.open('x',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(rows)
def jsave(p,r):
    with p.open('x') as f:json.dump(r,f,indent=2,allow_nan=False);f.write('\n')
def compile_lib(tmp):
    out=Path(tmp)/'projection.dylib'
    subprocess.run(['/usr/bin/clang++','-std=c++17','-O3','-dynamiclib',str(P/'project_bytes.cpp'),'-o',str(out)],check=True)
    return str(out)
def init(lib,key=b'fixture'):
    global project,secret
    secret=key
    project=ctypes.CDLL(lib).project
    project.restype=ctypes.c_long
    project.argtypes=[ctypes.c_char_p,ctypes.c_long,ctypes.c_char_p,ctypes.c_char_p,ctypes.c_long,ctypes.c_void_p]
def proj(b,paths,mask=b''):
    assert isinstance(b,bytes)
    dst=ctypes.create_string_buffer(len(b)+1)
    n=project(b,len(b),paths.encode(),mask,len(mask),dst)
    if n<0:raise ValueError('JSON_STRUCTURE')
    return json.loads(dst[:n])
def tok(*v):
    return hmac.new(secret,('/'.join(map(str,v))).encode(),'sha256').hexdigest()[:24]
def val(d,*keys):
    for k in keys:
        if not isinstance(d,dict):return None
        d=d.get(k)
    return d
def clock(s):
    h,m,r=s.split(':');i,f=(r+'.').split('.')[:2]
    assert len(h)==len(m)==len(i)==2 and len(f)<=3 and 0<=int(m)<60 and 0<=int(i)<60
    return ((int(h)*60+int(m))*60+int(i))*1000+int((f+'000')[:3])
def event(x,j):
    ty=val(x,'type','name');pa=val(x,'pass','type','name');sh=val(x,'shot','type','name')
    r=pa if ty=='Pass' and pa in DEAD else sh if ty=='Shot' and sh in ('Kick Off','Corner','Free Kick','Penalty') else 'Drop' if ty=='Referee Ball-Drop' else None
    pattern=val(x,'play_pattern','name')
    mismatch=r in DEAD and DEAD[r]!=pattern
    return NS(j=j,invalid=False,dur=x.get('duration'),rel=x.get('related_events') or [],src=x['src'],idx=x.get('index'),id=x.get('id'),p=x.get('period'),t=clock(x['timestamp']),m=x.get('minute'),ty=ty,
      team=val(x,'team','id'),player=val(x,'player','id'),pos=val(x,'position','id'),incoming=val(x,'substitution','replacement','id'),
      reason=val(x,'substitution','outcome','name'),card=val(x,'foul_committed','card','name') or val(x,'bad_behaviour','card','name'),
      perm=val(x,'player_off','permanent') is True or val(x,'player_off','Permanent') is True,pa=pa,sh=sh,r=r,pattern=pattern,
      formation={val(l,'player','id'):val(l,'position','id') for l in (val(x,'tactics','lineup') or [])},mismatch=mismatch)
def fits(t):return 120000<=t<1800000
def timeok(t,r):return r is not None and 0<=r-t<=120000 and r<2700000
def type_hint(e):
    if e is None:return 'NO_ANCHOR'
    if e.r:return 'R_'+e.r
    # A restart diagnostic may expose an action class only, never a result.
    if e.ty in (BEGIN,END,SUB,'Pass','Carry','Pressure','Foul Committed','Foul Won','Duel','Ball Receipt*','Interception','Clearance','Offside','50/50'):return e.ty
    return 'OTHER_NON_W'
def validate(raw,teams,rosters,trace=None):
    bad=set();H={};xi={};ids=set();last={};prev=0;phase={}
    try:
        obj=proj(raw,STRUCT)
        if not all(type(x.get('index'))==int for x in obj):return [],{}, {},{'INDEX'}
        for i,x in enumerate(obj):x['src']=i
        obj.sort(key=lambda x:x['index'])
        es=[event(x,j) for j,x in enumerate(obj)]
    except (ValueError,KeyError,TypeError,AttributeError,AssertionError):return [],{}, {},{'PARSE'}
    for e,x in zip(es,obj):
        try:
            canonical=uuid.UUID(e.id)
            if canonical in ids:bad.add('UUID')
            ids.add(canonical)
        except (ValueError,TypeError,AttributeError):bad.add('UUID')
        if e.idx!=e.j+1:bad.add('INDEX')
        if type(e.p)!=int or e.p not in range(1,6) or e.p<prev:bad.add('PERIOD');continue
        prev=e.p
        if e.p>2:continue
        if e.t<last.get(e.p,0):bad.add('CLOCK_REVERSAL')
        last[e.p]=e.t
        if e.ty==BEGIN:
            if phase.get(e.p) not in (None,BEGIN):bad.add('RESTARTED_PERIOD')
            phase[e.p]=BEGIN
        elif e.ty==END:
            if e.p not in phase:bad.add('NO_START')
            phase[e.p]=END;H[e.p]=e.t
        elif e.ty=='Starting XI' and e.p==1 and 1 not in phase:pass
        else:
            if e.p not in phase:bad.add('NO_START')
            if phase.get(e.p)==END:bad.add('AFTER_END')
            phase[e.p]='ACTIVE'
        if e.ty in (BEGIN,END):
            for rec in (x,x.get('half_start') or {},x.get('half_end') or {}):
                for k,v in rec.items():
                    s=re.sub('[ _]','',k).lower()
                    if s in ('latevideostart','earlyvideoend','matchsuspended') and v is not False:bad.add(s.upper())
        if e.ty=='Starting XI':
            if e.team in xi:bad.add('STARTERS')
            xi[e.team]=e.formation
        if e.ty==SUB and e.team not in teams:bad.add('SUB_TEAM')
        if not e.ty:bad.add('UNKNOWN_EVENT')
    for p in (1,2):
        if H.get(p,-1)<2700000:bad.add('SHORT_OR_MISSING_HALF_'+str(p))
    if len(teams)!=2 or None in teams or len(set(teams))!=2 or set(teams)!=set(rosters) or set(teams)!=set(xi):bad.add('TEAMS')
    for tm in teams:
        z=xi.get(tm,{});rr=rosters.get(tm,{})
        if len(z)!=11 or None in z or list(z.values()).count(1)!=1:bad.add('STARTERS')
        if None in rr or not set(z).issubset(rr) or len(set(rr)-set(z))<2:bad.add('ROSTER')
    if 'CLOCK_REVERSAL' in bad:
        ck=clocks(es)
        if trace is not None:trace.update(ck)
        if ck['narrow_all']:bad.discard('CLOCK_REVERSAL')
    return es,H,xi,bad

def rebuild(es):
    """Adjudicate neighboring substitutions without access to action success or endpoints."""
    batches=[];cards=[];pairs={};exceptions=[]
    for p in (1,2):
        block=[x for x in es if x.p==p]
        start=next((e.j for e in block if e.ty not in W|{SUB,BEGIN,'Starting XI'}),len(es))
        subs=[e for e in block if e.ty==SUB]
        def interval(e):return p==2 and e.j<start
        a=None;groups=[];unresolved=set()
        for b in subs:
            link=False
            if a:
                g=[x for x in es[a.j+1:b.j] if x.ty not in W]
                gap=b.t-a.t;link=not g
                if any(x.ty in (BEGIN,END) for x in g):link=False
                flags=set()
                if g and ((len(g)==1 and g[0].r and 0<=b.t-g[0].t<1000) or gap<1000):flags.add('SHORT')
                if not g and a.m!=b.m:flags.add('CROSS_MINUTE')
                if not g and gap>120000:flags.add('LONG_GAP')
                if g and not any(x.r for x in g):flags.add('NO_EXPLICIT_R_BETWEEN')
                if g and not g[0].r:flags.add('FIRST_NOT_R')
                if g and g[0].mismatch:flags.add('PATTERN')
                if not link and interval(a) and not interval(b) and g and g[0].r!='Kick Off':flags.add('OPENING')
                hard=flags-{'CROSS_MINUTE','PATTERN','FIRST_NOT_R'}
                if hard:
                    unresolved.update([a.j,b.j])
                if flags:
                    decision='UNKNOWN' if hard or 'FIRST_NOT_R' in flags else ('JOIN_DEFAULT' if link else 'SPLIT_DIRECT')
                    cards.append((a,b,flags,decision,g[0] if g else None))
                if p==2 and (fits(a.t) or fits(b.t)) and not(interval(a) or interval(b)):
                    pairs[a.j]=(b.j,set(flags))
            if not link:groups.append([])
            groups[-1].append(b);a=b
        for parts in groups:
            a,b=parts[0],parts[-1]
            ix=b.j+1
            while ix<len(es) and es[ix].p==p and es[ix].ty in W:ix+=1
            nxt=es[ix] if ix<len(es) and es[ix].p==p else None
            ht=interval(a)
            restart=nxt is not None and bool(nxt.r)
            ok=restart and timeok(a.t,nxt.t)
            flags=set()
            if not ht:
                if not restart:flags.add('FIRST_NOT_R')
                elif a.p==2 and fits(a.t) and not ok:flags.add('RESTART_DELAY')
                if restart and nxt.mismatch:flags.add('PATTERN')
                if a.p==2 and not any(x.ty not in W|{SUB,BEGIN} for x in es[start:a.j] if x.p==2 and x.r):
                    if start<a.j and es[start].r!='Kick Off' and a.t<120000:flags.add('OPENING');unresolved.add(a.j)
                if flags:
                    if b.j in pairs:pairs[b.j][1].update(flags)
                    if not any(v is not None and u.j==b.j and flags<=f for u,v,f,_,_ in cards):
                        cards.append((b,None,flags,'DIRECT_FLAGGED' if ok and flags=={'PATTERN'} else 'UNKNOWN',nxt))
            if any(e.j in unresolved for e in parts):exceptions.append(a.j)
            batches.append(NS(first=a,last=b,parts=parts,teams=sorted(set(e.team for e in parts)),ht=ht,nxt=nxt,
               end=ix,ok=bool(ok),unresolved=any(e.j in unresolved for e in parts),flags=flags))
    return batches,cards,pairs,min(exceptions,default=10**9)


def validxy(loc):
    return isinstance(loc,list) and len(loc)>=2 and all(type(x) in (int,float) and math.isfinite(x) for x in loc[:2]) and 0<=loc[0]<=120 and 0<=loc[1]<=80
def move(e,d):
    """R10 or isolated L15 only. Returns (successful pass, crossing)."""
    if e.ty=='Pass':
        if e.pa in DEAD:return 0,0
        if e.pa not in (None,'Recovery','Interception') or not isinstance(d.get('pass'),dict):return None,None
        z=d['pass']
        if 'outcome' in z:
            if val(z,'outcome','name') in ('Out','Pass Offside','Unknown','Injury Clearance','Incomplete'):return 0,0
            return None,None
        end=z.get('end_location')
    else:end=val(d,'carry','end_location')
    start=d.get('location')
    if not (validxy(start) and validxy(end)):return (None if e.ty=='Pass' else 0),None
    return int(e.ty=='Pass'),int(start[0]<80<=end[0])
def own_goals(own,teams):
    used=set();tot=Counter()
    def benefit(e):return e.team if e.ty=='Own Goal For' else next((t for t in teams if t!=e.team),None)
    for e,rel in own:
        if e.id in used:continue
        if e.team not in teams:return None
        mates=[q for q,links in own if q.id!=e.id and (q.id in rel or e.id in links)]
        if not mates:mates=[q for q,_ in own if q.id!=e.id and q.p==e.p and q.t==e.t]
        if len(mates)>1:return None
        if mates:
            other=mates[0]
            if other.ty==e.ty or other.id in used or benefit(other)!=benefit(e):return None
            used.add(other.id)
        used.add(e.id);tot[benefit(e)]+=1
    return tot
def T(e,h):return e.t+(h if e.p==2 else 0)
def prefix(raw,es,h,a,teams,nc=False):
    now=h+a.t;lo=now-1500000;hi=now-600000
    early,recent=Counter(),Counter()
    miss=set();prior=[];dur=bytearray(len(es));sel=bytearray(len(es));last=None
    for e in es[:a.j]:
        if e.invalid:continue
        t=T(e,h)
        if t>=now:continue
        if nc and not lo<=t<hi:continue
        if e.ty not in W|{SUB}:last=e
        block='L' if lo<=t<hi else 'E' if t<lo else 'R'
        prior.append((e,t,block))
        if (e.ty in ('Pass','Carry') and ((block=='L')==nc) and not(block=='E' and e.ty=='Carry')) or (e.ty=='Shot' and not nc):
            dur[e.src]=1
    lengths=proj(raw,'|duration',bytes(dur))
    next_touch={};fence=Counter()
    for e,t,w in reversed(prior):
        upper=hi if w=='L' else lo if w=='E' else now
        if dur[e.src]:
            d=lengths[e.src].get('duration')
            done=t+1000*d if type(d) in (int,float) and math.isfinite(d) and d>=0 else next_touch.get((e.p,w),math.inf)
            if e.ty=='Shot':
                if done<now:sel[e.src]=2
                else:fence['unresolved_score']+=1
            elif done<upper:sel[e.src]=1
            else:fence['unconfirmed_'+w]+=1
        if not nc and e.ty in ('Own Goal For','Own Goal Against'):sel[e.src]=2
        if e.ty in TOUCH:next_touch[e.p,w]=t
    data=proj(raw,PRIOR,bytes(sel))
    goals=Counter();own=[];inj=set()
    for e,t,w in prior:
        k=e.team;d=data[e.src];b=early if w=='E' else recent
        if w=='R' and e.ty=='Injury Stoppage':inj.add(k)
        if sel[e.src]==1:
            pa,en=move(e,d)
            for key,v in [('F',en),('Pass',pa)]:
                if w=='E' and key=='F' or nc and key=='Pass':continue
                if k not in teams:miss.update((w,key,i) for i in teams)
                elif v is None:miss.add((w,key,k))
                else:b[key,k]+=v
        if nc:continue
        if e.ty=='Shot':
            outcome=val(d,'shot','outcome','name')
            if not outcome or k not in teams:fence['unresolved_score']+=1
            elif outcome=='Goal':goals[k]+=1
            if w!='L':
                if k not in teams or e.sh is None:miss.update((w,'Shot',i) for i in (teams if k not in teams else [k]))
                elif e.sh!='Penalty':b['Shot',k]+=1
        if e.ty in ('Own Goal Against','Own Goal For'):own.append((e,d.get('related_events') or []))
    def get(w,feat,k):
        if (w,feat,k) in miss:return None
        return (early if w=='E' else recent)[feat,k]
    def diff(u,v,s=1):return None if None in [u,v] else (u-v)*s
    def share(u,v):return None if None in [u,v] or u+v==0 else u/(u+v)
    if nc:
        return {f:diff(get('L','F',f),get('L','F',o)) for f,o in (teams,teams[::-1])}
    og=own_goals(own,teams)
    if og is None or fence['unresolved_score']:return None,fence
    goals.update(og);out={}
    context={}
    if last:
        cm=bytearray(len(es));cm[last.src]=3
        # If the last pass is still incomplete, expose no result, end point or out flag.
        if last.ty in ('Pass','Carry') and sel[last.src]!=1:cm[last.src]=4
        context=proj(raw,PRIOR+'|location possession_team.id',bytes(cm))[last.src]
    for f,o in (teams,teams[::-1]):
        gap=goals[f]-goals[o];owner=val(context,'possession_team','id')
        x=dict(gd=max(-3,min(gap,3)),score3='draw' if gap==0 else 'behind' if gap<0 else 'ahead',
               inj_f=int(f in inj),inj_o=int(o in inj),last_owner='focal' if owner==f else 'other' if owner==o else 'UNKNOWN',
               last_zone='UNKNOWN',dead_hint='UNKNOWN')
        if last:
            loc=context.get('location')
            if validxy(loc) and last.team in teams:
                xx=loc[0] if last.team==f else 120-loc[0];x['last_zone']='back' if xx<40 else 'middle' if xx<80 else 'front'
            x['dead_hint']='foul' if last.ty in ('Foul Committed','Foul Won','Offside') or val(context,'pass','outcome','name')=='Pass Offside' else 'out' if context.get('out') is True else 'goal' if last.ty in ('Own Goal Against','Own Goal For') or val(data[last.src],'shot','outcome','name')=='Goal' else 'other'
        for feat in ('F','Pass','Shot'):
            x['r'+feat+'_f']=get('R',feat,f);x['r'+feat+'_o']=get('R',feat,o)
        x['rShare']=share(x['rPass_f'],x['rPass_o'])
        for feat in ('Pass','Shot'):x['early'+feat]=diff(get('E',feat,f),get('E',feat,o),600000/lo)
        x['earlyShare']=share(get('E','Pass',f),get('E','Pass',o))
        out[f]=x
    return out,fence

def lineup(raw):
    r={};bad=False
    for z in proj(raw,ROSTER):
        team=z.get('team_id')
        if team in r:bad=True
        r[team]={}
        for pl in z.get('lineup',[]):
            k=pl.get('player_id')
            if k in r[team]:bad=True
            r[team][k]=pl.get('positions') or []
    return r,bad
def on_min(s):
    try:
        a=list(map(int,str(s).split(':')))
        if len(a)==2:return a[0]
        if len(a)==3:return a[0]*60+a[1]
    except ValueError:pass
    return None
POSITIONS=['Goalkeeper','Right Back','Right Center Back','Center Back','Left Center Back','Left Back','Right Wing Back','Left Wing Back','Right Defensive Midfield','Center Defensive Midfield','Left Defensive Midfield','Right Midfield','Right Center Midfield','Center Midfield','Left Center Midfield','Left Midfield','Right Wing','Right Attacking Midfield','Center Attacking Midfield','Left Attacking Midfield','Left Wing','Right Center Forward','Striker','Left Center Forward','Secondary Striker']
PMAP={k.lower():i+1 for i,k in enumerate(POSITIONS)}
def line(n):return None if n not in range(2,26) else int(n>=9)+int(n>=17)
def incoming(e,roster,shift,qc):
    pos=set()
    if shift and shift.get(e.incoming):pos.add(shift[e.incoming])
    for q in roster.get(e.incoming,[]):
        if q.get('from_period')!=e.p or e.m is None or on_min(q.get('from'))!=e.m:continue
        reason=q.get('start_reason')
        if reason=='Tactical Shift' and not shift:continue
        if reason not in ('Substitution - On (Tactical)','Substitution - On (Injury)','Tactical Shift'):continue
        if reason!='Tactical Shift' and reason!='Substitution - On ('+str(e.reason)+')':return None,'REASON_CONFLICT'
        n=q.get('position_id');byname=PMAP.get((q.get('position') or '').lower().strip())
        if n and byname and n!=byname:
            qc['source_id_name_conflict']+=1;return None,'POSITION_CONFLICT'
        if n or byname:
            if shift and shift.get(e.incoming)!=(n or byname):
                qc['source_shift_vs_'+('shift' if reason=='Tactical Shift' else 'entry')]+=1
            pos.add(n or byname)
    if len(pos)>1:
        if not shift:qc['source_multiple_entry']+=1
        if all(line(q)!=None for q in pos):
            # §3.2: nonkeeper status is unanimous, only the specific position is unknown.
            # Internal sentinel 0 is never mapped to a line value or exported.
            qc['source_conflict_all_outfield']+=1
            return 0,'POSITION_CONFLICT'
    if len(pos)!=1:return None,'POSITION_CONFLICT' if pos else 'POSITION_UNKNOWN'
    n=pos.pop()
    return (n,'OK') if n in range(1,26) else (None,'POSITION_UNKNOWN')
def bench_proxy(known,unknown):return known+max(0,unknown-2)
class State:
    def __init__(self,xi,rr):
        self.active=set(xi);self.bench=set(rr)-self.active;self.temp=set();self.out=set();self.red=set();self.yellow=set()
        self.pos=dict(xi);self.used=0;self.win=0;self.ht=0;self.last=None;self.bad=False
    def apply(self,e):
        u=e.player
        if e.card in ('Red Card','Second Yellow'):
            if u in self.red:return
            if u not in self.active|self.temp|self.out|self.bench:self.bad=True
            self.active.discard(u);self.bench.discard(u);self.temp.discard(u);self.red.add(u)
        elif e.card=='Yellow Card':self.yellow.add(u)
        if e.ty=='Player Off':
            if u not in self.active:self.bad=True
            self.active.discard(u)
            if e.perm:self.out.add(u)
            else:self.temp.add(u)
        if e.ty=='Player On':
            if u not in self.temp or u in self.out|self.red:self.bad=True
            else:self.temp.remove(u);self.active.add(u)
        if e.ty=='Tactical Shift':
            if set(e.formation)!=self.active|self.temp or list(e.formation.values()).count(1)!=1:self.bad=True
            else:self.pos.update(e.formation)
    def change(self,parts,positions,ht,h,shift):
        remove={e.player for e in parts};new={e.incoming for e in parts}
        if (len(remove)!=len(parts) or len(new)!=len(parts) or not remove<=self.active|self.temp or not new<=self.bench
            or None in remove|new or remove&new):self.bad=True
        self.active-=remove;self.temp-=remove;self.out|=remove
        self.active|=new;self.bench-=new
        for e,pos in zip(parts,positions):
            if pos is None and (self.pos.get(e.player)==1 or e.pos==1):self.bad=True
            self.pos[e.incoming]=pos
        if shift:self.pos.update(shift)
        if sum(self.pos.get(k)==1 for k in self.active|self.temp)!=1:self.bad=True
        self.used+=len(parts);self.win+=int(not ht);self.ht+=len(parts)*ht;self.last=h if ht else T(parts[0],h)
def policy(c,y,date):return int((c,y)==(37,90) and date>='2021-02-06')
def knockout(c,stage):
    st=(stage or '').lower().strip()
    if st in ('group stage','regular season','league stage','championship round','relegation round','relegation group','championship group','group phase','league','regular','championship','relegation'):return '0'
    if re.search('round of (16|32)|quarter|semi|final|third|3rd|knockout|play.off|last 16|place',st):return '1'
    return 'UNKNOWN'
def meta_record(x):
    return NS(mid=x.get('match_id'),c=val(x,'competition','competition_id'),y=val(x,'season','season_id'),date=x.get('match_date'),
       teams=[val(x,'home_team','home_team_id'),val(x,'away_team','away_team_id')],stage=val(x,'competition_stage','name'))
def flagrow(st,f,o,stamp):
    z=dict(remW_o=3-st[o].win)
    for m,suf in [(f,'f'),(o,'o')]:
        q=st[m]
        for key,v in dict(remP=5-q.used,ht=min(q.ht,2),bench=min(8,bench_proxy(0,len(q.bench))),bench_proxy=int(bool(q.bench)),
                   since=30 if q.last is None else min(30,(stamp-q.last)/60000),none=int(q.last is None),yc=len(q.yellow&q.active)).items():z[key+'_'+suf]=v
    return z


def size(n):return '3+' if n>=3 else str(n)
def batch_diag(groups):
    # Two units. Transition matrices use a common individual-substitution denominator.
    matrix=Counter();alt={}
    allparts=[e for g in groups if not g.ht for e in g.parts]
    link={e.j:(g.first.j,e.team) for g in groups if not g.ht for e in g.parts}
    for rule in ('minute','chain120'):
        buckets=defaultdict(list);tail={};code={}
        for e in allparts:
            key=(e.p,e.team)
            if rule=='minute':label=(key,e.m) if e.m is not None else (key,'unknown',e.j)
            else:
                if key not in tail or e.t-tail[key]>120000:code[key]=e.j
                label=(key,code[key]);tail[key]=e.t
            buckets[label].append(e)
        original=defaultdict(set);to=defaultdict(set);back=defaultdict(set)
        for label,q in buckets.items():
            for e in q:
                src=link[e.j];original[src].add(e.j);to[src].add(label);back[label].add(src)
        for src,vals in original.items():
            split=len(to[src])>1;merged=any(len(back[label])>1 for label in to[src])
            what='both' if split and merged else 'split' if split else 'merge' if merged else 'same'
            matrix[rule,'team_batch',size(len(vals)),what]+=1
        for label,q in buckets.items():
            for e in q:matrix[rule,'player_move',size(len(original[link[e.j]])),size(len(q))]+=1
        alt[rule]=list(buckets.values())
    return matrix,alt
def card_rows(mid,records):
    out=[]
    for i,(a,b,flags,verdict,nxt) in enumerate(records):
        out.append(dict(card_uid=tok('card',mid,i),review_match=tok('review',mid),period=a.p,first_ms=a.t,
          next_sub_ms=b.t if b else '',same_side=int(b.team==a.team) if b else '',gap_ms=b.t-a.t if b else '',
          anchor_class=type_hint(nxt),anchor_offset_ms=nxt.t-a.t if nxt else '',anchor_to_next_ms=b.t-nxt.t if b and nxt and nxt.r else '',
          pattern=nxt.pattern if nxt and nxt.r else '',trigger='+'.join(sorted(flags)),decision=verdict,closure='RULE_DEFAULT_CLOSED',
          reviewer_1='NO_RATING_RECORDED',reviewer_2='NO_RATING_RECORDED',external_evidence='NONE'))
    return out
def sparse(rows,direction=False):
    tally=Counter(((r['stratum'],r.get('_dir') if direction else None),r['A']) for r in rows)
    keep={s for s,a in tally if tally[s,1]>=5 and tally[s,0]>=5}
    return [r for r in rows if (r['stratum'],r.get('_dir') if direction else None) in keep],len(keep)
def process(m,raw,lr,mode='main'):
    mid=m.mid;c=m.c;y=m.y;teams=m.teams
    cluster=tok('cluster',mode,mid)
    info=NS(uid=cluster,c=c,y=y,mid=mid,rows=[],cards=[],stat=Counter(),fail=Counter(),transition=Counter(),branches=defaultdict(list),issues=Counter(),bad=set(),rawbad=set())
    stat=info.stat;info.p1=Counter();info.p2=Counter();info.mode=mode
    try:rr,dupe=lineup(lr)
    except (KeyError,ValueError,TypeError):info.bad.add('LINEUP_PARSE');return info
    es,H,xi,bad=validate(raw,teams,rr,info.p2)
    if dupe:bad.add('ROSTER_DUPLICATE')
    if (c,y)==(37,90) and not m.date:bad.add('POLICY_DATE')
    info.rawbad=bad.copy();info.bad=bad.copy()
    if bad:return info
    h=H[1];ko=knockout(c,m.stage)
    stat['structurally_readable']=1
    stat['copa_95_96']=int(c==223 and y==282);stat['policy_wsl']=policy(c,y,m.date)
    groups,cards,pairs,first_unknown=rebuild(es)
    if mode!='unmerged':
        groups,cards,first_unknown,risk,triggers=bridges(es,groups,cards,pairs,mode,W,DEAD,timeok,info.p1)
        info.issues.update(triggers)
    else:
        risk=bool(cards)
        for g in groups:g.bridged=False
    stat['pairs_total']=len(pairs)
    st={k:State(xi[k],rr[k]) for k in teams}
    stopstates={};perplayer={};prior=0;rule_excess=10**9;allbase=[];score_bad=False
    for g in groups:
        a=g.first;now=T(a,h);co={}
        for e in es[prior:a.j]:
            if e.team in st:st[e.team].apply(e)
            elif e.card or e.ty in ('Player On','Player Off','Tactical Shift'):
                for q in st.values():q.bad=True
        prior=g.end
        for f in g.teams:
            o=teams[1] if f==teams[0] else teams[0]
            q=st[f];parts=[e for e in g.parts if e.team==f]
            # Changes are atomic. Formation after the last change must contain all entrants.
            shifts=[e for e in es[a.j:g.end] if e.ty=='Tactical Shift' and e.team==f]
            boundary=g.nxt.j if g.nxt else g.end
            before=[x for x in shifts if x.j<boundary]
            shift=before[-1].formation if before and all(e.incoming in before[-1].formation for e in parts) else {}
            # A management snapshot after R never supplies a new S2 direction or pre-stop covariate.
            # Use only vetoes for conflicting keeper status; retain a count of affected cases.
            poses=[];direction=[];old_direction=[];reasons=set();conflict=set()
            for e in parts:
                pos,tag=incoming(e,rr[f],shift,info.issues)
                entry=[z.get('position_id') for z in rr[f].get(e.incoming,[]) if z.get('from_period')==e.p and on_min(z.get('from'))==e.m and z.get('start_reason')=='Substitution - On ('+str(e.reason)+')']
                original=next((x for x in (g.old_halves if g.bridged else [g]) if e in x.parts),None)
                orig_sh=[z for z in shifts if original.first.j<=z.j<original.end]
                lastid=orig_sh[-1].formation.get(e.incoming) if orig_sh and all(z.incoming in orig_sh[-1].formation for z in original.parts if z.team==f) else None
                if lastid==1 and any(n in range(2,26) for n in entry):
                    info.p1['entry_to_GK_veto']+=1;pos,tag=None,'POSITION_CONFLICT'
                if g.bridged and any(x.j>=boundary and x.formation.get(e.incoming)==1 for x in shifts):
                    pos,tag=None,'POSITION_CONFLICT'
                newdir,olddir=priority(e,parts,before,boundary,pos,tag)
                if len(entry)==1 and line(entry[0]) is not None and line(shift.get(e.incoming)) is not None:
                    info.p1['9b_dual_outfield']+=1
                    info.p1['9b_fine']+=int(entry[0]!=shift[e.incoming])
                    info.p1['9b_coarse']+=int(line(entry[0])!=line(shift[e.incoming]))
                if g.bridged and any(x.j>=boundary and e.incoming in x.formation for x in shifts):
                    info.p1['post_anchor_shift_veto_or_ignored']+=1
                poses.append(pos)
                r=set()
                if e.reason!='Tactical':r.add('INJURY' if e.reason=='Injury' else 'UNKNOWN_REASON')
                if e.pos==1 or q.pos.get(e.player)==1 or pos==1:r.add('GK')
                if (e.pos not in range(1,26) and not q.pos.get(e.player)) or pos is None:r.add('ROLE')
                if tag!='OK':info.issues[tag]+=1
                if tag in ('POSITION_CONFLICT','REASON_CONFLICT','POSITION_UNKNOWN'):conflict.add(tag)
                if e.pos and q.pos.get(e.player) and (e.pos==1)!=(q.pos[e.player]==1):
                    conflict.add('GK_CONFLICT');r.add('ROLE')
                if line(e.pos)!=None and line(newdir)!=None:direction.append(line(newdir)-line(e.pos))
                if line(e.pos)!=None and line(olddir)!=None:old_direction.append(line(olddir)-line(e.pos))
                perplayer[e.j]=(r,parts[0].j,g)
                reasons|=r
            if any(n==0 for n in poses):info.issues['outfield_only_batches']+=1
            base=set()
            if any(v.bad for v in st.values()):base.add('STATUS')
            if any(len(v.active)!=11 for v in st.values()):base.add('NOT_11')
            if g.ht:base.add('INTERVAL')
            elif a.p!=2 or not fits(a.t):base.add('TIME')
            if any(v.win>1 for v in st.values()):base.add('WINDOW')
            if any(v.used>2 for v in st.values()):base.add('PERSONS')
            if any(bench_proxy(0,len(v.bench))<2 for v in st.values()):base.add('BENCH')
            if a.j>=first_unknown:base.add('AMBIG_LEDGER')
            if score_bad:base.add('SCORE_UNKNOWN')
            if any(e.p==a.p and e.t==a.t and (e.ty in (SUB,'Shot','Own Goal Against','Own Goal For','Player Off','Player On') or e.card) for e in es[0:a.j]):
                base.add('SAME_TIME_STATE')
            if not g.ht and any(e.ty in ('Player Off','Player On') or e.card in ('Red Card','Second Yellow') for e in es[a.j:g.end]):
                # Temporaries restored before restart are handled after the atomic update.
                if any(e.card in ('Red Card','Second Yellow') and e.player in st[e.team].active for e in es[a.j:g.end] if e.team in st):base.add('IN_STOP_LOSS')
            if conflict:
                cards.append((parts[0],None,conflict,'LINE_UNKNOWN_OUTFIELD_CONFIRMED' if all(n is not None and n!=1 for n in poses) and not reasons else 'UNKNOWN',None))
                for subevent in parts:
                    if subevent.j in pairs:pairs[subevent.j][1].update(conflict)
            row=dict(row_uid=tok('row',mode,mid,a.idx,f),match_cluster_id=cluster,stratum=f'{c}/{y}/{q.win+1}',competition_id=c,season_id=y,
                 source_group=group(c),window_order=q.win+1,A=len(parts)-1,B_cat=size(len(g.parts)-len(parts)) if len(g.parts)-len(parts)<2 else '2+',
                 elig_flags='11v11|ordinary|proxy|verified_restart',sec2=a.t/1000,home_list=int(f==teams[0]),knockout=ko,policy=policy(c,y,m.date),
                 _old_dir=sum(old_direction) if len(old_direction)==len(parts) else None,_dir=sum(direction) if len(direction)==len(parts) else None,_j=a.j,_team=f,_mid=mid,_index=a.idx,**flagrow(st,f,o,now))
            co[f]=NS(base=base,reasons=reasons,row=row,parts=parts,poses=poses,shift=shift,stop=g)
            stopstates[(a.j,f)]=co[f]
        for f,item in co.items():
            q=st[f];q.change(item.parts,item.poses,g.ht,h,item.shift)
            if q.used>5 or q.win>3:
                if rule_excess==10**9:cards.append((a,None,{'RULE_EXCESS'},'ISOLATE_MATCH',None))
                rule_excess=min(rule_excess,a.j)
                if a.j in pairs:pairs[a.j][1].add('RULE_EXCESS')
        for e in es[a.j:g.end]:
            if e.ty!=SUB and e.ty!='Tactical Shift' and e.team in st:st[e.team].apply(e)
        for f,item in co.items():
            if any(v.bad for v in st.values()):
                if 'STATUS' not in item.base:
                    cards.append((a,None,{'IDENTITY_CONFLICT'},'UNKNOWN',None))
                    if a.j in pairs:pairs[a.j][1].add('IDENTITY_CONFLICT')
                item.base.add('STATUS')
            if any(len(v.active)!=11 for v in st.values()):item.base.add('NOT_11')
            if a.j>=rule_excess:item.base.add('EXCESS_NOW')
        if any(not i.base for i in co.values()):
            hist=None
            if any(g.ok and len(i.parts)<=2 and not i.reasons and not i.base for i in co.values()):
                hist,counts=prefix(raw,es,h,a,teams)
                info.issues.update(counts)
                if hist is None:score_bad=True
            for f,item in co.items():
                if score_bad:item.base.add('SCORE_UNKNOWN')
                if hist:item.row.update(hist[f])
        allbase.extend(co.values())
    stat['pairs_triggered']=info.p1['9a_union']
    for _,flags in pairs.values():
        for flag in flags:info.issues['pair_'+flag]+=1
    info.p1['admissible_after']=int(rule_excess==10**9)
    info.p1['recovered']=int(not info.p1['old_clean'] and rule_excess==10**9)
    if info.p2['reversals']:
        # audit only historical completion logic. Invalid BR has no timestamp.
        for z in es:
            if not z.invalid:continue
            prev=es[z.j-1]
            info.p2['left_without_duration']+=int(type(prev.dur) not in (float,int) or not math.isfinite(prev.dur) or prev.dur<0)
            info.p2['no_later_valid_touch_P1']+=int(not any(not y.invalid and y.p==1 and y.ty in TOUCH for y in es[z.j+1:]))
            info.p2['no_later_valid_touch_P1_with_missing_duration']+=int(not any(not y.invalid and y.p==1 and y.ty in TOUCH for y in es[z.j+1:]) and prev.dur is None)
    info.cards=card_rows(mid,cards)
    if rule_excess<10**9:
        info.bad.add('RULE_EXCESS')
        info.issues['over_five_people']+=int(any(q.used>5 for q in st.values()))
        info.issues['over_three_windows']+=int(any(q.win>3 for q in st.values()))
        info.issues['excess_with_short']+=int(any('SHORT' in r['trigger'] for r in info.cards))
        info.issues['excess_with_unresolved_ledger']+=int(first_unknown<10**9)
    if not info.bad:
        stat['admissible_match']=1
        stat['women_club_matches']=int(group(c)=='women_club')
        stat['match_stops']=len(groups)
        stat['team_batches']=len(allbase)
        stat['halftime_batches']=sum(i.stop.ht for i in allbase)
        stat['shared_stops']=sum(len(g.teams)>1 for g in groups)
        stat['regular_moves']=sum(len(i.parts) for i in allbase)
        stat['ordinary_batches']=sum(not i.stop.ht for i in allbase)
        stat['p2_band_batches']=sum(not i.stop.ht and i.stop.first.p==2 and fits(i.stop.first.t) for i in allbase)
        for item in allbase:stat['batch_size_'+size(len(item.parts))]+=1
    injury_proxy=any(e.ty==SUB and e.reason==INJ for e in es if e.p in (1,2)) and any(e.ty in ('Injury Stoppage','Player Off') for e in es if e.p in (1,2))
    order='STATUS NOT_11 IN_STOP_LOSS SAME_TIME_STATE SCORE_UNKNOWN INTERVAL TIME WINDOW PERSONS BENCH INJURY UNKNOWN_REASON GK ROLE SIZE AMBIG_LEDGER EXCESS_NOW NO_RESTART'.split()
    for item in allbase:
        g=item.stop;r=item.row;f=r['_team']
        fail=item.base|item.reasons
        if len(item.parts) not in (1,2):fail.add('SIZE')
        if not info.bad and not fail:
            stat['restart_denominator']+=1
            if not g.ok:info.fail[type_hint(g.nxt) if not (g.nxt and g.nxt.r) else 'DELAY_GT_120']+=1
        if not g.ok:fail.add('NO_RESTART' if not g.ht else 'INTERVAL')
        if not info.bad:
            if fail:stat['primary_'+next(k for k in order if k in fail)]+=1
            for k in fail:stat['any_'+k]+=1
        if fail:continue
        if rule_excess>r['_j']:info.branches['S7b'].append(r)
        if info.bad:continue
        assert all(k in r for k in COLS)
        if 0 in item.poses:
            info.issues['confirmed_outfield_no_line_primary']+=1
        info.rows.append(r)
        if r['B_cat']=='0':info.branches['S1'].append(r)
        if r['_dir'] is not None:info.branches['S2_complete'].append(r)
        if r['_old_dir'] is not None:info.branches['S2_legacy_complete'].append(dict(r,_dir=r['_old_dir']))
        if not cards:info.branches['S3_strict'].append(r)
        if not risk:info.branches['S3a_strict_9a'].append(r)
        if not info.p2['reversals']:info.branches['S7f_strict_clock'].append(r)
        if g.nxt.t<=1800000:info.branches['S10b'].append(r)
        if g.bridged:
            info.p1['bridge_eligible_rows']+=1
            info.p1['bridge_eligible_A'+str(r['A'])]+=1
            info.p1['bridge_eligible_right_lag_1s']+=int(g.last.t-g.nxt.t>=1000)
            info.p1['bridge_eligible_trigger_bonly']+=int(g.kind=='b_only')
            info.p1['bridge_eligible_bonly_lag_1s']+=int(g.kind=='b_only' and g.last.t-g.nxt.t>=1000)
            info.p1['bridge_eligible_bonly_no_BR']+=int(g.kind=='b_only' and (not g.old_halves[1].nxt or g.old_halves[1].nxt.ty!='Ball Receipt*'))
        if info.p2['reversals']:
            info.p2['p2_eligible_rows']+=1
            for z in es:
                if not z.invalid:continue
                prev=es[z.j-1];delta=T(g.first,h)-prev.t
                label='E' if delta>1500000 else 'L15' if delta>600000 else 'R10'
                info.p2['left_in_'+label]+=1
                assert (h+r['sec2']*1000-prev.t>1500000)==(label=='E')
                ub=T(g.first,h)-(1500000 if label=='E' else 600000 if label=='L15' else 0)
                if type(prev.dur) in (int,float) and math.isfinite(prev.dur) and prev.dur>=0:
                    info.p2['left_timed_out_'+label]+=int(prev.t+prev.dur*1000>=ub)
                elif not any(not y.invalid and y.p==1 and y.ty in TOUCH and y.t<ub for y in es[z.j+1:]):
                    info.p2['left_no_completion_'+label]+=1
        if not injury_proxy:info.branches['S7a'].append(r)
        if ko=='0':info.branches['S7c'].append(r)
        if (c,y) not in [(53,106),(37,281)]:info.branches['S7d'].append(r)
        # No independent pre-match reserve positions in the registered open-data input.
        if r['window_order']==1:info.branches['S8a'].append(r)
    if info.bad:return info
    if info.rows:
        info.branches['S8b'].append(min(info.rows,key=lambda r:(r['sec2'],r['_index'],sha(f"{mid}/{r['_team']}/20261217".encode()),r['_team'])))
    info.transition,alts=batch_diag(groups)
    for name,subsets in alts.items():
        if name=='minute' and any(e.m is None for subset in subsets for e in subset):continue
        for subset in subsets:
            e=subset[0];u=perplayer[e.j];v=perplayer[subset[-1].j];item=stopstates[u[2].first.j,e.team]
            if len(subset)>2 or u[1]!=e.j or item.base or not u[2].ok or not v[2].ok or u[2].unresolved or v[2].unresolved:continue
            if v[2].first.j>=first_unknown or any(perplayer[z.j][0] for z in subset):continue
            info.branches['S3_'+name].append(dict(item.row,A=len(subset)-1))
    return info
