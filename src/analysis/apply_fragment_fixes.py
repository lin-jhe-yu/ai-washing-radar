"""Replace the 22 cut sentences by their full versions and apply the 6 label changes agreed after reading them.
Usage (from repo root): python src/analysis/apply_fragment_fixes.py   (safe to run twice)
"""
import pandas as pd

LAB = "docs/labels/labels_lawrence.csv"
CHANGES = {27: "risk", 57: "risk", 144: "risk", 94: "concrete", 220: "concrete", 180: "not_ai"}
EXTRA = {94: "generic_capability", 220: "financial_link(proposed)"}

L = pd.read_csv(LAB, dtype=str).fillna("")
L["id"] = L["id"].astype(int)
F = pd.read_csv("docs/labels/fragment_review_22.csv", dtype=str).fillna("")
F["id"] = F["id"].astype(int)
assert len(F) == 22, f"expected 22 fragments, found {len(F)}"
log = []
for r in F.itertuples():
    m = L.id == r.id
    assert m.sum() == 1, r.id
    notes = L.loc[m, "notes"].iloc[0]
    if "fragment_completed" in notes:
        continue                                           # already applied
    old_label = L.loc[m, "label"].iloc[0]
    assert L.loc[m, "sentence"].iloc[0] == r.old_sentence, f"sentence of id {r.id} changed since the review file was made"
    L.loc[m, "sentence"] = r.new_sentence
    parts = [notes, "fragment_completed"] if notes else ["fragment_completed"]
    if r.id in CHANGES and CHANGES[r.id] != old_label:
        L.loc[m, "label"] = CHANGES[r.id]
        parts.append(f"revised after full sentence; prior={old_label}")
        log.append((r.id, old_label, CHANGES[r.id]))
    if r.id in EXTRA and EXTRA[r.id] not in "; ".join(parts):
        parts.append(EXTRA[r.id])
    L.loc[m, "notes"] = "; ".join(p for p in parts if p)
L.to_csv(LAB, index=False)

adj = pd.read_csv("docs/labels/adjudications.csv", dtype=str).fillna("")
have = set(adj[adj["round"] == "fragment_completed"].id)
rows = [dict(round="fragment_completed", id=str(i), human_label=new, claude_label=new, other_ai_label="", blind_label_if_any=old)
        for i, old, new in log if str(i) not in have]
if rows:
    adj = pd.concat([adj, pd.DataFrame(rows)], ignore_index=True)
    adj.to_csv("docs/labels/adjudications.csv", index=False)
print("label changes applied now:", log)
print("labels:", L.label.value_counts().to_dict())
print("by section:\n", pd.crosstab(L.section, L.label).to_string())
print("rows with fragment_completed:", int(L.notes.str.contains("fragment_completed").sum()))
