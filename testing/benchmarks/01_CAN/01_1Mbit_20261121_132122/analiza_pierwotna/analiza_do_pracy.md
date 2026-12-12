# SilesiaSat1 OBC – badanie przepustowości i stabilności CAN

## Metodyka

Weryfikację transmisji zrealizowano na stanowisku składającym się z komputera pokładowego STM32L452, transceivera TCAN3413 oraz stacji pomiarowej z ESP32 i transceiverem SN65HVD230. Magistrala pracowała z nominalną szybkością 1 Mbit/s w standardzie klasycznego CAN (11-bitowe identyfikatory). Ramki testowe miały identyfikator 0x500 i osiem bajtów danych: 32-bitowy numer sekwencyjny oraz jego dopełnienie bitowe. Wyniki oparto na rejestracji ramek przez odbiornik ESP32, z próbkowaniem statystyk co około 1 sekundę. Harmonogram obejmował 21 faz o łącznym nominalnym czasie 900 sekund: spoczynek, obciążenia 500, 2000, 5000 i 8000 ramek/s, 120 sekund transmisji bez limitu, regenerację, sześć impulsów MAX/STOP oraz końcową próbę 3000 ramek/s i regenerację.

## Wyniki

Odbiornik zarejestrował 3 556 895 ramek testowych, co odpowiada 28 455 160 bajtom danych użytkowych (28,46 MB w zapisie dziesiętnym). Maksymalny odnotowany wynik wyniósł 8495 ramek/s (67,96 kB/s). W 120-sekundowej fazie nasycenia średnia szybkość po pominięciu dwóch próbek przejściowych wyniosła 8392,6 ramek/s, czyli 67,14 kB/s danych aplikacyjnych. W fazach o zadanych poziomach 500, 2000, 5000 i 8000 ramek/s oraz w teście 3000 ramek/s po impulsach wartości ustabilizowane odpowiadały wartościom docelowym z dokładnością próbkowania. Podczas impulsów MAX osiągano po ustabilizowaniu około 8,3 tys. ramek/s, a w przerwach odbiór testowych ramek spadał do zera.

W całym zarejestrowanym eksperymencie nie zaobserwowano przyrostu liczników brakujących numerów sekwencji, błędnych danych testowych, odstępstw od oczekiwanej kolejności, przepełnień kolejki TWAI ani błędów magistrali według odbiornika ESP32. Licznik BusErr wynosił 3 zarówno na początku, jak i na końcu rejestracji. Dziennik obejmuje wejście we wszystkie 21 faz oraz końcowe zatrzymanie. W każdej z 903 kolejnych próbek stan kontrolera TWAI był RUNNING, a zgłoszona faza odpowiadała zaplanowanej.

Monitorowano również okresowe ramki HEARTBEAT komputera pokładowego. Licznik wzrósł od 1 do 903 bez luk w liczbie odebranych wiadomości między próbkami, a maksymalny zarejestrowany odstęp między kolejnymi ramkami wyniósł 1001 ms. Wskazuje to, że transmisja obciążeniowa w badanych warunkach nie przerwała wysyłania HEARTBEAT. Wartość „HB age” nie jest opóźnieniem przesyłu przez magistralę, lecz wiekiem ostatniego HEARTBEAT w chwili próbkowania.

## Wnioski

Badana konfiguracja STM32L452 – TCAN3413 – CAN – SN65HVD230 – ESP32 poprawnie realizowała ciągłą i impulsową transmisję klasycznego CAN przy nominalnym bitrate 1 Mbit/s. Maksymalna zarejestrowana przepływność danych użytkowych wyniosła 67,96 kB/s, a podczas dwuminutowego nasycenia stabilny średni wynik wyniósł 67,14 kB/s. System zachował regularność wiadomości HEARTBEAT oraz poprawne sterowanie harmonogramem podczas całego testu.

## Ograniczenia interpretacji

1. Uzyskane wyniki dotyczą tylko konkretnej konfiguracji sprzętu, okablowania i programu przy bitrate 1 Mbit/s; nie potwierdzają niezawodności wszystkich egzemplarzy ani pracy w warunkach środowiskowych satelity.
2. „Brak wykrytych luk sekwencji” i zerowe liczniki błędów odbiornika nie stanowią dowodu zerowego prawdopodobieństwa błędu fizycznego CAN. Kontroler może retransmitować ramki, a statystyki TWAI obejmują tylko jego własne pomiary.
3. Wyznaczone kB/s dotyczą wyłącznie ośmiu bajtów payloadu na ramkę, bez bitów nagłówka, arbitrażu, CRC, ACK, bit stuffingu i odstępu międzyramkowego.
4. Pierwsza próbka po zmianie zadanej szybkości często obejmuje okres przejściowy, dlatego do średnich faz ustabilizowanych pominięto pierwsze dwie próbki danej fazy. Stąd różnice pomiędzy średnimi prostymi z CSV i wartościami podawanymi dla faz stabilnych.
5. Nie wykonano niezależnego pomiaru oscyloskopowego lub analizatorem CAN: stopień faktycznego zajęcia magistrali i dokładne opóźnienia poszczególnych ramek pozostają niezmierzone.
6. Test nie zastępuje badań długotrwałych, temperaturowych, EMC ani testów odporności na odłączenie jednego z węzłów.

## Materiały i odtwarzalność

Dane wejściowe: `samples.csv`, `events.txt`, `plan.json`, `podsumowanie.json` z przebiegu `20261121_132122`.

Wykresy: `CAN_15min_przebieg.png` i `CAN_MAX_i_impulsy.png`, ponadto formaty SVG do wstawienia do pracy.

Skrypt odtwarzający wykresy: `generuj_wykresy.py`, wymagane moduły `pandas`, `numpy`, `matplotlib`. Przykład:

```bash
python generuj_wykresy.py samples.csv --outdir wykresy_do_pracy
```
