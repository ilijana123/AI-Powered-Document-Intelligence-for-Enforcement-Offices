"""Command line: generate a dataset, self-check the rules, or run the rules on a bundle.json."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .degrade import TIERS
from .evaluate import score_bundle, summarize
from .generator import SCORING_AS_OF, generate_bundle
from .rules import ParsedDoc, check_bundle


def _parsed(docs) -> list[ParsedDoc]:
    return [ParsedDoc(d["doc_id"], d["doc_type"], d["data"]) for d in docs]


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="enforcedocs")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="write PDFs (per tier) and ground truth")
    g.add_argument("--out", default="data/synthetic", type=Path)
    g.add_argument("--n", type=int, default=20, help="number of case bundles")
    g.add_argument("--seed", type=int, default=1)
    g.add_argument("--tiers", nargs="+", default=list(TIERS), choices=TIERS)
    s = sub.add_parser("selfcheck", help="run the rules on generator ground truth (no PDFs); validates rules and generator")
    s.add_argument("--n", type=int, default=500)
    s.add_argument("--seed", type=int, default=1)
    c = sub.add_parser("check", help="run the rules on a bundle.json and print findings")
    c.add_argument("bundle", type=Path)
    a = ap.parse_args(argv)

    if a.cmd == "generate":
        from .dataset import write_dataset
        print(json.dumps(write_dataset(a.out, a.n, a.seed, tuple(a.tiers)), ensure_ascii=False, indent=2))
    elif a.cmd == "selfcheck":
        results = []
        for i in range(1, a.n + 1):
            b = generate_bundle(a.seed, i)
            results.append(score_bundle(check_bundle(_parsed(b.to_dict()["documents"]), as_of=SCORING_AS_OF), b.labels))
        print(json.dumps(summarize(results), indent=2))
    else:
        bundle = json.loads(a.bundle.read_text(encoding="utf-8"))
        findings = check_bundle(_parsed(bundle["documents"]))
        print(json.dumps([f.to_dict() for f in findings], ensure_ascii=False, indent=2))
        if "labels" in bundle:
            print(json.dumps(summarize([score_bundle(findings, bundle["labels"])]), indent=2))


if __name__ == "__main__":
    main()
