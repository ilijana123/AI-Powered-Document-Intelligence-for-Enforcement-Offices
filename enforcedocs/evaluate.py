"""Score rule findings against injected-error labels (reused in Phase 3 for end-to-end runs)."""
from __future__ import annotations

from collections import defaultdict

from .rules import Finding


def score_bundle(findings: list[Finding], labels: list[dict]) -> dict:
    """A label is detected when some finding has an expected rule id and names the labelled document.
    Findings not attributable to any label are false positives (all findings, on a clean bundle),
    except severity "info", which is context for the reviewer."""
    matched: set[int] = set()
    per_label = []
    for lab in labels:
        hits = [i for i, f in enumerate(findings) if f.rule_id in lab["expected_rules"] and lab["doc_id"] in f.doc_ids]
        matched.update(hits)
        per_label.append({"label_id": lab["label_id"], "error_type": lab["error_type"], "detected": bool(hits)})
    return {"labels": per_label, "false_positives": [f for i, f in enumerate(findings) if i not in matched and f.severity != "info"]}


def summarize(results: list[dict]) -> dict:
    by_type = defaultdict(lambda: [0, 0])
    fp = 0
    for r in results:
        fp += len(r["false_positives"])
        for lab in r["labels"]:
            by_type[lab["error_type"]][1] += 1
            by_type[lab["error_type"]][0] += lab["detected"]
    tp = sum(d for d, _ in by_type.values())
    total = sum(t for _, t in by_type.values())
    return {"labels": total, "detected": tp, "recall": tp / total if total else None, "false_positives": fp,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall_by_type": {k: {"detected": d, "total": t} for k, (d, t) in sorted(by_type.items())}}
