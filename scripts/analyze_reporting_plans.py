import json
import csv
from pathlib import Path
from statistics import median

ROOT = Path(
    "dev_notes/evidence/reporting_benchmark/"
    "run_20261204T154859Z"
)

records = []

for factor_dir in sorted(ROOT.glob("*x")):
    for scenario in sorted(factor_dir.iterdir()):
        if not scenario.is_dir():
            continue

        nodes_by_run = []

        for plan_file in sorted(scenario.glob("run_*.json")):
            data = json.loads(plan_file.read_text())
            root = data[0]["Plan"]
            nodes = []

            def walk(node, depth=0):
                nodes.append({
                    "node": node.get("Node Type"),
                    "relation": node.get("Relation Name", ""),
                    "depth": depth,
                    "actual_ms": node.get("Actual Total Time", 0),
                    "estimated_rows": node.get("Plan Rows", 0),
                    "actual_rows": node.get("Actual Rows", 0),
                    "loops": node.get("Actual Loops", 0),
                    "shared_read": node.get("Shared Read Blocks", 0),
                    "shared_hit": node.get("Shared Hit Blocks", 0),
                    "temp_written": node.get("Temp Written Blocks", 0),
                })
                for child in node.get("Plans", []):
                    walk(child, depth + 1)

            walk(root)
            nodes_by_run.append(nodes)

        if not nodes_by_run:
            continue

        # Identify the most expensive individual plan node
        # in each measured execution.
        for run_number, nodes in enumerate(nodes_by_run, 1):
            worst = max(nodes, key=lambda n: n["actual_ms"])

            records.append({
                "factor": factor_dir.name,
                "scenario": scenario.name,
                "run": run_number,
                **worst,
            })

output = ROOT / "plan_analysis.csv"

if records:
    with output.open("w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(records[0].keys())
        )
        writer.writeheader()
        writer.writerows(records)

print("========== REPORTING PLAN ANALYSIS ==========")

for factor in ("1x", "4x", "12x"):
    print(f"\n========== {factor} ==========")

    selected = [r for r in records if r["factor"] == factor]

    for scenario in sorted(set(r["scenario"] for r in selected)):
        rows = [r for r in selected if r["scenario"] == scenario]

        worst = max(rows, key=lambda r: r["actual_ms"])

        print(
            f"{scenario:25} "
            f"node={worst['node']:22} "
            f"table={worst['relation'] or '-':25} "
            f"time={median(r['actual_ms'] for r in rows):.2f} ms "
            f"reads={sum(r['shared_read'] for r in rows)} "
            f"temp={sum(r['temp_written'] for r in rows)}"
        )

print(f"\nEvidence saved: {output}")
