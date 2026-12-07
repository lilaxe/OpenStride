import sys, collections as C
sys.path.insert(0,'.')
sys.path.insert(1,'scripts/plan_check')
import random, invariants as cross, app.plan.generator as g
orig=g.cap_volumes; last={}
def spy(v,c):
    out=orig(v,c); last['raw']=v; last['capped']=out; return out
g.cap_volumes=spy
rng = random.Random(11)
cat=C.Counter(); total=0; ex=[]
for _ in range(1500):
    P=cross.random_params(rng)
    try: p,race=cross.build(P)
    except Exception: continue
    raw=last.get('raw'); cp=last.get('capped'); W=p["weeks"]
    prev=None
    for i,w in enumerate(W):
        tk=w.get("target_km") or 0
        if w["phase"]!="taper" and not w.get("recovery_week") and not w.get("race_week") and not w.get("test") and tk:
            if prev is not None and tk-prev[1]>5 and tk/prev[1]>1.2:
                total+=1
                traj_prev=cp[prev[0]] if cp and prev[0]<len(cp) and cp[prev[0]] else None
                traj_now=cp[i] if cp and i<len(cp) and cp[i] else None
                struct_prev = (raw[prev[0]]-cp[prev[0]])>2 if traj_prev is not None and raw[prev[0]] else False
                short_prev = traj_prev is not None and traj_prev-prev[1]>=3   # prev week below trajectory (shortfall after placement)
                short_now = traj_now is not None and traj_now-tk>=3
                struct_now = (raw[i]-cp[i])>2 if traj_now is not None and raw[i] else False
                if short_prev and not short_now: cat["prev week shortfall (target lowered at placement), this week reaches trajectory"]+=1
                elif struct_prev and not struct_now: cat["structure cap on prev week only"]+=1
                elif traj_now and traj_prev and traj_now/traj_prev>1.2: cat["trajectory itself jumps"]+=1
                else:
                    cat["other"]+=1
                    if len(ex)<12: ex.append((i+1,prev[1],tk,traj_prev,traj_now,P["runs"],P["goal"],P["start"],P["adjust"],P["cap"]))
            prev=(i,tk)
print("jump cases",total); [print(" ",v,k) for k,v in cat.most_common()]

for e in ex: print("wk,prev,tk,traj_prev,traj_now,runs,goal,start,adj,cap",e)
