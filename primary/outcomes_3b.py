"""Clock in integer ms. Pure measurement, with no weight, team names or sampling logic."""
import math,itertools
from collections import Counter,defaultdict
from build_blinded_3a_v12 import clock,val,DEAD,TOUCH
SHR={'Kick Off','Free Kick','Corner','Penalty'}
KNOWN={'Incomplete','Injury Clearance','Out','Pass Offside','Unknown'}
FT={'Ball Recovery','Interception','Duel','Pass','Carry','Ball Receipt*','Shot','Clearance','Miscontrol','Dribble'}
FOUL={'Foul Committed','Foul Won'}
FIELDS=('id index period timestamp type.name team.id possession possession_team.id location duration out related_events '
        'pass.type.name pass.end_location pass.outcome.name carry.end_location shot.type.name shot.outcome.name shot.statsbomb_xg '
        'ball_recovery.recovery_failure foul_committed.advantage foul_won.advantage')
def num(v):return type(v) in (int,float) and math.isfinite(v)
def xy(v):
    if isinstance(v,(list,tuple)) and len(v)>=2 and all(num(c) for c in v[:2]) and 0<=v[0]<=120 and 0<=v[1]<=80:return tuple(v[:2])
def movement(e):
    typ=e['ty']
    if typ not in ('Pass','Carry'):return False
    if typ=='Carry':return True if isinstance(e.get('carry'),dict) else None
    p=e.get('pass')
    if not isinstance(p,dict):return None
    if e['pt'] in DEAD:return False
    if 'outcome' in p:return False if e['po'] in KNOWN else None
    if 'type' in p and e['pt'] not in ('Recovery','Interception'):return None
    return True
def prepare(events):
    seen=set();arr=[]
    for z in sorted(events,key=lambda e:e['index']):
        if z['period']!=2 or z['id'] in seen:continue
        seen.add(z['id'])
        e=z.copy();typ=val(e,'type','name')
        e.update(k=e['index'],t=clock(e['timestamp']),ty=typ,teamid=val(e,'team','id'),owner=val(e,'possession_team','id'),
            pt=val(e,'pass','type','name'),po=val(e,'pass','outcome','name'),st=val(e,'shot','type','name'),so=val(e,'shot','outcome','name'))
        e['R']=(typ=='Pass' and e['pt'] in DEAD) or (typ=='Shot' and e['st'] in SHR) or typ=='Referee Ball-Drop'
        e.update(start=xy(e.get('location')),end=xy(val(e,typ.lower(),'end_location')),move=movement(e))
        assert not arr or e['t']>=arr[-1]['t']
        arr.append(e)
    groups=[list(g) for _,g in itertools.groupby(arr,lambda e:(e.get('possession'),e['owner']))]
    return arr,groups
def ok(e,start,idx,end):
    return (e['t'],e['k'])>=(start,idx) and e['t']<end
def entries(arr,f,o,start,idx,end):
    if start>=end:return (None,None,None,None,'EMPTY','EMPTY',0)
    cnt=Counter();bad=set();bad1=set()
    for e in arr:
        if not ok(e,start,idx,end) or e['ty'] not in ('Pass','Carry'):continue
        team=e['teamid'];pas=e['ty']=='Pass'
        cnt['unknown']+=int(pas and e['po']=='Unknown')
        if e['move'] is False:continue
        s,t=e['start'],e['end']
        issue='UNCLASSIFIED_'+e['ty'] if e['move'] is None else 'INVALID_COORDS' if s is None or t is None else 'UNKNOWN_TEAM' if team not in (f,o) else None
        if issue:
            bad.add(issue)
            if pas and team!=o:bad1.add(issue)
            continue
        if s[0]<80<=t[0]:cnt[team]+=1
        if team==f and pas and min(s[0],t[0])>=80:cnt['Y1']+=1
    return (cnt[f]-cnt[o] if not bad else None,cnt[f] if not bad else None,cnt[o] if not bad else None,
       cnt['Y1'] if not bad1 else None,'+'.join(sorted(bad)),'+'.join(sorted(bad1)),cnt['unknown'])
