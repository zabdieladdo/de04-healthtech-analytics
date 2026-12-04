"""Orchestrate the frozen HealthTech baseline measurement matrix (Linux/WSL)."""
import argparse
import csv
import fcntl
import hashlib
import json
import math
import os
import statistics
import subprocess
from pathlib import Path
from datetime import datetime, timezone

from benchmark_sql import ROOT, QUERIES, DATABASES
from benchmark_restart import restart_database, snapshot, verify_configuration, psql
from benchmark_run import run_query
from benchmark_plan import capture_plan, postgres_settings


def now():
    return datetime.now(timezone.utc).isoformat()


def command(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True, timeout=60).strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    with path.open('x') as f:
        json.dump(value, f, indent=2)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())


def append(path, value):
    with path.open('a') as f:
        f.write(json.dumps(value) + '\n')
        f.flush()
        os.fsync(f.fileno())


def gate(database, manifest):
    if command('git', 'status', '--porcelain'):
        raise RuntimeError('Git working tree is not clean')
    if command('git', 'rev-parse', 'HEAD') != manifest['commit']:
        raise RuntimeError('Git commit changed')
    for name, expected in manifest['hashes'].items():
        if digest(ROOT / name) != expected:
            raise RuntimeError(f'Changed manifest: {name}')
    for name in ('source_checksums.sha256', 'baseline_queries.sha256'):
        command('sha256sum', '-c', f'evidence/{name}')
    return environment(database)


def environment(database):
    state = snapshot()
    verify_configuration(state)
    sessions = int(psql(database, """SELECT count(*) FROM pg_stat_activity
        WHERE pid <> pg_backend_pid() AND
        (backend_type IN ('client backend', 'autovacuum worker')
        OR state = 'active' OR state LIKE 'idle in transaction%');"""))
    if sessions:
        raise RuntimeError(f'Competing sessions: {sessions}')
    settings = postgres_settings(database)
    expected = {'shared_buffers':'128MB', 'work_mem':'4MB',
                'max_parallel_workers_per_gather':'2', 'jit':'on',
                'effective_cache_size':'4GB', 'max_parallel_workers':'8',
                'jit_above_cost':'100000', 'shared_preload_libraries':'',
                'statement_timeout':'5min'}
    if any(settings.get(k) != v for k,v in expected.items()):
        raise RuntimeError(f'Unexpected PostgreSQL settings: {settings}')
    return {'container':state, 'settings':settings, 'sessions':sessions,
            'postmaster':psql(database, 'SELECT pg_postmaster_start_time();'),
            'stats':command('docker','stats','--no-stream','--format','{{json .}}'),
            'timestamp':now()}


def summarize(values):
    if len(values) != 5 or any(not math.isfinite(v) or v < 0 for v in values):
        raise ValueError('Expected five valid warm timings')
    return {'warm_min_ms':min(values), 'warm_median_ms':statistics.median(values),
            'warm_max_ms':max(values)}


def scenario(root, manifest, factor, query, attempt):
    key = f'factor{factor}_{query}'
    folder = root / 'scenarios' / key / f'attempt_{attempt:03d}'
    folder.mkdir(parents=True, exist_ok=False)
    ledger = root / 'runs.jsonl'
    context = {'scenario':key, 'attempt':attempt, 'factor':factor, 'query':query}
    database = DATABASES[factor]
    try:
        pre = gate(database, manifest)
        save(folder/'preflight.json', pre)
        restart = restart_database(factor, folder/'restart')
        postmaster = restart['postgres_start_after']
        # Catalog-only checks; no clinical reads before cold invocation.
        ready = environment(database)
        if ready['postmaster'] != postmaster:
            raise RuntimeError('Unexpected postmaster change')
        save(folder/'readiness.json', ready)
        timings = []
        for label in ['cold', *[f'warm_{i:02d}' for i in range(1,6)], 'plan']:
            run_id = f'{key}/attempt_{attempt:03d}/{label}'
            target = folder/label
            if target.exists():
                raise RuntimeError(f'Existing run: {run_id}')
            event = dict(context, run_id=run_id, label=label, postmaster=postmaster)
            append(ledger, dict(event, event='started', timestamp=now()))
            try:
                if label == 'plan':
                    meta = capture_plan(query, factor, target)
                else:
                    meta = run_query(query, factor, target, f'{manifest["mode"]}:{run_id}')
                if meta['status'] != 'pass' or meta.get('cleanup_warning'):
                    raise RuntimeError('Runner failed or cleanup warning')
                if meta['git_commit'] != manifest['commit']:
                    raise RuntimeError('Runner commit mismatch')
                if label != 'plan':
                    if not meta.get('frozen_correctness'):
                        raise RuntimeError('Missing frozen correctness evidence')
                    timings.append(meta['main_select_ms'])
                append(ledger, dict(event, event='finished', timestamp=now(), metadata=meta))
            except BaseException as exc:
                path = target/'metadata.json'
                append(ledger, dict(event, event='failed', timestamp=now(), error=str(exc),
                                    metadata=safe_metadata(path)))
                raise
        post = gate(database, manifest)
        save(folder/'postflight.json', post)
        if post['postmaster'] != postmaster or post['settings'] != ready['settings']:
            raise RuntimeError('Environment changed during scenario')
        summary = dict(context, status='complete', cold_ms=timings[0],
                       **summarize(timings[1:]), warm_runs=5)
        summary['warm_target_met'] = (summary['warm_median_ms'] <= {4:2000,12:5000}[factor]) if factor != 1 else None
        summary['cold_target_met'] = timings[0] <= 10000 if factor == 12 else None
        save(folder/'summary.json', summary)
        return summary
    except BaseException as exc:
        save(folder/'failure.json', dict(context, status='incomplete', error=str(exc), timestamp=now()))
        raise



