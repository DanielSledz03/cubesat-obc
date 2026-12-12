#!/usr/bin/env python3
"""SilesiaSat1: sterowany benchmark CAN 1 Mbit/s (STM32 -> ESP32 -> macOS).

Uruchomienie:
  python can_bench.py --port /dev/cu.usbserial-XXXX
  python can_bench.py --port /dev/cu.usbserial-XXXX --quick
  python can_bench.py --plot-only results/20261121_123000/samples.csv

15-min profil z fazami: idle, narastanie obciazenia, max 120 s,
recovery, 6 impulsow 10s MAX/10s idle, pomiar sredni, idle.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

MAX_RATE = 0xFFFFFFFF

# Po 'SAMPLE,' wystepuje dokladnie 20 pol ponizej.
SAMPLE_COLUMNS = [
    "esp_ms", "phase", "rate", "fps", "total", "missing", "bad", "order",
    "resets", "rxmiss", "overrun", "buserr", "rxerr", "txerr",
    "hb_age_ms", "hb_gap_ms", "hb_max_gap_ms", "hb_count", "hello_count", "can_state",
]
CSV_COLUMNS = ["utc", "t_s", "planned_phase", "phase_name", "target_fps", "phase_match"] + SAMPLE_COLUMNS


@dataclass(frozen=True)
class Phase:
    id: int
    name: str
    rate: int
    seconds: int

    @property
    def rate_label(self) -> str:
        return "MAX" if self.rate == MAX_RATE else str(self.rate)


def test_plan(quick: bool = False) -> list[Phase]:
    if quick:
        return [
            Phase(1, "Spoczynek", 0, 5),
            Phase(2, "500 fps", 500, 5),
            Phase(3, "2000 fps", 2000, 5),
            Phase(4, "MAX", MAX_RATE, 10),
            Phase(5, "Regeneracja", 0, 5),
        ]
    p = [
        Phase(1, "Spoczynek / bazowy HB", 0, 60),
        Phase(2, "500 fps", 500, 60),
        Phase(3, "2000 fps", 2000, 90),
        Phase(4, "5000 fps", 5000, 120),
        Phase(5, "8000 fps", 8000, 120),
        Phase(6, "MAX - dlugotrwale", MAX_RATE, 120),
        Phase(7, "Regeneracja 1", 0, 60),
    ]
    for burst in range(1, 7):
        p.append(Phase(len(p) + 1, f"Impuls MAX {burst}/6", MAX_RATE, 10))
        p.append(Phase(len(p) + 1, f"Przerwa {burst}/6", 0, 10))
    p.extend([
        Phase(len(p) + 1, "3000 fps po impulsach", 3000, 90),
        Phase(len(p) + 2, "Regeneracja koncowa", 0, 60),
    ])
    assert sum(x.seconds for x in p) == 900
    return p


class SerialLink:
    def __init__(self, port: str, baud: int):
        try:
            import serial  # type: ignore
        except ImportError as exc:
            raise RuntimeError("Brak pyserial: pip install -r requirements.txt") from exc
        self.ser = serial.Serial(port, baud, timeout=0.20)
        self.record_sample: Callable[[dict[str, Any]], None] | None = None
        self.record_event: Callable[[str], None] | None = None
        self.last_sample_at = time.monotonic()
        self.last_sample: dict[str, Any] | None = None
        self.last_ack_at: float | None = None
        self.last_ack_phase: int | None = None
        self.last_ack_rate: int | None = None
        self.remote_timeout_event = False

    def close(self):
        self.ser.close()

    def send(self, command: str):
        self.ser.write((command + "\n").encode("ascii"))
        self.ser.flush()

    def poll(self) -> str:
        raw = self.ser.readline()
        if not raw:
            return ""
        line = raw.decode("ascii", errors="replace").strip()
        if line.startswith("SAMPLE,"):
            cells = line.split(",")[1:]
            if len(cells) == len(SAMPLE_COLUMNS):
                try:
                    sample = {
                        column: (float(cell) if column == "fps" else int(cell))
                        for column, cell in zip(SAMPLE_COLUMNS, cells)
                    }
                    self.last_sample_at = time.monotonic()
                    self.last_sample = sample
                    if self.record_sample:
                        self.record_sample(sample)
                except ValueError:
                    print(f"[WARN] Bledny pomiar: {line}")
            else:
                print(f"[WARN] Niezgodny format SAMPLE ({len(cells)} pol): {line}")
        elif line.startswith("ACK,"):
            parts = line.split(",")
            if len(parts) == 3:
                try:
                    self.last_ack_phase = int(parts[1])
                    self.last_ack_rate = int(parts[2])
                    self.last_ack_at = time.monotonic()
                except ValueError:
                    pass
            if self.record_event:
                self.record_event("CAN_" + line)
        elif line.startswith("EVENT,"):
            print(f"[EVENT] {line}")
            if line == "EVENT,OBC_COMMAND_TIMEOUT":
                self.remote_timeout_event = True
            if self.record_event:
                self.record_event(line)
        elif line.startswith("SEND_ERROR,") or line.startswith("ERROR,"):
            print(f"[ESP32] {line}")
            if self.record_event:
                self.record_event(line)
        return line

    def wait_line(self, is_expected: Callable[[str], bool], timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            line = self.poll()
            if line and is_expected(line):
                return True
        return False

    def command(self, cmd: str, expected: str, attempts: int = 3, timeout: float = 3.0):
        for attempt in range(1, attempts + 1):
            self.send(cmd)
            if self.wait_line(lambda x: x == expected, timeout):
                return
            print(f"[WARN] Brak '{expected}', proba {attempt}/{attempts}")
        raise RuntimeError(f"Nie otrzymano potwierdzenia dla {cmd}")


def analyze(csv_path: Path, phases: list[Phase] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    with csv_path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise ValueError("Plik CSV jest pusty; nie mozna stworzyc wykresu")
    for row in rows:
        for col in SAMPLE_COLUMNS:
            row[col] = float(row[col]) if col == "fps" else int(row[col])
        row["t_s"] = float(row["t_s"])
        row["planned_phase"] = int(row["planned_phase"])
        row["phase_match"] = int(row["phase_match"])
        row["target_fps"] = int(row["target_fps"])

    grouped: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(row["planned_phase"], []).append(row)

    result_phases = []
    for phase_id, group in grouped.items():
        # Pomijamy pierwsze 2 s fazy z pomiaru sredniej, by uniknac przejsc.
        start_t = group[0]["t_s"]
        stable = [r for r in group if r["t_s"] - start_t >= 2.0 and r["phase_match"]]
        values = [r["fps"] for r in stable]
        if not values:
            values = [r["fps"] for r in group if r["phase_match"]]
        result_phases.append({
            "phase_id": phase_id,
            "phase_name": group[0]["phase_name"],
            "target_fps": "MAX" if group[0]["target_fps"] == MAX_RATE else group[0]["target_fps"],
            "samples": len(group),
            "mean_fps": round(statistics.mean(values), 1) if values else None,
            "max_fps": round(max(values), 1) if values else None,
            "max_hb_age_ms": max((r["hb_age_ms"] for r in group), default=-1),
            "max_observed_hb_gap_ms": max((r["hb_gap_ms"] for r in group), default=-1),
        })

    last = rows[-1]
    first = rows[0]
    summary = {
        "samples": len(rows),
        "observed_duration_s": round(last["t_s"] - first["t_s"], 2),
        "last_total_frames": last["total"],
        "observed_frames_delta": max(0, last["total"] - first["total"]),
        "payload_MB_observed": round(max(0, last["total"] - first["total"]) * 8 / 1_000_000, 3),
        "missing_delta": max(0, last["missing"] - first["missing"]),
        "bad_delta": max(0, last["bad"] - first["bad"]),
        "out_of_order_delta": max(0, last["order"] - first["order"]),
        "seq_reset_suspicions_delta": max(0, last["resets"] - first["resets"]),
        "rxmiss_delta": max(0, last["rxmiss"] - first["rxmiss"]),
        "rx_overrun_delta": max(0, last["overrun"] - first["overrun"]),
        "bus_error_delta": max(0, last["buserr"] - first["buserr"]),
        "max_hb_age_ms": max((r["hb_age_ms"] for r in rows), default=-1),
        "max_observed_hb_gap_ms": max((r["hb_gap_ms"] for r in rows), default=-1),
        "phase_results": result_phases,
        "notes": [
            "Przepustowosc to bajty danych aplikacyjnych (8 bajtow/ramke), nie narzut CAN.",
            "Missing wykrywa luki sekwencji, nie dowodzi bledu warstwy fizycznej.",
            "BusErr/RXmiss to liczniki po stronie ESP32; zwykle narastajace od uruchomienia sterownika.",
            "HEARTBEAT age jest wiekiem ostatniego komunikatu w chwili probkowania, nie dokladnym opoznieniem ramki.",
            "Nie ma sprzetowego pomiaru zajetosci CAN ani gwarancji, ze kazda ramka dodana do Tx na OBC zostala wyslana.",
        ],
    }
    return summary, rows


def generate_plot(csv_path: Path) -> tuple[Path, Path, Path]:
    try:
        import matplotlib.pyplot as plt  # type: ignore
    except ImportError as exc:
        raise RuntimeError("Brak matplotlib: pip install -r requirements.txt") from exc
    summary, rows = analyze(csv_path)
    times = [r["t_s"] / 60.0 for r in rows]
    fps = [r["fps"] for r in rows]
    target = [float("nan") if r["target_fps"] == MAX_RATE else r["target_fps"] for r in rows]
    hb_age = [float("nan") if r["hb_age_ms"] < 0 else r["hb_age_ms"] for r in rows]
    hb_gap = [float("nan") if r["hb_gap_ms"] <= 0 else r["hb_gap_ms"] for r in rows]

    # Przyrosty bledow pomiedzy kolejnymi probkami
    fault_cols = ["missing", "bad", "order", "resets", "rxmiss", "overrun", "buserr"]
    increments = []
    for i, row in enumerate(rows):
        if i == 0:
            increments.append(0)
        else:
            increments.append(sum(max(0, row[c] - rows[i-1][c]) for c in fault_cols))

    fig, axes = plt.subplots(3, 1, figsize=(14, 10), sharex=True,
                             gridspec_kw={"height_ratios": [2.3, 1.1, 1.1]})
    ax0, ax1, ax2 = axes
    ax0.plot(times, fps, label="Rzeczywiste ramki/s", linewidth=1.6)
    ax0.step(times, target, where="post", label="Zadane ramki/s (MAX bez limitu)",
             linewidth=1.1, linestyle="--")
    ax0.set_ylabel("Ramki na sekunde")
    ax0.set_title("SilesiaSat1 OBC | 15-minutowy test wydajnosci CAN 1 Mbit/s")
    ax0.grid(True, alpha=0.25)
    ax0.legend(loc="upper left")

    ax1.plot(times, hb_age, linewidth=1.1, label="Wiek ostatniego HEARTBEAT")
    ax1.plot(times, hb_gap, linewidth=0.8, label="Ostatni odstep miedzy HEARTBEAT")
    ax1.axhline(2000, linewidth=1.0, linestyle="--", label="Prog diagnostyczny 2,0 s")
    ax1.set_ylabel("HEARTBEAT [ms]")
    ax1.grid(True, alpha=0.25)
    ax1.legend(loc="upper left")

    ax2.plot(times, increments, linewidth=1.1, drawstyle="steps-mid",
             label="Przyrost luk, bledow i anomalii na probke")
    ax2.set_ylabel("Zdarzenia / probke")
    ax2.set_xlabel("Czas testu [min]")
    ax2.grid(True, alpha=0.25)
    ax2.legend(loc="upper left")

    # Oznaczamy granice faz zadanych przez program, nie ukrywajac faz krotkich.
    prev_phase = None
    for row, t in zip(rows, times):
        if row["planned_phase"] != prev_phase:
            for ax in axes:
                ax.axvline(t, alpha=0.16, linewidth=0.7)
            prev_phase = row["planned_phase"]

    fig.text(0.5, 0.015,
             "Wykres z danych odbiornika ESP32. Blad sekwencji nie jest jednoznaczny z bledem fizycznym CAN.",
             ha="center", fontsize=9)
    fig.tight_layout(rect=[0, 0.035, 1, 1])
    out_png = csv_path.parent / "wykres_CAN_15min.png"
    out_svg = csv_path.parent / "wykres_CAN_15min.svg"
    out_json = csv_path.parent / "podsumowanie.json"
    fig.savefig(out_png, dpi=300)
    fig.savefig(out_svg)
    plt.close(fig)
    out_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_png, out_svg, out_json


def run_test(args: argparse.Namespace):
    phases = test_plan(args.quick)
    output = Path(args.output) if args.output else Path("wyniki_CAN") / datetime.now().strftime("%Y%m%d_%H%M%S")
    output.mkdir(parents=True, exist_ok=True)
    csv_path = output / "samples.csv"
    event_path = output / "events.txt"
    plan_path = output / "plan.json"
    plan_path.write_text(json.dumps({
        "protocol": "SilesiaSat1 CAN BENCH v1", "bitrate": 1000000,
        "host_start_utc": datetime.now(timezone.utc).isoformat(),
        "phases": [asdict(p) for p in phases],
        "duration_expected_s": sum(p.seconds for p in phases),
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    link = None
    current_phase: Phase | None = None
    start_monotonic = None
    try:
        print(f"Lacze z ESP32 na {args.port} @ {args.baud} baud ...")
        link = SerialLink(args.port, args.baud)
        time.sleep(1.8)  # port USB moze spowodowac reset ESP32
        link.ser.reset_input_buffer()
        link.command("PING", "PONG", attempts=3, timeout=3)
        print("ESP32 odpowiada. Zatrzymuje poprzedni test ...")
        link.command("SET,0,0", "ACK,0,0", attempts=3, timeout=3)
        link.command("CLEAR", "CLEARED", attempts=3, timeout=3)

        with csv_path.open("w", newline="", encoding="utf-8") as data_file, \
             event_path.open("w", encoding="utf-8") as event_file:
            writer = csv.DictWriter(data_file, fieldnames=CSV_COLUMNS)
            writer.writeheader()
            start_monotonic = time.monotonic()

            def on_sample(sample):
                now = time.monotonic()
                if current_phase is None:
                    return
                row = {
                    "utc": datetime.now(timezone.utc).isoformat(),
                    "t_s": f"{now - start_monotonic:.3f}",
                    "planned_phase": current_phase.id,
                    "phase_name": current_phase.name,
                    "target_fps": current_phase.rate,
                    "phase_match": int(sample["phase"] == current_phase.id),
                    **sample,
                }
                writer.writerow(row)
                data_file.flush()
                ack_age = (now - link.last_ack_at) if link.last_ack_at is not None else float("nan")
                print(f"  t={now-start_monotonic:7.1f}s | faza ESP={sample['phase']:02} "
                      f"(plan={current_phase.id:02}) | TX zadane={current_phase.rate_label:>10} fps "
                      f"| RX={sample['fps']:7.1f} fps "
                      f"| HB={sample['hb_age_ms']:5d} ms (n={sample['hb_count']}) "
                      f"| ACK_age={ack_age:4.1f}s "
                      f"| miss={sample['missing']} | bus={sample['buserr']}")

            def on_event(msg):
                event_file.write(f"{datetime.now(timezone.utc).isoformat()} {msg}\n")
                event_file.flush()

            link.record_sample = on_sample
            link.record_event = on_event

            print(f"START: {len(phases)} faz / {sum(p.seconds for p in phases)} s")
            for i, phase in enumerate(phases, 1):
                print(f"\n[{i}/{len(phases)}] {phase.name}: {phase.rate_label} fps przez {phase.seconds}s")
                link.command(f"SET,{phase.id},{phase.rate}",
                             f"ACK,{phase.id},{phase.rate}", attempts=3, timeout=3)
                current_phase = phase
                deadline = time.monotonic() + phase.seconds
                last_keepalive = time.monotonic()
                phase_started = last_keepalive
                ack_warning_shown = False
                while time.monotonic() < deadline:
                    link.poll()
                    now = time.monotonic()
                    if now - last_keepalive > 1.0:
                        # Odnowienie sterowania co 1 s; OBC ma watchdog 6 s.
                        link.send(f"SET,{phase.id},{phase.rate}")
                        last_keepalive = now
                    if link.remote_timeout_event:
                        raise RuntimeError(
                            f"OBC sam zakonczyl test: wygaslo sterowanie CAN (watchdog 6 s). "
                            f"Sprawdz CAN ACK w events.txt oraz zasilanie OBC."
                        )
                    ack_age = (now - link.last_ack_at) if link.last_ack_at is not None else float("inf")
                    if ack_age > 4.0 and not ack_warning_shown:
                        msg = "WARN,NO_CAN_ACK_4S"
                        print("[WARN] Przez >4 s brak potwierdzenia SET od OBC; czekam na diagnostyke timeoutu")
                        on_event(msg)
                        ack_warning_shown = True
                    elif ack_age <= 4.0:
                        ack_warning_shown = False
                    if ack_age > 8.0:
                        raise RuntimeError(
                            "Brak potwierdzenia SET od OBC przez >8 s. "
                            "Sprawdz events.txt, polaczenie CAN i zasilanie OBC."
                        )
                    if link.last_sample and link.last_sample["phase"] != phase.id:
                        # Ze wzgledu na opoznienie 1 Hz dopuszczamy kilka s po zmianie fazy.
                        if now - phase_started > 4.0:
                            raise RuntimeError(
                                f"ESP raportuje faze {link.last_sample['phase']} "
                                f"zamiast {phase.id}; ostatnie ACK={link.last_ack_phase},"
                                f"{link.last_ack_rate}"
                            )
                    if now - link.last_sample_at > 4.5:
                        raise RuntimeError("Brak SAMPLE z ESP32 > 4,5 s - przerwano test")

            current_phase = None
            print("\nKoniec harmonogramu. Wylaczam nadawanie testowe ...")
            link.command("SET,0,0", "ACK,0,0", attempts=3, timeout=3)
    except KeyboardInterrupt:
        print("\nPrzerwano przez uzytkownika (Ctrl+C); zapisuje czesciowe wyniki.")
    finally:
        if link:
            # Pliki otwarte w bloku `with` moga juz byc zamkniete.
            # Odlacz callbacki, zanim `command` odczyta ostatni ACK.
            # W przeciwnym razie on_event() sprobuje pisac do zamknietego events.txt.
            link.record_sample = None
            link.record_event = None
            try:
                link.command("SET,0,0", "ACK,0,0", attempts=1, timeout=2)
            except Exception as stop_error:
                print(f"[WARN] Nie potwierdzono STOP: {stop_error}. OBC moze nadal nadawac!")
            link.close()
        if csv_path.exists() and csv_path.stat().st_size > 120:
            try:
                png, svg, summary = generate_plot(csv_path)
                print(f"\nWYNIKI:\n  CSV:  {csv_path.resolve()}\n  PNG:  {png.resolve()}"
                      f"\n  SVG:  {svg.resolve()}\n  JSON: {summary.resolve()}")
            except Exception as exc:
                print(f"[WARN] Nie wygenerowano wykresu: {exc}")
        else:
            print("Nie zebrano dostatecznej liczby pomiarow do wykresu.")


def main():
    parser = argparse.ArgumentParser(description="SilesiaSat1 - 15-min CAN benchmark i wykresy")
    parser.add_argument("--port", help="Port USB ESP32, np. /dev/cu.usbserial-0001")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--output", help="Katalog wynikowy (domyslnie wyniki_CAN/<data>)")
    parser.add_argument("--quick", action="store_true", help="30-sekundowy test przygotowawczy")
    parser.add_argument("--plot-only", metavar="SAMPLES_CSV", help="Wykres i JSON bez polaczenia ze sprzetem")
    args = parser.parse_args()

    if args.plot_only:
        csv_path = Path(args.plot_only)
        if not csv_path.is_file():
            parser.error(f"Brak pliku CSV: {csv_path}")
        png, svg, summary = generate_plot(csv_path)
        print(f"Wygenerowano: {png} | {svg} | {summary}")
        return
    if not args.port:
        parser.error("Podaj --port (lista: python -m serial.tools.list_ports)")
    run_test(args)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"BLAD: {exc}", file=sys.stderr)
        sys.exit(1)
