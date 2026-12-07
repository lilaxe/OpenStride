import sys
sys.path.insert(0,'.')
sys.path.insert(1,'scripts/plan_check')
import invariants as cross, app.plan.generator as g
orig=g.cap_volumes
def spy(v,c):
    out=orig(v,c)
    print("raw   ",[None if x is None else round(x) for x in v])
    print("caps  ",[None if x is None else round(x) for x in c])
    print("capped",[None if x is None else round(x) for x in out])
    return out
g.cap_volumes=spy
for P in [dict(goal='half',runs=3,weeks=10,start=45,level='intermediate',cap=None,qd=1,vdot=48,tgt=None,lr=None,prior=None,tests=False,adjust=0,start_off=0,rd=3),
          dict(goal='10k',runs=3,weeks=16,start=30,level='intermediate',cap=None,qd=0,vdot=48,tgt=None,lr=None,prior=None,tests=True,adjust=0,start_off=0,rd=3)]:
    print(P['goal'],P['weeks'],"start",P['start'])
    p,_=cross.build(P)
    print("plan target",[round(w.get("target_km") or 0) for w in p["weeks"]])
    print("phase ",[w["phase"][0]+("r" if w.get("recovery_week") else "") for w in p["weeks"]])
print("---- detail")
for P in [dict(goal='half',runs=3,weeks=10,start=45,level='intermediate',cap=None,qd=1,vdot=48,tgt=None,lr=None,prior=None,tests=False,adjust=0,start_off=0,rd=3),
          dict(goal='half',runs=5,weeks=10,start=45,level='intermediate',cap=None,qd=0,vdot=48,tgt=None,lr=None,prior=None,tests=False,adjust=0,start_off=0,rd=3)]:
    p,_=cross.build(P); print("runs",P['runs'])
    for w in p["weeks"][:6]:
        ks=[(s["kind"],round(s.get("total_km") or 0,1)) for d in w["days"] for s in d["sessions"] if s["kind"] in ("E","Q","L","T")]
        print(w["index"],"target",w["target_km"],"planned",w["planned_km"],"long",w["long_km"],ks)