def safe_metadata(path):
    """Preserve the original failure if metadata is unreadable."""
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        return {"metadata_read_error": str(exc)}


def verify_completed(root, folder, manifest):
    """Reject incomplete or inconsistent completed attempts."""
    summary = json.loads((folder / "summary.json").read_text())

    if summary.get("status") != "complete":
        raise RuntimeError("Invalid completion status")

    if (folder / "failure.json").exists():
        raise RuntimeError("Completed attempt contains failure evidence")

    for name in (
        "preflight.json",
        "readiness.json",
        "postflight.json",
        "restart/restart.json",
    ):
        evidence = json.loads((folder / name).read_text())
        if not isinstance(evidence, dict):
            raise RuntimeError(f"Invalid evidence: {name}")

    ledger = [
        json.loads(line)
        for line in (root / "runs.jsonl").read_text().splitlines()
    ]

    labels = ["cold"] + [
        f"warm_{i:02d}" for i in range(1, 6)
    ] + ["plan"]

    timings = []

    for label in labels:
        run_id = f"{folder.parent.name}/{folder.name}/{label}"
        events = [
            event for event in ledger
            if event.get("run_id") == run_id
        ]

        if [e["event"] for e in events] != ["started", "finished"]:
            raise RuntimeError(f"Incomplete ledger: {run_id}")

        target = folder / label
        meta = json.loads((target / "metadata.json").read_text())

        if meta != events[-1].get("metadata"):
            raise RuntimeError(f"Metadata mismatch: {run_id}")

        if meta.get("status") != "pass":
            raise RuntimeError(f"Failed execution: {run_id}")

        if meta.get("git_commit") != manifest["commit"]:
            raise RuntimeError(f"Commit mismatch: {run_id}")

        if label == "plan":
            artifact = target / "plan.json"
            expected = meta["plan"]["json_sha256"]
        else:
            artifact = target / "result.csv"
            expected = meta["frozen_correctness"]["raw_sha256"]
            timings.append(meta["main_select_ms"])

        if digest(artifact) != expected:
            raise RuntimeError(f"Artifact hash mismatch: {run_id}")

    if summary["cold_ms"] != timings[0]:
        raise RuntimeError("Cold timing mismatch")

    for key, value in summarize(timings[1:]).items():
        if summary[key] != value:
            raise RuntimeError(f"Summary mismatch: {key}")

    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=['smoke','formal'], required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--retry-incomplete', action='store_true')
    parser.add_argument('--smoke-dir', type=Path)
    args = parser.parse_args()
    os.chdir(ROOT)
    root = args.output_dir.resolve()
    if args.retry_incomplete and not args.resume:
        parser.error('--retry-incomplete requires --resume')
    order = [(1,'q01')] if args.mode == 'smoke' else [(f,q) for f in (1,4,12) for q in ('q01','q02','q03','q04')]
    manifest = {'mode':args.mode, 'commit':command('git','rev-parse','HEAD'),
                'order':[list(x) for x in order], 'warm_runs':5,
                'hashes':{name:digest(ROOT/name) for name in ('evidence/source_checksums.sha256','evidence/baseline_queries.sha256','evidence/benchmark_references.json','docker-compose.yml')}}
    if args.mode == 'formal':
        if not args.smoke_dir:
            parser.error('Formal mode requires --smoke-dir')
        smoke = json.loads((args.smoke_dir/'suite_summary.json').read_text())
        if smoke['status'] != 'complete' or smoke['manifest']['mode'] != 'smoke' or smoke['manifest']['commit'] != manifest['commit'] or smoke['manifest']['hashes'] != manifest['hashes']:
            raise RuntimeError('Matching completed smoke test required')
    lock_path = ROOT / ".git" / "healthtech-benchmark.lock"
    with lock_path.open("a") as lock:
        try:
            fcntl.flock(
            lock,
            fcntl.LOCK_EX | fcntl.LOCK_NB,
        )
        except BlockingIOError as exc:
            raise RuntimeError(
                "Another benchmark suite is running"
            ) from exc
        root.mkdir(parents=True, exist_ok=args.resume)
        mp = root/'suite_manifest.json'
        if args.resume:
            if json.loads(mp.read_text()) != manifest:
                raise RuntimeError('Resume manifest mismatch')
        else:
            save(mp, manifest)
        completed = []
        for factor, query in order:
            parent = root/'scenarios'/f'factor{factor}_{query}'
            attempts = sorted(parent.glob('attempt_*'))
            done = [p for p in attempts if (p/'summary.json').exists()]
            if done:
                if len(done) != 1:
                    raise RuntimeError('Multiple completed attempts')
                completed.append(verify_completed(root, done[0], manifest))
                continue
            if attempts and not args.retry_incomplete:
                raise RuntimeError('Incomplete attempt preserved; investigate before explicit --retry-incomplete')
            number = max([int(p.name.split('_')[-1]) for p in attempts], default=0)+1
            completed.append(scenario(root, manifest, factor, query, number))
        summary = {'status':'complete','manifest':manifest,'scenarios':completed,'finished_at':now()}
        if not (root/'suite_summary.json').exists():
            save(root/'suite_summary.json', summary)
        if not (root/'scenario_summary.csv').exists():
            with (root/'scenario_summary.csv').open('x') as f:
                writer = csv.DictWriter(f, fieldnames=list(completed[0]))
                writer.writeheader()
                writer.writerows(completed)
        print(f'PASS: {len(completed)} scenarios complete ({args.mode})')


if __name__ == '__main__':
    main()
