import sys, collections as C, json
sys.path.insert(0,'.')
sys.path.insert(1,'scripts/plan_check')
import random
import invariants as cross
rng = random.Random(11)
from invariants import *
rows=[]; nplans=0
for _ in range(1500):
    P=cross.random_params(rng)
    try: p,race=cross.build(P)
    except Exception: continue
    nplans+=1
    prev=None; worst=None
    for i,w in enumerate(p["weeks"]):
        tk=w.get("target_km") or 0
        if w["phase"]!="taper" and not w.get("recovery_week") and not w.get("race_week") and not w.get("test") and tk:
            if prev and tk-prev>5 and tk/prev>1.2:
                rows.append((tk/prev,tk-prev,prev,tk,i+1,P))
            prev=tk
print("plans",nplans,"jump cases",len(rows),"plans with jump",len({json.dumps(r[5]) for r in rows}))
r=[x[0] for x in rows]
for th in (1.2,1.3,1.4,1.5): print(">=",th,sum(1 for x in r if x>=th),"cases", len({json.dumps(x[5]) for x in rows if x[0]>=th}),"plans")
print("max ratio",max(r),"max abs km",max(x[1] for x in rows))
print("by runs",sorted(C.Counter(x[5]["runs"] for x in rows).items()))
print("by cap",sorted(C.Counter(str(x[5]["cap"]) for x in rows).items()))
print("by adjust",sorted(C.Counter(x[5]["adjust"] for x in rows).items()))
print("by qd",sorted(C.Counter(x[5]["qd"] for x in rows).items()))
print("by goal",sorted(C.Counter(x[5]["goal"] for x in rows).items()))
print("by start",sorted(C.Counter(x[5]["start"] for x in rows).items()))
print("typical prev->tk (km) of >=1.3:")
for x in sorted(rows,key=lambda x:-x[0])[:8]: print("  %.2f"%x[0],x[2],"->",x[3],"wk",x[4],{k:x[5][k] for k in("goal","runs","cap","adjust","qd","start","prior","level")})
print("== by week index",sorted(C.Counter(x[4] for x in rows).items()))
late=[x for x in rows if x[4]>2]
print("after wk2:",len(late),"cases; >=1.3:",sum(1 for x in late if x[0]>=1.3),"; >=1.4:",sum(1 for x in late if x[0]>=1.4), "plans",len({json.dumps(x[5]) for x in late}))
print("late by start",sorted(C.Counter(x[5]["start"] for x in late).items()),"by adjust",sorted(C.Counter(x[5]["adjust"] for x in late).items()))
w12=[x for x in rows if x[4]<=2]
print("wk<=2 ratio dist",sorted(C.Counter(round(x[0],1) for x in w12).items()))
for x in sorted(late,key=lambda x:-x[0])[:8]: print("  %.2f"%x[0],x[2],"->",x[3],"wk",x[4],{k:x[5][k] for k in("goal","weeks","runs","cap","adjust","qd","start","prior","level","tests")})
print("== realistic: start>=30")
rr=[x for x in rows if x[5]["start"]>=30]
print("cases",len(rr),"plans",len({json.dumps(x[5]) for x in rr}),">=1.3:",sum(1 for x in rr if x[0]>=1.3),">=1.4:",sum(1 for x in rr if x[0]>=1.4))
print("by adjust",sorted(C.Counter(x[5]["adjust"] for x in rr).items()),"by cap",sorted(C.Counter(str(x[5]["cap"]) for x in rr).items()))
for x in sorted(rr,key=lambda x:-x[0])[:10]: print("  %.2f"%x[0],x[2],"->",x[3],"wk",x[4],{k:x[5][k] for k in("goal","weeks","runs","cap","adjust","qd","start","prior","tests")})