def shots(arr,f,o,start,idx,end):
    x={f:[],o:[]};n=Counter();bad=set();badcount=False
    for e in arr:
        if e['ty']!='Shot' or not ok(e,start,idx,end) or e['st']=='Penalty':continue
        if e['teamid'] not in x or not e['st']:
            bad.add('SHOT_TYPE_OR_TEAM');badcount=True;continue
        v=val(e,'shot','statsbomb_xg');n[e['teamid']]+=1
        if not num(v) or not 0<=v<=1:bad.add('INVALID_XG')
        else:x[e['teamid']].append(v)
    a,c=math.fsum(x[f]),math.fsum(x[o])
    return [a-c,a,c] * int(not bad)+[None]*3*int(bool(bad))+([None,None] if badcount else [n[f],n[o]])+['+'.join(sorted(bad))]
def recover(groups,f,o,start,idx,end):
    n=tail=0;bad=set()
    for j in range(1,len(groups)):
        g=groups[j];prev=groups[j-1][0];first=g[0]
        if first['t']>=end:break
        if g[-1]['t']<start or first['owner']==o or prev['owner']==f:continue
        if first.get('possession') is not None and first.get('possession')==prev.get('possession'):continue
        hit=None;uncertain=False
        for a,e in enumerate(g):
            if e['t']>=end or e['R']:break
            if e['ty'] not in FT or e['teamid']==o:continue
            if e['ty']=='Ball Recovery' and val(e,'ball_recovery','recovery_failure') is True:continue
            if e['teamid']!=f:uncertain=True;continue
            hit=e;break
        if hit is None:
            if uncertain:bad.add('FIRST_TEAM')
            continue
        if not ok(hit,start,idx,end):continue
        if hit['start'] and hit['start'][0]<60:continue
        missing=False;confirmed=False;blocked=False;deadline=hit['t']+5000
        for e in g[a:]:
            if e['t']>=min(deadline,end):break
            if e['R']:blocked=True;break
            typ=e['ty']
            if e['teamid']==o or typ not in ('Pass','Carry','Shot'):continue
            if e['teamid']!=f:missing=True;continue
            if typ=='Pass':
                if e['move'] is None:missing=True
                elif e['move']:confirmed=True
            elif typ=='Carry':
                if not e['start'] or not e['end']:missing=True
                elif e['start']!=e['end']:confirmed=True
            elif not e['st']:missing=True
            else:confirmed=True
            if confirmed:break
        if not confirmed and not missing:
            if not blocked and deadline>end and (j==len(groups)-1 or groups[j+1][0]['t']>=end):tail+=1
            continue
        if uncertain or first['owner']!=f or prev['owner']!=o or None in (first.get('possession'),prev.get('possession')):bad.add('POSSESSION_OR_FIRST')
        elif not hit['start']:bad.add('FIRST_COORDS')
        elif not confirmed:bad.add('CONFIRMATION')
        else:n+=1
    return (None if bad else n,tail,'+'.join(sorted(bad)))
