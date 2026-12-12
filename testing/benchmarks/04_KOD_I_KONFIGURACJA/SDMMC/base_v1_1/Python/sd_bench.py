#!/usr/bin/env python3
"""900-second SDMMC/FatFs benchmark via ESP32 USB serial -> CAN -> STM32.
Run with: python sd_bench.py --port /dev/cu.usbserial-0001 [--quick]
No arbitrary memory writes from the host; STM32 only touches 0:/SDBENCH.
"""
from __future__ import annotations
import argparse
import csv
import datetime as dt
import json
import statistics
import time
from pathlib import Path
from typing import Any

PHASES = {1: "Zapis sekwencyjny", 2: "Odczyt i weryfikacja",
          3: "Male pliki", 4: "Operacje mieszane", 5: "Weryfikacja koncowa"}
FIELDS = ["wall_iso", "elapsed_s", "esp_ms", "seq", "phase", "phase_name",
          "flags", "bytes", "window_ms", "throughput_MiB_s", "ops", "max_op_ms",
          "fatfs_result", "errors", "verify_errors", "heartbeat_age_ms"]


def figure(csv_file: Path, seconds: int) -> Path:
    try:
        import matplotlib.pyplot as plt
        import pandas as pd
    except ImportError as exc:
        print("[WARN] Wykres pominiety, brak pandas/matplotlib:", exc)
        return csv_file.with_suffix(".png")
    df = pd.read_csv(csv_file)
    if df.empty:
        return csv_file.with_suffix(".png")
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10,
                         "axes.spines.top": False, "axes.spines.right": False})
    fig, ax = plt.subplots(figsize=(12.3, 5.8), constrained_layout=True)
    colors = {1: "#1e598a", 2: "#31876f", 3: "#8663aa", 4: "#b67727", 5: "#526777"}
    for stage in range(1, 6):
        t0, t1 = (stage-1)*seconds/5, stage*seconds/5
        ax.axvspan(t0/60, t1/60, color=colors[stage], alpha=.055)
        block = df[df.phase == stage]
        if not block.empty:
            ax.plot(block.elapsed_s / 60, block.throughput_MiB_s,
                    color=colors[stage], lw=1.4, label=PHASES[stage])
    ax.set(xlim=(0,seconds/60), xlabel="Czas eksperymentu [min]",
           ylabel="Szybkość operacji na danych [MiB/s]",
           title="Wydajność zapisu i odczytu microSD przez SDMMC")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", color="#ccd5dc", alpha=.48, linewidth=.65)
    ax.legend(loc="upper center", bbox_to_anchor=(.5, -.19), ncol=3,
              frameon=False, fontsize=9)
    out = csv_file.with_name("wykres_SDMMC_15min.png")
    fig.savefig(out, dpi=300, bbox_inches="tight", facecolor="white")
    fig.savefig(out.with_suffix(".svg"), bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out


def summary(rows: list[dict[str, Any]], seconds: int) -> dict[str, Any]:
    info: dict[str, Any] = {"duration_requested_s": seconds, "samples": len(rows)}
    if not rows:
        return info
    info["total_bytes_in_samples"] = sum(r["bytes"] for r in rows)
    info["total_MiB_in_samples"] = round(info["total_bytes_in_samples"] / 1048576, 3)
    info["final_error_count"] = rows[-1]["errors"]
    info["final_verify_error_count"] = rows[-1]["verify_errors"]
    info["max_reported_op_ms"] = max(r["max_op_ms"] for r in rows)
    info["max_heartbeat_age_ms"] = max((r["heartbeat_age_ms"] for r in rows), default=-1)
    info["phases"] = {}
    for stage in range(1, 6):
        subset = [r for r in rows if r["phase"] == stage]
        if not subset:
            continue
        # Skip first two phase samples (may cover preceding phase).
        stable = subset[2:] if len(subset) >= 5 else subset
        info["phases"][PHASES[stage]] = {
            "samples": len(subset),
            "mean_MiB_s": round(statistics.mean(x["throughput_MiB_s"] for x in stable), 4),
            "max_MiB_s": round(max(x["throughput_MiB_s"] for x in stable), 4),
            "mean_ops_s": round(statistics.mean(x["ops"] for x in stable), 2),
            "max_op_latency_ms": max(x["max_op_ms"] for x in subset),
        }
    info["caveats"] = [
        "Przepustowosc aplikacyjna FatFs, nie surowa przepustowosc magistrali SDMMC.",
        "Odczyt obejmuje porownywanie danych w RAM; male pliki obejmuja metadane i otwieranie.",
        "max_op_ms to maksimum operacji w 1-sekundowym oknie; nie percentyl pojedynczych operacji.",
        "Wykres nie jest dowodem braku utraty CAN; pokazuje odebrane raporty i wiek HEARTBEAT.",
    ]
    return info


def run(args: argparse.Namespace) -> int:
    try:
        import serial
    except ImportError:
        print("Zainstaluj zaleznosci: pip install -r requirements.txt")
        return 2
    seconds = 60 if args.quick else 900
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    folder = Path(args.output) / stamp
    folder.mkdir(parents=True, exist_ok=True)
    csv_path = folder / "samples.csv"
    event_path = folder / "events.txt"
    run_id = int(time.time()) & 0xFFFF
    rows: list[dict[str, Any]] = []
    events: list[str] = []
    done = False
    started = False
    stopped = False
    end_reason = "unknown"
    print(f"Port: {args.port} | Czas: {seconds} s | Run ID: {run_id}")
    with serial.Serial(args.port, 115200, timeout=0.25) as ser, \
            csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        ser.reset_input_buffer()
        def send(command: str) -> None:
            ser.write((command + "\n").encode("ascii"))
            ser.flush()
        def read() -> str:
            b = ser.readline()
            return b.decode("ascii", errors="replace").strip() if b else ""
        try:
            send("PING")
            limit = time.monotonic() + 5.0
            while time.monotonic() < limit:
                if read() == "PONG":
                    break
            else:
                raise RuntimeError("ESP32 nie odpowiada na PING (port lub firmware)")
            print("ESP32: PONG")
            send(f"SDSTART,{seconds},{run_id}")
            ack_deadline = time.monotonic() + 18.0
            while time.monotonic() < ack_deadline:
                line = read()
                if not line:
                    continue
                if line.startswith("SDACK,"):
                    try:
                        _, cmd, status, phase, rid, duration = line.split(",")
                        if int(cmd) != 1 or int(rid) != run_id:
                            continue
                        if int(status) != 0:
                            reason = (f", FRESULT={int(status)&0x3F}" if int(status)&0x40 else "")
                            raise RuntimeError(f"STM32 odrzucil START: status={status}{reason}, phase={phase}")
                        started = True
                        break
                    except ValueError:
                        continue
                if line.startswith(("ERROR,", "SEND_ERROR,", "COMMAND_ERROR")):
                    print("[ESP32]", line)
                    events.append(line)
            if not started:
                raise RuntimeError("Brak SDACK START; sprawdz CAN i pliki firmware")
            began = time.monotonic()
            laststat = began
            print("START potwierdzony. Trwa eksperyment...")
            last_phase = 0
            with event_path.open("w", encoding="utf-8") as ev:
                while True:
                    line = read()
                    now = time.monotonic()
                    if line.startswith("SDSTAT,"):
                        parts = line.split(",")
                        if len(parts) != 13:
                            ev.write("MALFORMED " + line + "\n")
                            continue
                        try:
                            vals = [int(x) for x in parts[1:]]
                        except ValueError:
                            ev.write("BAD_VALUE " + line + "\n")
                            continue
                        esp_ms, seq, phase, flags, nbytes, windowms, ops, maxms, fr, errors, verify, hb = vals
                        r: dict[str, Any] = {
                            "wall_iso": dt.datetime.now().isoformat(timespec="seconds"),
                            "elapsed_s": round(now-began, 2),
                            "esp_ms": esp_ms, "seq": seq, "phase": phase,
                            "phase_name": PHASES.get(phase, "UNKNOWN"),
                            "flags": flags, "bytes": nbytes, "window_ms": windowms,
                            "throughput_MiB_s": round(nbytes*1000.0/max(1,windowms)/1048576.0, 6),
                            "ops": ops, "max_op_ms": maxms, "fatfs_result": fr,
                            "errors": errors, "verify_errors": verify,
                            "heartbeat_age_ms": hb,
                        }
                        writer.writerow(r); f.flush(); rows.append(r)
                        laststat = now
                        if phase != last_phase:
                            print(f"[{r['elapsed_s']:6.1f}s] Faza {phase}: {PHASES.get(phase, '?')}")
                            last_phase = phase
                        if len(rows)%10 == 0:
                            print(f"  {r['elapsed_s']:6.1f}s | {r['throughput_MiB_s']:.3f} MiB/s | "
                                  f"max op {maxms} ms | blad FS {fr} | verify {verify} | HB {hb} ms")
                        if flags & 4:
                            raise RuntimeError(f"Blad testu FatFs (FRESULT={fr}, errors={errors})")
                        if flags & 2:
                            done = True
                            end_reason = "finished"
                            print("OBC: test zakonczony")
                            break
                    elif line.startswith(("SDACK,", "EVENT,", "SEND_ERROR,", "ERROR,")):
                        ev.write(f"{now-began:.2f}: {line}\n"); ev.flush()
                        if line.startswith(("SEND_ERROR,", "ERROR,")):
                            print("[WARN]", line)
                    if now-laststat > 10:
                        raise RuntimeError("Brak pomiarow SDSTAT od ponad 10 s")
                    if now-began > seconds + 35:
                        raise RuntimeError("Nie otrzymano sygnalu konca testu")
        except KeyboardInterrupt:
            end_reason = "interrupted"
            print("Przerwano Ctrl+C. Wysylam SDSTOP.")
        except Exception as exc:
            end_reason = str(exc)
            print("[ERROR]", exc)
        finally:
            if started and not done:
                try:
                    send("SDSTOP")
                    stopped=True
                    time.sleep(0.3)
                except Exception:
                    pass
    result = summary(rows, seconds)
    result.update({"run_id":run_id,"started":started,"complete":done,
                   "stop_command_sent":stopped,"end_reason":end_reason})
    (folder/"podsumowanie.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if rows:
        try:
            chart = figure(csv_path, seconds)
            print("Wykres:", chart)
        except Exception as exc:
            print("[WARN] Blad wykresu:", exc)
    print("Wyniki:", folder)
    return 0 if done and rows and rows[-1]["errors"]==0 and rows[-1]["verify_errors"]==0 else 1


def main() -> int:
    p = argparse.ArgumentParser(description="SilesiaSat1 OBC SDMMC/FatFs benchmark")
    p.add_argument("--port", required=True, help="np. /dev/cu.usbserial-0001")
    p.add_argument("--quick", action="store_true", help="60 sekund zamiast 900")
    p.add_argument("--output", default="wyniki_SDMMC", help="Katalog wynikow")
    return run(p.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
