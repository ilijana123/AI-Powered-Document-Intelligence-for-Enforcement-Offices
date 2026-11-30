"""Write a synthetic dataset: PDFs per degradation tier plus ground-truth JSON."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .degrade import TIERS, degrade_pdf
from .generator import Bundle, generate_bundle
from .render import render_pdf


def _seed(*parts) -> int:
    return int.from_bytes(hashlib.sha256("|".join(map(str, parts)).encode()).digest()[:8], "big")


def write_bundle(bundle: Bundle, out_dir: Path, seed: int, tiers=TIERS) -> None:
    root = out_dir / bundle.bundle_id
    root.mkdir(parents=True, exist_ok=True)
    (root / "bundle.json").write_text(json.dumps(bundle.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    clean: dict[str, bytes] = {}
    for d in bundle.docs:
        clean[d.doc_id] = clean[d.duplicate_of] if d.duplicate_of else render_pdf(d.doc_type, d.data)
    for tier in tiers:
        (root / tier).mkdir(exist_ok=True)
        done: dict[str, bytes] = {}
        for d in bundle.docs:
            if d.duplicate_of and tier == "clean":
                pdf = clean[d.duplicate_of]  # a file copy: byte-identical
            elif d.duplicate_of:
                # a re-scan of the same paper: same content, different noise, different bytes
                pdf = degrade_pdf(clean[d.doc_id], tier, _seed(seed, d.doc_id, tier, "rescan"))
            else:
                pdf = degrade_pdf(clean[d.doc_id], tier, _seed(seed, d.doc_id, tier))
            done[d.doc_id] = pdf
            (root / tier / d.filename).write_bytes(pdf)


def write_dataset(out_dir: Path, n: int, seed: int, tiers=TIERS, **gen_kw) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    n_docs = n_labeled = 0
    for i in range(1, n + 1):
        b = generate_bundle(seed, i, **gen_kw)
        write_bundle(b, out_dir, seed, tiers)
        n_docs += len(b.docs)
        n_labeled += bool(b.labels)
        for lab in b.labels:
            counts[lab["error_type"]] = counts.get(lab["error_type"], 0) + 1
    manifest = {"seed": seed, "bundles": n, "documents": n_docs, "bundles_with_errors": n_labeled,
                "tiers": list(tiers), "injected_errors": dict(sorted(counts.items()))}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest
