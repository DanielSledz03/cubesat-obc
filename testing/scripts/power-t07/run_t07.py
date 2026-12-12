#!/usr/bin/env python3
"""Run all seven T07 measurements, or rebuild exports from an existing suite."""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import statistics
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape

from t07_power import SCENARIOS, T07Manager

MEASUREMENTS = tuple(name for name, config in SCENARIOS.items() if not config.get("analysis_only"))


def export_suite(root: Path) -> bool:
    manifest_path = root / "T07_suite.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    planned_scenarios = manifest.get("planned_scenarios", MEASUREMENTS)
    paths = sorted(root.glob("T07.*/*/trial_*/T07_summary.json"))
    rows = []
    for path in paths:
        row = json.loads(path.read_text(encoding="utf-8"))
        row["valid_for_comparison"] = T07Manager.valid_trial(row)
        row["source"] = str(path.relative_to(root))
        rows.append(row)
    if not rows:
        raise ValueError(f"Brak podsumowań prób w {root}")
    T07Manager._write_dict_csv(root / "T07_trials.csv", rows)
    raw_output = root / "T07_samples.csv"
    with raw_output.with_suffix(".tmp").open("w", newline="", encoding="utf-8") as handle:
        writer = None
        for path, trial in zip(paths, rows):
            with path.with_name("T07_raw.csv").open(newline="", encoding="utf-8") as source:
                reader = csv.DictReader(source)
                if writer is None:
                    writer = csv.DictWriter(handle, [*(reader.fieldnames or []), "trial_status"])
                    writer.writeheader()
                for sample in reader:
                    writer.writerow({**sample, "trial_status": trial["status"]})
    raw_output.with_suffix(".tmp").replace(raw_output)
    for name in ("events", "operations", "orbits"):
        records = []
        for path, trial in zip(paths, rows):
            source = path.with_name(f"T07_{name}.csv")
            if source.is_file():
                with source.open(newline="", encoding="utf-8") as handle:
                    records.extend({**record, "scenario": trial["scenario"],
                                    "trial_status": trial["status"]} for record in csv.DictReader(handle))
        T07Manager._write_dict_csv(root / f"T07_{name}.csv", records)

    comparison = []
    for scenario in planned_scenarios:
        config = SCENARIOS[scenario]
        subset = [row for row in rows if row["scenario"] == scenario and row["valid_for_comparison"]]
        item = {"scenario": scenario, "name": config["name"], "planned": config["repeats"],
                "valid": len(subset)}
        for field in ("current_mean_mA", "power_mean_mW", "energy_J", "measured_duration_s"):
            values = [float(row[field]) for row in subset]
            item[field] = statistics.fmean(values) if values else None
            item[field + "_sd"] = statistics.stdev(values) if len(values) > 1 else None
        comparison.append(item)
    T07Manager._write_dict_csv(root / "T07_comparison.csv", comparison)
    comparison_chart(root / "T07_mean_power.svg", comparison, "power_mean_mW", "Średnia moc [mW]")
    comparison_chart(root / "T07_trial_energy.svg", comparison, "energy_J", "Energia na próbę [J]")
    return all(row["valid"] == row["planned"] for row in comparison)


def comparison_chart(path: Path, rows: list[dict], field: str, title: str) -> None:
    values = [row[field] for row in rows if row[field] is not None]
    low, high = min([0, *values]), max([0, *values])
    span = high - low or 1
    axis = 300 + 540 * (-low) / span
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="1030" height="420" '
             'viewBox="0 0 1030 420"><rect width="100%" height="100%" fill="white"/>',
             f'<text x="20" y="32" font-size="21">{escape(title)}</text>',
             f'<path d="M{axis:.2f} 50V395" stroke="gray"/>']
    for number, row in enumerate(rows):
        y = 55 + number * 48
        label = f"{row['scenario']} {row['name']} ({row['valid']}/{row['planned']})"
        parts.append(f'<text x="20" y="{y+19}">{escape(label)}</text>')
        value = row[field]
        if value is not None:
            end = axis + 540*value/span
            parts.append(f'<rect x="{min(axis,end):.2f}" y="{y}" width="{abs(end-axis):.2f}" '
                         'height="24" fill="#087e83"/>')
        value_text = f"{value:.3f}" if value is not None else "brak danych"
        parts.append(f'<text x="860" y="{y+19}">{value_text}</text>')
    parts.append("</svg>")
    path.write_text("\n".join(parts), encoding="utf-8")


