"""Lay out the 3D map, add it to the vault, and make the vault merge-ready (Data Home, no .obsidian).
Usage: python3 finish.py OUT_DIR VAULT_DIR OBSIDIAN_VAULT_NAME"""
import sys, os, json, re, shutil, subprocess

OUT, V, VNAME = sys.argv[1], sys.argv[2], sys.argv[3]
HERE = os.path.dirname(os.path.abspath(__file__))

subprocess.run([sys.executable, os.path.join(HERE, "layout.py"), f"{OUT}/graph.json", f"{OUT}/graph_laid.json"], check=True)
G = json.load(open(f"{OUT}/graph_laid.json"))
for n in G["nodes"]:
    if n["note"] == "Home":
        n["note"] = "Data Home"
tpl = open(os.path.join(HERE, "map_template.html"), encoding="utf-8").read()
data = json.dumps(G, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
html = (tpl.replace("__DATA__", data).replace("__WEEK__", str(G["week"])).replace("__UPDATED__", G["updated"])
        .replace("encodeURIComponent('Lockd Data Vault')", "encodeURIComponent(" + json.dumps(VNAME) + ")"))
open(os.path.join(V, "Lockd 3D Map.html"), "w", encoding="utf-8").write(html)

shutil.rmtree(os.path.join(V, ".obsidian"), ignore_errors=True)
os.replace(os.path.join(V, "Home.md"), os.path.join(V, "Data Home.md"))
for d, _, fs in os.walk(V):
    for f in fs:
        if f.endswith(".md"):
            p = os.path.join(d, f)
            s = open(p, encoding="utf-8").read()
            t = s.replace("[[Home]]", "[[Data Home]]").replace("[[Home|", "[[Data Home|")
            if t != s:
                open(p, "w", encoding="utf-8").write(t)

# every [[link]] must point to a note
names = {os.path.splitext(f)[0] for _, _, fs in os.walk(V) for f in fs if f.endswith(".md")}
bad = set()
for d, _, fs in os.walk(V):
    for f in fs:
        if f.endswith(".md"):
            for l in re.findall(r"\[\[([^\]|#]+)", open(os.path.join(d, f), encoding="utf-8").read()):
                if l not in names:
                    bad.add(l)
if bad:
    sys.exit(f"Broken links: {sorted(bad)[:20]}")
print(f"Vault ready: {len(names)} notes, week {G['week']}, data {G['updated']}")
