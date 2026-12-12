# Mapa sprzetowa ze schematu KiCad REV A (PDF 2026-11-23)

| Funkcja | STM32L452RCT6 | Elementy |
|---|---|---|
| NTC1 temperatura MCU | PC1 / ADC1_IN2 | R1 10k do 3V3, NTC1 10k B3950 do masy, R4 100, C5 100n |
| NTC2 temperatura microSD | PC2 / ADC1_IN3 | R2 10k do 3V3, NTC2 10k B3950 do masy, R5 100, C6 100n |
| I2C1 SCL | PB6 | R38 4k7 pullup 3V3 |
| I2C1 SDA | PB7 | R39 4k7 pullup 3V3 |
| IMU | I2C1, PB4=ASM_INT | ASM330LHHTR, adres 0x6A lub 0x6B |
| EEPROM | I2C1, PB5=EEPROM_WP | M24256E-FMN6TP, 256kbit / 32 KiB, karta nie jest FRAM |
| CAN1 | PB12 RX, PB13 TX | TCAN3413DR, opcjonalna terminacja JP3 |
| Kamera ESP32-S3 | PA9 TX USART1, PA10 RX USART1 | TXU0202DCUR, oddzielny lokalny ESP32-S3 |
| RESET ESP32-S3 | PA11 ESP_RESET | tranzystor Q_CAM_RST1, sposób aktywacji sprawdzić |
| microSD | PC8..PC12, PD2 SDMMC1 | SD 4-bit + rezystory ser.22Ω, złącze J4 |
| SD power | PA15 SD_PWR_EN | U9 TPS22919DCKR, zasilanie SD_3V3 |
| UART debug | PB10 TX USART3, PB11 RX USART3 | zgodne ze STDC14 / złączem serwisowym |
| Watchdog | PA8 OBC_WDG_KICK | TPS3430, w poprzednich testach rozłączany mechanicznie |
| LSE | PC14/PC15 | kwarc 32.768kHz, ale runtime NIE korzysta obecnie z RTC |

Ważne: `CAMERA_3V3_SW` pochodzi z systemu zasilania, a **zewnętrzny przekaźnik GPIO14** znajduje się na zewnętrznej płytce ESP32 stanowiska testowego. OBC nie ma bezposrednio sygnalu GPIO do tej płytki, musi wysłać CAN `0x410`.

Schemat ostrzega, by przed `SD_PWR_EN=0` przełączyć SDIO_CK/CMD/D0..D3 na Hi-Z/analog i ponownie inicjalizować SDMMC po włączeniu. W kodzie tę sekwencję uwzględniono.
