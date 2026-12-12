# Analiza 15-minutowego testu pamięci microSD przez SDMMC

**Konfiguracja:** STM32L452, interfejs SDMMC 4-bitowy, zegar SDMMC 24 MHz (dla źródła 48 MHz i `ClockDiv = 0`), sprzętowa kontrola przepływu aktywna, FatFs. Kod benchmarku zoptymalizowany (v1.2). Sterowanie i raportowanie przez CAN do ESP32 i USB do komputera. 

**Źródło:** `samples.csv`, `podsumowanie.json` z pomiaru `20261121_155430`. Czas eksperymentu 900 s, 897 zarejestrowanych próbek. Ostatni raport ma flagę zakończenia; pomiar trwał 899,99 s według czasu aplikacji PC.

## Zestawienie pomiarów

| Faza (3 min) | Średnia przepustowość [MiB/s] | Maksymalny czas operacji [ms] | Próbki |
|---|---:|---:|---:|
| Zapis sekwencyjny | 0,9004 | 16 | 179 |
| Odczyt i weryfikacja | 0,9213 | 30 | 180 |
| Małe pliki | 0,0400 | 83 | 179 |
| Operacje mieszane | 0,1982 | 45 | 178 |
| Weryfikacja końcowa | 0,9254 | 26 | 181 |

Średnie liczone po pominięciu pierwszych dwóch raportów każdej fazy, zgodnie z algorytmem podsumowania. Maksima czasów odnoszą się do wszystkich raportów fazy. Przepustowość dotyczy danych obsłużonych przez benchmark (FatFs + weryfikacja w RAM), a nie samego transferu elektrycznego interfejsu SDMMC. Liczba bajtów obejmuje zarówno odczyt, jak i zapis.

## Integralność i komunikacja

- `errors = 0`, `verify_errors = 0`, `fatfs_result = 0` we wszystkich 897 raportach.
- Największy zgłoszony czas pojedynczej operacji: 83 ms, w fazie pracy z małymi plikami (ok. 7,82 min).
- Największy zarejestrowany wiek ostatniej wiadomości HEARTBEAT: 393 ms. Jest to wiek ostatnio widzianej wiadomości w chwili raportowania, a nie bezpośredni pomiar okresu HEARTBEAT.
- Numery sekwencji raportów SDSTAT rosły ciągle modulo 256; nie wykryto luk w **zapisanych raportach**. Nie dowodzi to braku wszystkich potencjalnych błędów transmisji CAN.
- Łączna liczba bajtów uwzględniona w raportach: 563 392 512 B = 537,293 MiB. **Nie** należy nazywać tej wartości ilością unikalnych danych zapisanych na kartę: obejmuje też wielokrotny odczyt i zapis tego samego pliku.

## Interpretacja

W fazach sekwencyjnych uzyskano powtarzalną przepustowość około 0,9 MiB/s bez zarejestrowanych błędów odczytu, zapisu i integralności. Operacje małych plików spowodowały spadek przepustowości aplikacyjnej do około 0,04 MiB/s i najwyższe opóźnienia (83 ms), co jest zgodne z dodatkowym narzutem metadanych systemu FAT i częstym otwieraniem oraz zamykaniem plików. W fazie mieszanej wynik był niższy od sekwencyjnego (0,198 MiB/s) wskutek naprzemiennych operacji, pozycjonowania w pliku i synchronizacji. Po fazie mieszanej wydajność odczytu kontrolnego wyniosła 0,925 MiB/s, co nie wskazuje na trwałe pogorszenie odczytu w warunkach tego testu.

### Tekst do pracy inżynierskiej (propozycja)

> W celu oceny wydajności podsystemu pamięci masowej komputera pokładowego przeprowadzono 15-minutowy eksperyment obciążeniowy karty microSD obsługiwanej przez interfejs SDMMC w trybie 4-bitowym. Test podzielono na pięć trzyminutowych faz obejmujących zapis sekwencyjny, odczyt z weryfikacją, operacje na małych plikach, naprzemienny zapis i odczyt oraz końcową weryfikację danych. W trakcie eksperymentu zarejestrowano 897 raportów pomiarowych. Średnia przepustowość wyniosła 0,900 MiB/s podczas zapisu oraz 0,921 MiB/s podczas odczytu z weryfikacją. Najniższą wartość zaobserwowano w fazie obsługi małych plików (0,040 MiB/s), w której wystąpiło również największe opóźnienie pojedynczej operacji, wynoszące 83 ms. W całym badaniu nie zgłoszono błędów systemu plików ani niezgodności danych. Wyniki potwierdzają poprawne działanie podsystemu pamięci przy zróżnicowanym obciążeniu i pokazują istotny wpływ rodzaju operacji na uzyskiwaną wydajność.

**Proponowany podpis pod rysunkiem:** *Rys. X. Przepustowość aplikacyjna oraz maksymalny czas operacji na karcie microSD w pięciu fazach 15-minutowego eksperymentu obciążeniowego.*

## Ograniczenia metody

- Jeden eksperyment, brak analizy powtarzalności między uruchomieniami i różnymi kartami.
- Wynik obejmuje czas działania FatFs i kodu CPU; nie stanowi pomiaru maksymalnego transferu surowych sektorów przez SDMMC.
- Zgłaszane maksymalne opóźnienie dotyczy maksimum w sekundowym oknie raportowym, a nie rozkładu czasów każdej operacji.
- W trakcie testu duży plik miał limit 64 MiB i był używany cyklicznie; suma przeniesionych bajtów nie oznacza rozmiaru pojedynczego pliku.
- Do potwierdzenia odporności komunikacji CAN pod intensywnym obciążeniem SD warto przeprowadzić osobny test jednoczesnego transferu CAN i SD oraz mierzyć odstępy/straty HEARTBEAT.