def wait_ready(station, seconds: float = 65) -> None:
    required = {"ping", "arm_camera", "set_obc_power", "t07_set_profile", "t07_run_operation",
                "set_mode", "take_photo"}
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        status = station.state.snapshot()
        if not status["link"]["connected"]:
            raise RuntimeError(status["link"].get("error") or "Utracono USB")
        hb = status["heartbeat"]
        if (hb.get("time") and time.time() - hb["time"] < 6
                and status["t07"]["ina"].get("present") and status["t07"]["latest"]
                and required <= set(status["capabilities"])):
            return
        time.sleep(.5)
    raise RuntimeError("Brak świeżego heartbeat OBC, odczytów INA226 albo komend T07")


def cleanup_station(station) -> list[str]:
    errors = []
    station.t07.stop_event.clear()
    for name, args in (
        ("arm_camera", {"value": 0}),
        ("set_obc_power", {"value": 1}),
        ("set_mode", {"mode": "BENCH"}),
        ("t07_set_profile", {"value": 0}),
    ):
        try:
            if name == "t07_set_profile":
                station.t07._profile(0)
            elif name == "set_mode":
                station.t07.set_mode("BENCH")
            else:
                station.t07._send(name, **args)
        except (ValueError, RuntimeError) as exc:
            errors.append(str(exc))
    return errors


def save_manifest(root: Path, manifest: dict) -> None:
    temporary = root / "T07_suite.json.tmp"
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(root / "T07_suite.json")


def claim_port(port: str) -> None:
    def occupied() -> bool:
        return bool(shutil.which("lsof") and subprocess.run(
            ["lsof", "-t", port], capture_output=True, check=False
        ).returncode == 0)

    if not occupied():
        return
    # Hand the USB connection from the local T07 dashboard to the headless runner.
    # Never close a connection that is taking a measurement or receiving a photo.
    base = "http://127.0.0.1:8000"
    try:
        with urlopen(base + "/openapi.json", timeout=2) as response:
            title = json.load(response)["info"]["title"]
        if title == "SilesiaSat1 T07 Energy Lab":
            with urlopen(base + "/api/snapshot", timeout=2) as response:
                status = json.load(response)
            if status["link"].get("port") == port and status["link"]["connected"]:
                if (status["t07"]["active"] or status["photo"]["active"]
                        or status["relay"]["on"] or status["relay"]["armed"]):
                    raise RuntimeError("Panel T07 wykonuje operację. Poczekaj na jej zakończenie.")
                with urlopen(Request(base + "/api/disconnect", method="POST"), timeout=3) as response:
                    response.read()
                if not occupied():
                    print("Rozłączono bezczynny panel T07 na czas serii.", flush=True)
                    return
    except (URLError, TimeoutError, ValueError, KeyError):
        pass
    raise RuntimeError(f"{port} jest zajęty. Zamknij program korzystający z tego portu.")


