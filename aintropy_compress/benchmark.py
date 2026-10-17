"""Apply the decision to the Video-MME sample and write the rollup."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from aintropy_compress.decide import decide, net_usd_of, project, select_fleet
from aintropy_compress.probe import probe_file

DATASET = Path("data") / "video-mme-sample10"


def _duration_buckets(root: Path) -> dict[str, str]:
    qa = root / "qa" / "test.jsonl"
    buckets: dict[str, str] = {}
    if not qa.exists():
        return buckets
    with qa.open() as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            buckets.setdefault(row["video_id"], row["duration"])
    return buckets


def _sum(rows: list[dict[str, object]], key: str) -> float:
    return float(sum(float(row[key]) for row in rows))


def _scenarios(rows: list[dict[str, object]]) -> dict[str, dict[str, float | None]]:
    """The same actions under three invoices. The decision uses the first."""
    plans = {
        "retain_and_egress": (1, 1.0, 0.09),
        "retain_in_region": (1, 1.0, 0.0),
        "one_shot_free": (1, 0.0, 0.0),
    }
    out: dict[str, dict[str, float | None]] = {}
    for name, (reads, months, egress) in plans.items():
        net = 0.0
        cost = 0.0
        for row in rows:
            if row["action"] == "keep":
                continue
            row_net = net_usd_of(
                float(row["source_bytes"]),
                float(row["proxy_bytes"]),
                float(row["encode_s"]),
                reads,
                months,
                egress,
            )
            net += row_net
            cost += float(row["cost_usd"])
        out[name] = {"net_usd": net, "cost_usd": cost, "roi": (net / cost) if cost > 0 else None}
    return out


def run_benchmark(root: str | Path | None = None, out: str | Path | None = None) -> dict[str, object]:
    base = Path(root) if root is not None else DATASET
    dest = Path(out) if out is not None else Path("results")
    videos = sorted((base / "videos").glob("*.mp4"))
    if not videos:
        raise FileNotFoundError(f"no videos in {base / 'videos'}")
    buckets = _duration_buckets(base)
    scored: list[tuple[dict[str, object], dict[str, object]]] = []
    for path in videos:
        meta = probe_file(path)
        scored.append((meta, decide(meta)))
    fleet = select_fleet([choice for _, choice in scored])
    rows: list[dict[str, object]] = []
    for meta, choice in scored:
        row = project(meta, choice, fleet)
        row["video_best"] = choice["action"]
        row["duration_bucket"] = buckets.get(str(meta["video_id"]))
        row["codec"] = meta["codec"]
        row["pix_fmt"] = meta["pix_fmt"]
        row["width"] = meta["width"]
        row["height"] = meta["height"]
        row["fps"] = meta["fps"]
        row["video_kbps"] = meta["video_kbps"]
        row["duration_s"] = meta["duration_s"]
        row.pop("grid", None)
        rows.append(row)

    by_action = Counter(str(row["action"]) for row in rows)
    converted = [row for row in rows if row["action"] != "keep"]
    source_bytes = _sum(rows, "source_bytes")
    kept_bytes = _sum(rows, "proxy_bytes")
    cost = _sum(converted, "cost_usd") if converted else 0.0
    net = _sum(converted, "net_usd") if converted else 0.0
    encode_s = _sum(converted, "encode_s") if converted else 0.0

    by_bucket: dict[str, dict[str, object]] = {}
    for bucket in ("short", "medium", "long"):
        group = [row for row in rows if row["duration_bucket"] == bucket]
        if not group:
            continue
        actions = Counter(str(row["action"]) for row in group)
        by_bucket[bucket] = {
            "videos": len(group),
            "source_bytes": _sum(group, "source_bytes"),
            "kept_bytes": _sum(group, "proxy_bytes"),
            "actions": dict(actions),
        }

    summary = {
        "videos": len(rows),
        "actions": dict(by_action),
        "source_bytes": source_bytes,
        "output_bytes": kept_bytes,
        "saved_bytes": source_bytes - kept_bytes,
        "encode_s": encode_s,
        "cost_usd": cost,
        "net_usd": net,
        "roi": (net / cost) if cost > 0 else None,
        "tokens": _sum(rows, "tokens"),
        "by_bucket": by_bucket,
        "selected_format": fleet,
        "worth_lossy_compression": any(action not in {"keep", "remux_drop_audio"} for action in by_action),
        "scenarios": _scenarios(rows),
    }
    dest.mkdir(parents=True, exist_ok=True)
    payload = {"summary": summary, "videos": rows}
    (dest / "compress_benchmark.json").write_text(json.dumps(payload, indent=2))
    with (dest / "compress_decisions.jsonl").open("w") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")
    print(
        f"videos {summary['videos']}  "
        f"actions {summary['actions']}  "
        f"saved_gb {summary['saved_bytes'] / 1e9:.3f}  "
        f"encode_min {summary['encode_s'] / 60:.2f}  "
        f"cost_usd {summary['cost_usd']:.4f}  "
        f"net_usd {summary['net_usd']:.4f}  "
        f"roi {summary['roi']}"
    )
    return summary
