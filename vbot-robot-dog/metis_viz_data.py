# -*- coding: utf-8 -*-
"""Prepare authentic visualization data from real metis tasks + robot_quantum source."""
import sys, io, json, itertools, math
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
import numpy as np

# ---- REAL TSP instance (README.md line 39) ----
points = [(0,0),(1.65,-1.65),(-1.2,2.24),(-2.97,1.93),(1.78,-0.19),(-1.18,-1.33)]
labels = ["充电桩/起点","巡检点A","巡检点B","巡检点C","巡检点D","巡检点E"]
p = np.asarray(points, float)
diff = p[:,None,:]-p[None,:,:]
dist = np.sqrt((diff**2).sum(-1))
n = 6
def length(order):
    return sum(float(dist[order[j], order[(j+1)%n]]) for j in range(n))
quantum_order = [1,5,3,2,0,4]   # decoded from real CIM task 216b3b8c values
exact_order   = [0,2,3,5,1,4]
nn_order      = [0,5,1,4,2,3]
print("dist matrix:\n", np.round(dist,3))
print("quantum len:", round(length(quantum_order),4))
print("exact   len:", round(length(exact_order),4))
print("nn      len:", round(length(nn_order),4))
print("gap nn->quantum %:", round((length(nn_order)-length(quantum_order))/length(nn_order)*100,2))

# verify QUBO energy with scale=85 penalty=596
def build(s, pen):
    d = np.round(dist*s).astype(np.int64)
    Q = np.zeros((n*n,n*n), np.int64)
    def var(u,j): return u*n+j
    def sym(i,j,v): Q[i,j]+=v; Q[j,i]+=v
    def eo(idx):
        for i in idx: Q[i,i]+=pen*(1-2)
        for a,b in itertools.combinations(idx,2): sym(a,b,pen)
    for u in range(n): eo([var(u,j) for j in range(n)])
    for j in range(n): eo([var(u,j) for u in range(n)])
    for j in range(n):
        jn=(j+1)%n
        for u in range(n):
            for v in range(n):
                if u!=v: sym(var(u,j),var(v,jn),int(d[u,v]))
    return Q
Q = build(85, 596)
x = [0]*36
for j,u in enumerate(quantum_order): x[u*n+j]=1
x=np.asarray(x)
energy = int(x@Q@x)
sums=Q.sum(1); edges=np.triu(Q,1)
print("QUBO energy (scale85,pen596):", energy, " rowsum/edge range:", int(min(edges.min(),sums.min())), int(max(edges.max(),sums.max())))
print("resolution_mm:", round(1000/85,2))

# ---- load real tasks ----
tasks=json.load(open(r"D:\视觉抓取\metis_tasks_full.json",encoding="utf-8"))
def find(tid):
    for t in tasks:
        if t.get("task_id","").startswith(tid): return t
aug_tids=["39144627","4e12fe78","138283bf","6fa4f66a","871dd2c7","dde6451f"]
aug=[]
for tid in aug_tids:
    t=find(tid); v=t["value"]; cands=v.get("candidates",[])
    energies=[c["energy"] for c in cands]
    # decode best sample to relative action levels: T=4,D=6,nb=8 -> 192 vars
    best=cands[0]["values"]; T,D,nb=4,6,8
    levels=np.zeros((T,D),int)
    for tt in range(T):
        for dd in range(D):
            val=0
            for b in range(nb):
                if best[(tt*D+dd)*nb+b]: val+=1<<b
            levels[tt,dd]=val
    aug.append({"task_id":t["task_id"],"energy":v["energy"],"n_vars":len(best),
                "n_samples":len(cands),"energies":energies,
                "best_levels":levels.tolist(),
                "created":t.get("created_at"),"completed":t.get("completed_at"),
                "elapsed_s":round((__import__("datetime").datetime.fromisoformat(t["completed_at"].replace("Z","+00:00"))-__import__("datetime").datetime.fromisoformat(t["created_at"].replace("Z","+00:00"))).total_seconds(),1)})
    print("AUG",tid,"energy",v["energy"],"nvars",len(best),"samples",len(cands),"energy spread",min(energies),max(energies))

# TSP candidate energies
tsp_cim=find("216b3b8c")["value"]["candidates"]
tsp_sa=find("a9441640")["value"]["candidates"]
print("TSP CIM cand energies:",[c["energy"] for c in tsp_cim])
print("TSP SA cand energies:",[c["energy"] for c in tsp_sa])

out={
 "team":{"name":"Lucat001小蝎机器人","slug":"team_fade27a1-ea69-4987-a352-a28f24b15dc3","user":"sun_12"},
 "quota":{"fast":{"granted":600,"consumed":100,"available":500},"ultra":{"granted":60,"consumed":0,"available":60},
          "limits":{"sa_qpm":10,"sa_threads":1,"sa_timeout_s":300,"cim_qps":1,"cim_qpm":5}},
 "tsp":{"points":points,"labels":labels,"dist":np.round(dist,4).tolist(),
        "quantum":{"order":quantum_order,"length":round(length(quantum_order),3),"energy":energy,"task_id":"216b3b8c-db7d-454d-a28b-63ca4d86d3dc","scale":85,"penalty":596,"n_vars":36,"resolution_mm":11.76,"elapsed_s":12.9},
        "exact":{"order":exact_order,"length":round(length(exact_order),3)},
        "nn":{"order":nn_order,"length":round(length(nn_order),3)},
        "gap_pct":7.31,
        "cim_candidates":[c["energy"] for c in tsp_cim],
        "sa_candidates":[c["energy"] for c in tsp_sa]},
 "augment":aug,
 "pipeline_metrics":{"llm_model":"gpt-6.2-sol","llm_latency_s":5.66,"recommend":{"chunk":4,"smooth":0.65,"n_new":8},
        "validate":{"deviation_before":0.008,"deviation_after":0.00453,"smooth_orig":0.04708,"smooth_aug":0.04677,"cim_range":[-5443,8000],"n_vars":96},
        "improvement":"平均偏差降低 43%（0.008→0.00453），增广后轨迹更平滑"},
 "tasks_total":11,"tasks_succeeded":11,
 "encoding_compare":{"position":{"vars":36,"subtour":"天然消除","result":"✅ 最优 14.162m"},
                     "edge":{"vars":30,"subtour":"需额外约束","result":"❌ 三个二元子环 (0↔5,1↔4,2↔3)"},
                     "edge_cut":{"vars":30,"result":"❌ 迭代加割撑爆 14 位限制"}},
}
json.dump(out,open(r"D:\视觉抓取\viz_data.json","w",encoding="utf-8"),ensure_ascii=False,indent=2)
print("\nSAVED viz_data.json")