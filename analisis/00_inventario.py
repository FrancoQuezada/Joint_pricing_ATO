"""Inventario de una campaña: corridas esperadas frente a encontradas.

Solo lectura sobre la raíz de datos de la campaña.
Uso:    python3 analisis/00_inventario.py --campana c1|c2|piloto
Salida: <carpeta de la campaña>/out/00_inventario.csv y 00_inventario.json
"""

import csv
import gzip
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "campaign"))
from common import METHODS, OOS, REFERENCES  # noqa: E402
sys.path.insert(0, str(ROOT / "analisis"))
from campanas import argumentos  # noqa: E402


def load(path):
    return json.loads(path.read_text()) if path.exists() else None


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M:%S") if ts else None


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    index = json.loads((PROD / "index.json").read_text())["payload"]
    rows = []
    for item in index:
        d = PROD / "instances" / item["id"]
        cfg = json.loads((d / "config.json").read_text())["payload"]
        log = (d / "run.log").read_text()
        is_files = {p.name.removesuffix(".json.gz") for p in (d / "is").glob("*.json.gz")}
        oos_files = sorted((d / "oos").glob("*.json.gz")) if (d / "oos").exists() else []
        caps_found = sorted(int(p.name.removesuffix(".json.gz").rsplit("-", 1)[1]) for p in oos_files)
        policies_oos = set()
        for p in oos_files:
            payload = json.load(gzip.open(p))["payload"]
            policies_oos |= set(payload["policies"])
        st = {ph: load(d / "state" / f"{ph}-all.json") or {"status": "pending"}
              for ph in ("is", "validation", "oos")}
        launcher = load(d / "state" / "launcher-all-all.json") or {}
        stops = dict(re.findall(r"^  IS (\S+): (.+?) \([\d.]+s\)", log, re.M))
        rows.append({
            "id": item["id"], "case": item["case"], "system": cfg["system"], "replica": cfg["replica"],
            "panels": "+".join(item["panels"]), "caps_expected": "+".join(map(str, cfg["online_caps"])),
            "caps_found": "+".join(map(str, caps_found)),
            "launches": len(re.findall(r"^\d+\.\d+ \S+$", log, re.M)),
            "returncode": launcher.get("returncode"),
            "is_status": st["is"]["status"], "validation_status": st["validation"]["status"],
            "oos_status": st["oos"]["status"],
            "is_records": len(is_files), "is_missing": ";".join(m for m in METHODS if m not in is_files),
            "oos_policies": len(policies_oos),
            "oos_expected": len([m for m in METHODS if m not in REFERENCES]),
            "time_limit_stops": ";".join(m for m, s in stops.items() if "time limit" in s),
            "started_utc": iso(launcher.get("started")), "finished_utc": iso(launcher.get("finished")),
            "wall_hours": round((launcher["finished"] - launcher["started"]) / 3600, 3) if launcher else None,
            "peak_rss_mib": max((s.get("peak_rss_kib") or 0) for s in st.values()) / 1024,
            "error": (st["is"].get("error") or "")[:80],
        })
    with open(OUT / "00_inventario.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    n_caps_expected = sum(len(r["caps_expected"].split("+")) for r in rows)
    n_caps_found = sum(len(r["caps_found"].split("+")) for r in rows if r["caps_found"])
    summary = {
        "instances_expected": 200, "instances_found": len(rows),
        "duplicate_ids": [k for k, v in Counter(r["id"] for r in rows).items() if v > 1],
        "launches_per_instance": dict(Counter(r["launches"] for r in rows)),
        "returncodes": dict(Counter(str(r["returncode"]) for r in rows)),
        "status": {ph: dict(Counter(r[f"{ph}_status"] for r in rows)) for ph in ("is", "validation", "oos")},
        "is_records_expected": 200 * len(METHODS), "is_records_found": sum(r["is_records"] for r in rows),
        "oos_files_expected": n_caps_expected, "oos_files_found": n_caps_found,
        "oos_policy_rows_expected": sum(len(r["caps_expected"].split("+")) * r["oos_expected"] for r in rows),
        "errors": dict(Counter(r["error"] for r in rows if r["error"])),
        "campaign_window_utc": [min(r["started_utc"] for r in rows if r["started_utc"]),
                                max(r["finished_utc"] for r in rows if r["finished_utc"])],
        "peak_rss_mib": {"max": max(r["peak_rss_mib"] for r in rows),
                         "median": sorted(r["peak_rss_mib"] for r in rows)[len(rows) // 2]},
        "wall_hours_per_instance": {"max": max(r["wall_hours"] for r in rows if r["wall_hours"] is not None),
                                    "sum": round(sum(r["wall_hours"] for r in rows if r["wall_hours"]), 1)},
    }
    C.escribir_json("00_inventario.json", summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    C = argumentos(__doc__.splitlines()[0])
    PROD, OUT = C.raiz, C.out
    main()