def live(arr,start,idx,end,inside=()):
    """Count half-open live intervals. Delayed stops are executed before equal-time records."""
    if start>=end:return None,'EMPTY'
    w=[e for e in arr if ok(e,start,idx,end)]
    fouls=[e for e in w if e['ty'] in FOUL]
    paired=set()
    def adv(e):return any(val(e,k,'advantage') is True for k in ('foul_committed','foul_won'))
    for e in fouls:
        if adv(e):paired.add(e['id'])
        for z in fouls:
            if z['ty']==e['ty']:continue
            if e['id'] in (z.get('related_events') or []) or z['id'] in (e.get('related_events') or []):
                if adv(e) or adv(z):paired.update([e['id'],z['id']])
    total=0;last=start;on=True;due=math.inf
    for e in w:
        t=e['t'];typ=e['ty']
        if due<=t:
            if on:total+=due-last
            on=False;due=math.inf
        if e['R']:
            if on:total+=t-last
            on=True;last=t;due=math.inf
        elif not on and typ in TOUCH:return None,'TOUCH_NO_RESTART'
        if not on:continue
        if typ=='Substitution' and e['k'] in inside:continue
        if typ=='Shot' and not e['so']:return None,'SHOT_STOP_UNKNOWN'
        delayed=(e.get('out') is True or (typ=='Pass' and e['po'] in ('Pass Offside','Out','Injury Clearance')) or
                 (typ=='Shot' and e['so'] in ('Goal','Off T','Wayward')))
        now=typ in ('Own Goal For','Own Goal Against','Offside','Injury Stoppage','Substitution','Half End') or (typ in FOUL and e['id'] not in paired)
        if delayed:
            d=e.get('duration')
            if d is None:d=0
            if not num(d) or d<0:return None,'INVALID_DURATION'
            due=min(due,t+d*1000)
        if now or due<=t:
            total+=t-last;on=False;due=math.inf
    if on:total+=min(due,end)-last
    assert 0<=total<=end-start+1e-6
    return total/1000,''
def downstream(batches,f,o,start,idx,end,stop_end):
    out={}
    for team,lab in ((f,'f'),(o,'o')):
        # Categories by person, a mixed batch contributes once to each relevant subtype.
        for sub in ('all','tactical','other'):
            sizes=[]
            for key,who,n0,t,k,why in batches:
                if who!=team or key<=stop_end or k<=idx or not start<=t<end:continue
                n=sum(1 for z in why if sub=='all' or (z=='Tactical')==(sub=='tactical'))
                if n:sizes.append(n)
            for key,value in zip(('any','batches','people'),(int(bool(sizes)),len(sizes),sum(sizes))):
                out[f'next_{lab}_{sub}_{key}']=value
    return out
def check_clock(sec):
    if not sec>780:raise ValueError('CLOCK_STOP')
def measure(ctx,f,o,t,i,H,inside,batches,last):
    arr,groups=ctx;end=min(t+900000,H)
    assert any(e['k']==i and e['t']==t and e['R'] for e in arr)
    ans=dict(obs_sec=(end-t)/1000,over90=int(end>2700000),shortened=int(end-t<900000))
    for k,a,z in [('',t,end),('_600',t,min(t+600000,H)),('_1200',t,min(t+1200000,H)),('_90',t,min(end,2700000))]+[(f'_seg{j+1}',t+j*300000,min(t+(j+1)*300000,end)) for j in range(3)]:
        ans['obs_sec'+k]=max(0,z-a)/1000
        y,ff,fo,y1,bad,bad1,u=entries(arr,f,o,a,i,z)
        ans.update({'Y'+k:y,'F_f'+k:ff,'F_o'+k:fo,'miss_Y'+k:bad})
        if not k:
            ans.update(Y1=y1,miss_Y1=bad1,pass_unknown=u)
        if k in ('','_600','_1200'):
            r,tail,err=recover(groups,f,o,a,i,z)
            ans.update({'Y2'+k:r,'pending'+k:tail,'miss_Y2'+k:err})
    ans.update(zip(('Y3','xg_f','xg_o','shots_f','shots_o','miss_Y3'),shots(arr,f,o,t,i,end)))
    ans['L'],ans['miss_L']=live(arr,t,i,end,inside)
    ans.update(downstream(batches,f,o,t,i,end,last))
    for k in ('Y','F_f','F_o'):
        if ans[k] is not None:
            assert ans[k]==sum(ans[f'{k}_seg{j}'] for j in (1,2,3) if ans[f'obs_sec_seg{j}']>0)
    return ans