def run_suite(port: str | None, output: Path | None, scenarios: tuple[str, ...] = MEASUREMENTS) -> int:
    import server as station

    if port is None:
        if station.list_ports is None:
            raise RuntimeError("Brak pyserial. Użyj środowiska .venv GroundStation.")
        ports = [entry.device for entry in station.list_ports.comports()
                 if entry.vid is not None and entry.device.startswith(("/dev/cu.", "COM"))]
        if len(ports) != 1:
            raise RuntimeError(f"Wskaż port ESP32 przez --port. Wykryte porty USB: {ports}")
        port = ports[0]
    claim_port(port)
    base = output or station.t07.results_root / "suites"
    root = (base / f"T07_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}").resolve()
    root.mkdir(parents=True, exist_ok=False)
    station.t07.results_root = root
    station.PHOTOS = root / "photos"
    station.PHOTOS.mkdir()
    manifest = {"status": "running", "port": port, "planned_scenarios": list(scenarios), "scenarios": {}}
    print(f"Wyniki: {root}", flush=True)
    save_manifest(root, manifest)
    connected = False
    interrupted = False
    try:
        station.controller.connect_serial(port)
        connected = True
        wait_ready(station)
        station.t07._send("ping")
        for scenario in scenarios:
            run = station.t07.start(scenario, "serial", continue_on_error=True)
            entry = {"path": str(Path(run["run_dir"]).relative_to(root)), "status": "running"}
            manifest["scenarios"][scenario] = entry
            save_manifest(root, manifest)
            print(f"{scenario} {SCENARIOS[scenario]['name']}", flush=True)
            last_progress = None
            while station.t07.worker.is_alive():
                time.sleep(1)
                with station.t07.lock:
                    progress = (station.t07.trial, station.t07.stage)
                if progress != last_progress:
                    print(f"  próba {progress[0]}: {progress[1]}", flush=True)
                    last_progress = progress
                with station.state.lock:
                    if not station.state.link["connected"]:
                        raise RuntimeError(station.state.link.get("error") or "Utracono USB")
            entry.update(status=station.t07.status, error=station.t07.error)
            save_manifest(root, manifest)
            if station.t07.error:
                print(f"  {station.t07.error}", flush=True)
                errors = cleanup_station(station)
                if errors:
                    raise RuntimeError("Nie przywrócono trybu BENCH: " + "; ".join(errors))
    except KeyboardInterrupt:
        interrupted = True
        manifest["error"] = "Przerwano z klawiatury"
    except (RuntimeError, ValueError, OSError) as exc:
        manifest["error"] = str(exc)
    finally:
        worker = station.t07.worker
        if worker and worker.is_alive():
            station.t07.stop()
            worker.join()
        for entry in manifest["scenarios"].values():
            if entry["status"] == "running":
                entry.update(status="interrupted", error=manifest.get("error"))
        if connected:
            try:
                manifest["cleanup_errors"] = cleanup_station(station)
            finally:
                station.controller.disconnect()
        complete = False
        if any(root.glob("T07.*/*/trial_*/T07_summary.json")):
            complete = export_suite(root)
        manifest["status"] = ("interrupted" if interrupted else
                              "complete" if complete and not manifest.get("error")
                              and not manifest.get("cleanup_errors") else "incomplete")
        save_manifest(root, manifest)
    print(f"Status: {manifest['status']} — {root}", flush=True)
    if manifest.get("error"):
        print(manifest["error"], file=sys.stderr)
    return 130 if interrupted else int(manifest["status"] != "complete")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="Port USB bramki ESP32, np. /dev/cu.usbserial-0001")
    parser.add_argument("--output", type=Path, help="Katalog nadrzędny nowej serii")
    parser.add_argument("--analyze", type=Path, help="Odtwórz raporty tej serii bez sprzętu")
    parser.add_argument("--scenarios", choices=MEASUREMENTS, nargs="+",
                        help="Wykonaj tylko wskazane scenariusze (domyślnie wszystkie)")
    args = parser.parse_args()
    try:
        if args.analyze:
            if not (args.analyze / "T07_suite.json").is_file():
                raise ValueError("Wskaż katalog konkretnej serii z plikiem T07_suite.json")
            return int(not export_suite(args.analyze))
        requested = set(args.scenarios or MEASUREMENTS)
        return run_suite(args.port, args.output, tuple(name for name in MEASUREMENTS if name in requested))
    except (OSError, ValueError, RuntimeError) as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
