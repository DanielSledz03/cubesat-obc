# SilesiaSat1 — porównanie CAN 500 kbit/s i 1 Mbit/s

Wszystkie wykresy wykonano **programowo w Pythonie (NumPy + Matplotlib)**, bez generatywnego AI do rysowania.

## Dane

- 500 kbit/s: archiwum użytkownika `20261121_135725.zip`.
- 1 Mbit/s: archiwum użytkownika `20261121_132122.zip`.
- W obu archiwach zapisano po 903 próbki, pełne 21 faz.
- W folderach `dane_zrodlowe/` znajdują się niezmienione pliki źródłowe (CSV, JSON, log zdarzeń).

## Najważniejsze wyniki

| Parametr | 500 kbit/s | 1 Mbit/s |
| --- | ---: | ---: |
| Odebrane ramki testowe | 2 238 817 | 3 556 895 |
| Przesłane dane użytkowe, MB (10^6 B) | 17,911 | 28,455 |
| MAX 120 s, średnia po odrzuceniu pierwszych 2 próbek, ramek/s | 4 177,5 | 8 392,6 |
| Maksymalny FPS z całego pomiaru | 4 218 | 8 495 |
| Braki sekwencyjne | 0 | 0 |
| Nieprawidłowe dane | 0 | 0 |
| Odbiornik: utracone / przepełnione | 0 / 0 | 0 / 0 |
| Przyrost licznika błędów magistrali | 0 | 0 |
| Największa przerwa między HEARTBEAT, ms | 1001 | 1001 |

W zakresie 500–2000 ramek/s obie konfiguracje osiągają wartości zadane. Przy 500 kbit/s obciążenia 5000 i 8000 ramek/s są niewykonalne; uzyskane 4177–4178 ramek/s pokazują nasycenie magistrali. Przy 1 Mbit/s poziomy 5000 i 8000 ramek/s są osiągalne. Długotrwała faza MAX dała ok. 2,009× wyższą przepustowość przy 1 Mbit/s.

W pliku **plan.json dla testu 500 kbit/s** pole `bitrate` pozostało błędnie ustawione na `1000000`. Nie zmieniamy oryginalnego źródła. Oznaczenie pomiaru jako 500 kbit/s bazuje na informacji użytkownika o konfiguracji STM32 i ESP32 oraz na spójności wyników z granicą przepustowości CAN 500 kbit/s. Brak niezależnego pomiaru oscyloskopem lub analizatorem magistrali.

## Ograniczenia

- Dane odzwierciedlają skuteczny odbiór i diagnostykę ESP32, nie sprzętowy pomiar procentowego zajęcia magistrali.
- `hb_age_ms` nie jest jednostronnym opóźnieniem propagacji CAN; do regularności należy wykorzystywać `hb_gap_ms`.
- Zaobserwowany brak przyrostu liczników błędów nie dowodzi zerowego poziomu zakłóceń w warstwie fizycznej.
- Wykresy porównawcze wyłączają po 2 pierwsze próbki każdej fazy przy obliczaniu średnich (nie przy rysowaniu przebiegów); surowe dane nie są wygładzane.
- Pomiar jest pojedynczym przebiegiem przy każdym bitrate. Nie wyznaczamy przedziałów ufności z wielu niezależnych powtórzeń.

## Odtwarzanie

Uruchom `python make_figures.py` w folderze tej paczki (wymaga `matplotlib` i `numpy`). Dołączone oryginalne ZIP-y znajdują się w `dane_zrodlowe/`. Skrypt odtwarza wszystkie wykresy.
