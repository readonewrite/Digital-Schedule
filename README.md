# JWS TV DIGITAL BERBASIS MINI PC
# Produced by CV. Microcontroller Bantul

## Table of Contents
- [Introduction](#introduction)
- [Features](#features)
- [Installation](#installation)
- [Schematic](#schematic)
- [Usage](#usage)
- [Author](#author)

## Introduction
Proyek Jam Waktu Sholat TV berbasis mini pc dengan sistem pengontrol aplikasi android. 

## Features
- **📱 JWS TV REMOTE**: Aplikasi android pengontrol JWS TV.
- **⌚ Time Setting**: Pengaturan jam dan waktu sholat secara otomatis maupun manual.
- **💬 Running Text**: Custom teks berjalan.
- **🔊 Audio**: Atur waktu adzan, iqomah, dan murottal Quran.

## Installation

### Hardware Connection
Sistem ini menggunakan ESP32 DevKit V1 sebagai otak utama dengan pembagian jalur data sebagai berikut:
1. **Matrix P4.75 (J1)**: Menggunakan jalur data A, B, C, D, OE, LAT, CLK, R1, R2.
2. **7-Segment Kalender (J3)**: Dikontrol melalui jalur `DATA2`, `CLO2`, dan `STR2`.
3. **7-Segment Jam Utama (J2)**: Dikontrol melalui jalur `DATA`, `CLO`, dan `STR`.
4. **RTC DS3231**: Terhubung via I2C (`SDA` Pin 21, `SCL` Pin 22).

## Schematic
Berikut adalah diagram koneksi lengkap berdasarkan skematik sistem:

![Schematic ESP32 JWS](Schematic_esp32-kontroler.png)

> **Note:** Pastikan menggunakan modul Stepdown LM2596 untuk menyuplai tegangan +5V yang stabil ke panel LED Matrix dan ESP32.

## Usage
- **Input Teks**: Akhiri pesan dengan `;` (contoh: `PESAN;`).
- **Buzzer**: Terhubung pada pin `BUZ` melalui transistor driver untuk penguat suara.
- **Mode Imsak**: Display akan berkedip selama 60 detik tanpa hitungan iqomah.

## Author
**Sinthato** [GitHub](https://github.com/Sinthato) | [LinkedIn](https://linkedin.com/in/sinthato)  
*Last Updated: 2026-03-14 06:52:12 (UTC)*
