"""How much of the tablet/phone error is order: pairs of texts the frame has one above the other (by > 20 px) that the
canvas has the other way round."""
import json, pathlib, sys

base = pathlib.Path(sys.argv[1])
s = json.load(open(base / "summary.json"))
print(f"{'#':>3} {'form':16} {'desk':>6} {'tab':>7} {'off16':>6} {'inv':>5} {'mob':>7} {'off16':>6} {'inv':>5} {'miss':>4}  check")
tot = {"tab": [0, 0, 0], "mob": [0, 0, 0]}
for n, rec in sorted(s.items(), key=lambda kv: int(kv[0])):
    if "error" in rec:
        print(n, rec["error"]); continue
    row = [f"{int(n):>3} {rec['form']:16} {((rec['desk']['score'] or {}).get('mean') or 0):>6}"]
    for k in ("tab", "mob"):
        d = [r for r in json.load(open(base / f"{int(n):02d}.{k}.json")) if not r.get("missing")]
        inv = 0
        for i, a in enumerate(d):
            for b in d[i + 1:]:
                fa, fb = a["fbox"][1], b["fbox"][1]
                sa, sb = a["sbox"][1], b["sbox"][1]
                if (fa - fb > 20 and sb - sa > 20) or (fb - fa > 20 and sa - sb > 20):
                    inv += 1
        sc = rec[k]["score"] or {}
        row.append(f"{sc.get('mean', 0):>7} {rec[k]['off16']:>3}/{len(d):<3} {inv:>5}")
        tot[k][0] += rec[k]["off16"]; tot[k][1] += len(d); tot[k][2] += inv > 0
    row.append(f"{rec['mob']['missing']:>4}  {rec['check']}")
    print(" ".join(row))
for k, (off, n, screens) in tot.items():
    print(k, f"texts off >16px: {off}/{n}", f"screens with order flips: {screens}")
