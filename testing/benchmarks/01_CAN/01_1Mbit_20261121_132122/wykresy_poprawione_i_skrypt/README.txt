# SilesiaSat1 OBC — poprawione wykresy CAN

Opracowanie na podstawie danych z badania `20261121_132122` (CAN 1 Mbit/s, nominalny harmonogram 900 s).

- `01_przebieg_15_min.png` / `.svg`: całe badanie i regularność HEARTBEAT.
- `02_MAX_i_impulsy.png` / `.svg`: dwuminutowe nasycenie i sześć impulsów MAX/STOP.

Pliki PNG zapisane w 300 dpi, SVG — wektorowo (do Worda/LaTeX).

**Uwaga metodologiczna:** próbki przejściowe mogą obejmować poprzednią fazę. Szare tło oznacza zadanie nieograniczonej transmisji (`MAX`), nie zmierzoną wartość procentowego wykorzystania magistrali. Wskaźnik odstępu HEARTBEAT nie mierzy opóźnienia pojedynczej ramki CAN.

Wykresy pochodzą wyłącznie z `samples.csv` i `plan.json`; nie zastosowano wygładzania ani sztucznego tworzenia punktów pomiarowych.
