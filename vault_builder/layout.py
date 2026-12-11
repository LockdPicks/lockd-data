import json, numpy as np, sys
G = json.load(open(sys.argv[1]))
N = G["nodes"]; idx = {n["id"]: i for i, n in enumerate(N)}; n = len(N)
rng = np.random.default_rng(7)
P = rng.normal(size=(n, 3)) * 60
# seed by type: concepts/hubs center, teams on a shell, players near teams
for i, x in enumerate(N):
    t = x["type"]
    r = {"hub": 10, "concept": 60, "trend": 90, "model": 50, "data": 40, "team": 200, "game": 150, "player": 260}.get(t, 120)
    v = rng.normal(size=3); P[i] = v / np.linalg.norm(v) * r
E = np.array([(idx[e["source"]], idx[e["target"]]) for e in G["links"]])
deg = np.bincount(E.ravel(), minlength=n) + 1
for it in range(700):
    D = P[:, None, :] - P[None, :, :]
    d2 = (D ** 2).sum(-1) + 25
    F = (D / d2[..., None] ** 1.5 * 9000).sum(1)
    a, b = E[:, 0], E[:, 1]
    L = P[b] - P[a]; dl = np.linalg.norm(L, axis=1, keepdims=True) + 1e-6
    rest = 45
    f = L / dl * (dl - rest) * 0.06
    np.add.at(F, a, f / deg[a, None] ** 0.3); np.add.at(F, b, -f / deg[b, None] ** 0.3)
    F -= P * 0.004
    step = 1.0 * (1 - it / 800)
    P += np.clip(F, -8, 8) * step
P -= P.mean(0)
for i, x in enumerate(N):
    x["x"], x["y"], x["z"] = [round(float(v), 1) for v in P[i]]
json.dump(G, open(sys.argv[2], "w"), separators=(",", ":"), ensure_ascii=False)
print(np.abs(P).max(0), len(open(sys.argv[2]).read()))
