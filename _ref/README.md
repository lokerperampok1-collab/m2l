# Project Sedotan: Telegram Multi-Account Automation & Broadcast Engine

## Deskripsi Proyek

Project Sedotan adalah aplikasi berbasis Node.js yang dirancang untuk mengelola banyak akun Telegram secara bersamaan. Menggunakan kombinasi `Telegraf` untuk antarmuka Bot Telegram dan `GramJS` untuk interaksi langsung dengan Telegram Client API, sistem ini memungkinkan otomatisasi tingkat lanjut seperti penambahan anggota grup, penyiaran pesan (broadcast) massal, dan manajemen keamanan akun.

Aplikasi ini sangat cocok untuk kebutuhan manajemen komunitas, pemasaran terarah, dan administrasi multi-akun tanpa harus berpindah perangkat.

## Fitur Utama

### 1. Manajemen Multi-Akun

- Autentikasi dan penyimpanan sesi menggunakan format String Session.
- Daftar lengkap semua akun yang tertaut melalui antarmuka Bot Telegram.
- Pembersihan otomatis (terminate) sesi aktif lain untuk mencegah akses tidak sah.

### 2. Keamanan Akun Terpusat

- **Auto Set 2FA:** Fitur untuk mengubah atau memasang kata sandi otentikasi dua langkah (2FA) secara massal ke PIN standar dengan satu klik.
- Sinkronisasi otomatis data keamanan ke dalam penyimpanan JSON lokal.

### 3. Mesin Penyiaran (Broadcast Engine)

- **Single Broadcast:** Mengirim pesan teks atau media (foto) ke target spesifik berdasarkan filter (semua kontak, hanya mutual, atau pengguna yang aktif dalam 7 hari terakhir).
- **Bulk Broadcast:** Mesin antrean (queue) untuk mengirim muatan pesan (payload) menggunakan banyak akun secara bergantian. Dilengkapi dengan pengaturan jeda waktu (delay) untuk menghindari pembatasan Telegram (Flood Wait).

### 4. Manajemen Kontak dan Grup

- Menyedot daftar kontak dari akun.
- Menambahkan anggota ke grup menggunakan mode antrean lambat (Queue) atau instan.
- Mode semi-manual untuk menambahkan daftar target pengguna secara spesifik.

## Tumpukan Teknologi (Tech Stack)

- **Lingkungan:** Node.js
- **Library Klien Telegram:** `telegram` (GramJS)
- **Library Bot Telegram:** `telegraf`
- **Manajemen Proses:** PM2 (direkomendasikan untuk deployment VPS)

## Prasyarat

Sebelum menginstal, pastikan sistem Anda telah memasang:

- Node.js versi 18 atau lebih baru.
- Akun Telegram Developer untuk mendapatkan `API_ID` dan `API_HASH`.
- Bot Telegram (dibuat melalui BotFather) untuk mendapatkan `BOT_TOKEN`.

## Panduan Instalasi

1. Kloning repositori ini ke dalam server atau direktori lokal Anda.
2. Pasang semua dependensi yang dibutuhkan:
   npm install

3. Salin konfigurasi environment (jika menggunakan `.env`):
   Pastikan Anda mengatur variabel lingkungan yang diperlukan seperti `botToken`, `apiId`, `apiHash`, dan daftar `admins`.

4. Jalankan aplikasi menggunakan PM2 agar proses tetap berjalan di latar belakang:
   pm2 start index.js --name sedotan

## Struktur Direktori Utama

- `/bot`: Berisi logika utama antarmuka Bot Telegram menggunakan Telegraf.
- `/broadcast/bulk`: Modul terpisah untuk menangani muatan dan antrean siaran massal.
- `/userbots`: Pengelola klien Telegram (GramJS) untuk masing-masing akun.
- `/utils`: Fungsi bantuan seperti modul keamanan (penggantian kata sandi 2FA).
- `/perampok`: Direktori penyimpanan sesi dan metadata masing-masing akun Telegram.

## Peringatan Penggunaan

Aplikasi ini berinteraksi langsung dengan API klien Telegram. Penggunaan fitur siaran massal dan penambahan anggota secara agresif tanpa jeda yang cukup dapat mengakibatkan akun terkena pembatasan (Spam Block / Flood Wait) atau pemblokiran permanen oleh pihak Telegram. Gunakan dengan bijak dan atur jeda (delay) secara wajar.
