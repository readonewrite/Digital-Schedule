import json
import os
import time
import socket
import threading
import base64
import sys 
import subprocess 
import urllib.request 
import urllib.error
from datetime import datetime
from flask import Flask, request, jsonify, send_from_directory, render_template_string
from flask_cors import CORS

# Cek Library NTP
try:
    import ntplib
    HAS_NTP_LIB = True
except ImportError:
    HAS_NTP_LIB = False
    print(" [WARNING] Library 'ntplib' belum diinstall. Server menggunakan Waktu PC.")

# --- TAMBAHAN IMPORT UNTUK AUDIO ROUTING ---
import sounddevice as sd
import soundfile as sf
import numpy as np

# Variabel Global Audio
current_stream = None
audio_devices = {"hdmi": None, "jack": None}

# Fungsi Otomatis Deteksi Device
def detect_audio_devices():
    global audio_devices
    devices = sd.query_devices()
    
    print("\n[AUDIO] Mencari Output Audio...")
    for idx, dev in enumerate(devices):
        # Hanya ambil device output (max_output_channels > 0)
        if dev['max_output_channels'] > 0:
            name = dev['name'].lower()
            print(f" - Found [{idx}]: {dev['name']}")
            
            # Deteksi HDMI (biasanya ada kata HDMI, NVIDIA, AMD, atau Intel Display Audio)
            if "hdmi" in name or "display" in name or "nvidia" in name:
                if audio_devices["hdmi"] is None: 
                    audio_devices["hdmi"] = idx
            
            # Deteksi Speaker/Jack (biasanya Speakers, Realtek, Headphones, atau default)
            elif "speaker" in name or "realtek" in name or "headphone" in name or "built-in" in name:
                if audio_devices["jack"] is None:
                    audio_devices["jack"] = idx
    
    # Fallback: Jika tidak ketemu, pakai default system (biasanya index 1 atau sesuai OS)
    if audio_devices["hdmi"] is None: audio_devices["hdmi"] = sd.default.device[1]
    if audio_devices["jack"] is None: audio_devices["jack"] = sd.default.device[1]

    print(f"[AUDIO] SETTING: HDMI ID={audio_devices['hdmi']} | JACK ID={audio_devices['jack']}\n")

# Jalankan deteksi saat start
try:
    detect_audio_devices()
except Exception as e:
    print(f"[ERROR] Gagal deteksi audio: {e}")

app = Flask(__name__, static_url_path='', static_folder='.')
CORS(app)

# --- TAMBAHAN: IZINKAN UPLOAD HINGGA 500 MB ---
# Flask default membatasi ukuran kecil. Kita set ke 500MB.
app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024 

# Handle Error jika file terlalu besar agar server tidak crash
@app.errorhandler(413)
def request_entity_too_large(error):
    return jsonify({"status": "error", "msg": "File Terlalu Besar (Max 500MB)"}), 413

# =========================================================
#  PATH & FILES
# =========================================================
if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

MEDIA_FOLDER = os.path.join(BASE_DIR, 'media')
AUDIO_FOLDER = os.path.join(BASE_DIR, 'mp3')
CONFIG_FILE = os.path.join(BASE_DIR, 'system.dat')
FINANCE_FILE = os.path.join(BASE_DIR, 'finance.dat')
ACTIVITIES_FILE = os.path.join(BASE_DIR, 'activities.dat')

if not os.path.exists(MEDIA_FOLDER): os.makedirs(MEDIA_FOLDER)
if not os.path.exists(AUDIO_FOLDER): os.makedirs(AUDIO_FOLDER)

# =========================================================
#  HTML & JAVASCRIPT
# =========================================================
HTML_PAGE = r"""
<!DOCTYPE html>
<html lang="id">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>JWS TV MICROBAN</title>
    
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Roboto:wght@400;700;900&display=swap');
        @import url('https://fonts.googleapis.com/css2?family=Amiri:wght@700&display=swap');

        * { margin: 0; padding: 0; box-sizing: border-box; font-family: 'Roboto', sans-serif; }
        body { width: 100vw; height: 100vh; background-color: #000; color: white; display: flex; flex-direction: column; overflow: hidden; }

        /* LAYER MEDIA (BACKGROUND) */
        .media-container { position: fixed; top: 0; left: 0; width: 100vw; height: 100vh; z-index: 0; background: #000; }
        .media-item { width: 100%; height: 100%; object-fit: cover; position: absolute; top: 0; left: 0; display: none; z-index: 1; }
        .media-item.active { display: block !important; z-index: 5; }
        .overlay { position: absolute; width: 100%; height: 100%; background: linear-gradient(to bottom, rgba(0,0,0,0.2) 0%, rgba(0,0,0,0.3) 100%); z-index: 6; pointer-events: none; opacity: 1; transition: opacity 0.5s ease; }

        /* LAYER UI UTAMA (TEMPLATE 1 - DEFAULT) */
        .top-section, .bottom-section, .coordinate-box { position: relative; z-index: 100; transition: opacity 0.5s ease; }
        .ui-hidden { opacity: 0 !important; pointer-events: none; }

        .header-content { position: absolute; width: 100%; padding: 40px 60px; display: flex; justify-content: space-between; align-items: flex-start; z-index: 101; }
        .masjid-info { width: 50%; background-color: rgba(0, 0, 0, 0.6); padding: 20px; border-radius: 15px; box-shadow: 0 0 20px rgba(0,0,0,0.5); }
        .masjid-info h1 { font-size: 5rem; font-weight: 900; color: #FFD700; text-shadow: 4px 4px 8px #000; margin-bottom: 5px; line-height: 1; text-transform: uppercase; }
        .masjid-info h2 { font-size: 2.5rem; font-weight: 700; color: #FFD700; text-shadow: 2px 2px 5px #000; }
        .time-info { text-align: right; display: flex; flex-direction: column; align-items: flex-end; background-color: rgba(0, 0, 0, 0.6); padding: 20px; border-radius: 15px; box-shadow: 0 0 20px rgba(0,0,0,0.5); width: fit-content; }
        .clock-big { font-size: 9rem; font-weight: 900; line-height: 0.9; color: #FF0000; text-shadow: 5px 5px 10px #000; margin-bottom: 10px; }
        .date-container { display: flex; flex-direction: column; align-items: flex-end; }
        .date-line { font-size: 4rem; font-weight: 700; color: #00BFFF; text-shadow: 3px 3px 6px #000; display: block; margin-bottom: 5px; }
        .hijri-row { display: flex; gap: 15px; justify-content: flex-end; font-family: 'Amiri', serif; font-size: 3rem; color: #00BFFF; text-shadow: 2px 2px 4px #000; }
        
        .coordinate-box { position: absolute; bottom: 20px; right: 20px; text-align: right; color: #FFFFFF; font-weight: bold; font-size: 1.2rem; }
        #tz-display { color: #FFFFFF; font-weight: 900; font-size: 1.2rem; margin-top: 2px; }
        .custom-coord-text { margin-top: 5px; color: #FFD700; font-size: 1.3rem; font-weight: 700; text-transform: uppercase; letter-spacing: 1px; }

        .top-section { flex-grow: 1; width: 100%; overflow: hidden; }
        .bottom-section { width: 100%; border-top: none; background: transparent; margin-top: auto; }
        .prayer-container { display: grid; grid-template-columns: repeat(8, 1fr); width: 100%; }
        .prayer-card { display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 25px 0; border-right: 2px solid rgba(255,255,255,0.2); position: relative; }
        .p-label { font-size: 2.5rem; font-weight: 900; margin-bottom: 2px; text-transform: uppercase; }
        .p-time { font-size: 5rem; font-weight: 900; letter-spacing: -1px; }
        .p-line { width: 85%; height: 2px; background-color: rgba(255, 255, 255, 0.5); margin: 5px 0; border-radius: 2px; }
        
        #card-imsak { background: #444; } #card-shubuh { background: #1E90FF; } #card-syuruq { background: #FF8C00; }
        #card-dhuha { background: #20B2AA; } #card-dzuhur { background: #FFD700; } #card-ashar { background: #32CD32; }
        #card-maghrib { background: #FF2400; } #card-isya { background: #C300FF; }

        .running-text-box { background: rgba(0,0,0,0.6); color: #FFF; font-size: 2.2rem; padding: 10px 0; border-top: 2px solid #FFD700; font-weight: bold; overflow: hidden; white-space: nowrap; text-shadow: 2px 2px 4px #000; }
        #running-text { display: inline-block; padding-left: 100%; animation: scroll-left 15s linear infinite; }

        /* LAYER OVERLAY (INTRO & ALERT) */
        #intro-overlay, #alert-overlay { position: fixed; top: 0; left: 0; width: 100%; height: 100%; z-index: 999; display: flex; justify-content: center; align-items: center; transition: opacity 1s ease-out, visibility 1s ease-out; }
        #intro-overlay { background: radial-gradient(circle at center, #1a1a1a 0%, #000000 100%); }
        #intro-overlay.hidden { opacity: 0; visibility: hidden; pointer-events: none; }
        #alert-overlay { background: rgba(0,0,0,0.85); opacity: 0; visibility: hidden; transition: opacity 0.5s ease; }
        #alert-overlay.show { opacity: 1; visibility: visible; }
        
        .intro-content { text-align: center; display: flex; flex-direction: column; align-items: center; }
        .islamic-icon { position: relative; width: 200px; height: 200px; margin-bottom: 30px; animation: floatIcon 3s ease-in-out infinite; }
        .crescent-moon { width: 160px; height: 160px; border-radius: 50%; box-shadow: 35px 35px 0 0 #FFD700; transform: rotate(-25deg); margin-left: 20px; }
        .star-shape { position: absolute; top: 30px; right: 65px; color: #FFD700; font-size: 5rem; animation: twinkle 1.5s infinite alternate; filter: drop-shadow(0 0 15px rgba(255, 215, 0, 0.8)); }
        .bismillah { font-family: 'Amiri', serif; font-size: 6rem; color: #00BFFF; margin-bottom: 15px; opacity: 0; animation: fadeUp 1s ease-out forwards 0.5s; }
        .intro-title { font-size: 6rem; font-weight: 900; color: white; letter-spacing: 8px; margin: 0; opacity: 0; animation: zoomIn 1s cubic-bezier(0.17, 0.67, 0.83, 0.67) forwards 1.5s; text-transform: uppercase; }
        .version { font-size: 2.5rem; background: #FFD700; color: black; padding: 5px 20px; border-radius: 10px; vertical-align: middle; margin-left: 15px; }
        .loading-bar-container { width: 600px; height: 8px; background: #333; margin-top: 50px; border-radius: 4px; overflow: hidden; opacity: 0; animation: fadeIn 0.5s forwards 2s; }
        .loading-bar { height: 100%; width: 0%; background: #00BFFF; box-shadow: 0 0 20px #00BFFF; animation: loadProgress 3s ease-in-out forwards 2s; }
        .loading-text { margin-top: 15px; color: #FFFFFF; font-size: 1.5rem; opacity: 0; letter-spacing: 2px; animation: pulseText 1.5s infinite alternate 2.5s; }
        .click-hint { margin-top: 30px; color: #FFFFFF; font-size: 1.0rem; text-transform: uppercase; letter-spacing: 2px; }
        .alert-box { padding: 100px 150px; border-radius: 30px; text-align: center; color: white; box-shadow: 0 0 80px rgba(255,255,255,0.5); animation: pulseBox 1s infinite; border: 10px solid white; min-width: 800px; }
        .alert-title { font-size: 18rem; font-weight: 900; letter-spacing: 20px; margin-bottom: 10px; text-transform: uppercase; line-height: 1; }
        .alert-subtitle { font-size: 18rem; font-weight: 900; text-transform: uppercase; }

        /* =========================================
           STYLE KHUSUS LAPORAN KEUANGAN (VERTIKAL LINE & BIG FONT)
           ========================================= */
        #finance-overlay {
            position: fixed; top: 0; left: 0; width: 100vw; height: 100vh;
            z-index: 500; 
            background: rgba(0, 0, 0, 0.4); /* Background Gelap Pekat agar kontras */
            display: flex; flex-direction: column; align-items: center; justify-content: flex-start;
            padding-top: 40px;
            opacity: 0; visibility: hidden; transition: opacity 0.5s;
        }
        #finance-overlay.show { opacity: 1; visibility: visible; }
        
        .fin-title { font-size: 5rem; font-weight: 900; color: #FFD700; text-shadow: 2px 2px 4px #000; margin-bottom: 0; text-transform: uppercase; }
        .fin-subtitle { font-size: 4rem; font-weight: 700; color: #FFF; margin-bottom: 30px; text-transform: uppercase; }
        /* STYLE HALAMAN KEUANGAN (BOX POJOK KANAN ATAS) */
        .fin-page-info {
            position: absolute;
            top: auto;
            bottom: 15px;   /* Pindah ke Bawah */
            right: 40px;
            
            font-size: 2rem; 
            font-weight: bold;
            color: #FFF;
            
            /* Desain Mirip Kegiatan Keagamaan */
            background: rgba(0,0,0,0.6); 
            padding: 5px 20px; 
            border-radius: 8px;
            border: 2px solid #FFF;
            
            z-index: 502;
        }

        /* Container Tabel */
        .fin-table-container { 
            width: 95%; 
            max-height: 75vh;
            margin-bottom: 70px;
            overflow-y: auto; 
            border: 3px solid #FFF; /* Bingkai Luar Putih */
            border-radius: 10px; 
            box-shadow: 0 0 30px rgba(0,0,0,0.8);
            scrollbar-width: none; 
            -ms-overflow-style: none; 
            background-color: rgba(0,0,0,0.7);
        }
        .fin-table-container::-webkit-scrollbar { display: none; }
        
        .fin-table { width: 100%; border-collapse: collapse; }

        /* HEADER TABEL */
        .fin-table th { 
            background: #00BFFF; 
            color: #000; 
            padding: 15px; 
            text-transform: uppercase; 
            font-weight: 900; 
            font-size: 2rem; 
            
            /* Garis Batas Header */
            border-bottom: 3px solid #FFF; 
            border-right: 2px solid #000; /* Garis pemisah kolom di header */
            
            position: sticky; top: 0; z-index: 2; 
        }
        .fin-table th:last-child { border-right: none; } /* Hapus garis di kolom terakhir */

        /* ISI TABEL (DATA) - UPDATE MULTILINE */
        .fin-table td { 
            padding: 12px 10px; 
            
            /* LOGIKA GARIS: HANYA VERTIKAL */
            border-top: none;
            border-bottom: none;
            border-left: none;
            border-right: 2px solid #FFF; /* GARIS BATAS KOLOM (PUTIH) */
            
            color: #FFF; 
            font-weight: bold; 
            background: rgba(255,255,255,0.05); 
            
            font-size: 2rem; /* FONT BESAR */
            
            /* --- UPDATE UTAMA: FITUR GANTI BARIS (MULTILINE) --- */
            white-space: normal !important;   /* Wajib: Izinkan teks turun baris */
            word-wrap: break-word;            /* Potong kata panjang agar tidak bablas */
            overflow-wrap: break-word;        /* Standar browser modern */
            
            vertical-align: middle;           /* Posisi teks vertikal di tengah */
            line-height: 1.2;                 /* Jarak antar baris (spasi atas bawah) */
        }
        
        /* Hapus garis vertikal di kolom paling kanan agar rapi */
        .fin-table td:last-child { border-right: none; }

        /* Warna selang-seling baris (Zebra) */
        .fin-table tr:nth-child(even) td { background: rgba(0,0,0,0.2); }
        
        .col-money { text-align: right; font-family: 'Courier New', monospace; font-weight: 900 !important; }
        .col-center { text-align: center; }
        
        /* FOOTER TABEL (TOTAL) */
        .fin-tfoot td { 
            background: #FFD700 !important; 
            color: #000; 
            font-size: 2.4rem; 
            font-weight: 900; 
            
            border-top: 3px solid #FFF; /* Garis pemisah total */
            border-right: 2px solid #000; /* Garis vertikal di footer */
            
            position: sticky; bottom: 0; z-index: 2; 
            padding: 15px;
        }
        .fin-tfoot td:last-child { border-right: none; }

        @keyframes scroll-left { 0% { transform: translateX(0); } 100% { transform: translateX(-100%); } }
        @keyframes floatIcon { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(-20px); } }
        @keyframes pulse { 0% { transform: scale(1); } 50% { transform: scale(1.02); } 100% { transform: scale(1); } }
        @keyframes fadeUp { to { opacity: 1; transform: translateY(0); } }
        @keyframes zoomIn { to { opacity: 1; transform: scale(1); } }
        @keyframes fadeIn { to { opacity: 1; } }
        @keyframes loadProgress { 0% { width: 0%; } 50% { width: 70%; } 100% { width: 100%; } }
        @keyframes pulseText { 0% { opacity: 0.5; } 100% { opacity: 1; } }
        @keyframes pulseBox { 0% { transform: scale(1); box-shadow: 0 0 20px rgba(255,255,255,0.5); } 50% { transform: scale(1.02); box-shadow: 0 0 40px rgba(255,255,255,0.8); } 100% { transform: scale(1); box-shadow: 0 0 20px rgba(255,255,255,0.5); } }

        /* =========================================
           STYLE KEGIATAN KEAGAMAAN (LAYOUT FINAL: JAM MERAH NO BOX)
           ========================================= */
        #activities-overlay {
            position: fixed; top: 0; left: 0; width: 100vw; height: 100vh;
            z-index: 500; 
            background: rgba(0, 0, 0, 0.4); 
            display: flex; flex-direction: column; align-items: center; justify-content: flex-start;
            padding-top: 40px;
            opacity: 0; visibility: hidden; transition: opacity 0.5s;
        }
        #activities-overlay.show { opacity: 1; visibility: visible; }

        .act-title { 
            font-size: 5rem; font-weight: 900; color: #FFD700; 
            text-shadow: 2px 2px 4px #000; margin-bottom: 30px; 
            text-transform: uppercase; letter-spacing: 3px; 
            border-bottom: 3px solid #FFF; padding-bottom: 5px; 
        }
        
        .act-container { width: 96%; display: flex; flex-direction: column; gap: 12px; }

        /* KOTAK UTAMA */
        .act-box {
            display: flex; flex-direction: row; align-items: stretch; /* Stretch agar tinggi garis sama */
            background: #FFFFFF; 
            padding: 0; /* Padding di-nol-kan agar garis batas mentok atas bawah */
            border-radius: 12px;
            box-shadow: 0 4px 8px rgba(0,0,0,0.5);
            border-left: 40px solid #333; /* Warna Kategori di kiri */
            animation: slideInUp 0.6s ease-out;
            min-height: 120px; /* Tinggi minimal diperbesar sedikit */
            overflow: hidden; /* Agar sudut radius rapi */
        }

        /* 5 PILIHAN WARNA GARIS KIRI */
        .clr-0 { border-left-color: #D50000 !important; } /* Merah */
        .clr-1 { border-left-color: #00BFFF !important; } /* Biru */
        .clr-2 { border-left-color: #008000 !important; } /* Hijau */
        .clr-3 { border-left-color: #FF8C00 !important; } /* Orange */
        .clr-4 { border-left-color: #800080 !important; } /* Ungu */

        /* 1. NOMOR (HITAM) */
        .act-num {
            font-size: 3.5rem; font-weight: 900; color: #000000;
            width: 70px; /* Lebar fix */
            min-width: 70px;
            display: flex; align-items: center; justify-content: center;
            background: transparent;
        }

        /* 2. NAMA KEGIATAN (HITAM - FIX WRAPPING) */
        .act-name {
            flex: 2; /* Rasio 2 bagian (50%) */
            width: 0; /* Trik agar text wrapping jalan di flexbox */
            
            font-size: 3.5rem; /* Sedikit disesuaikan agar muat */
            font-weight: 900; 
            color: #000000;
            text-transform: uppercase; 
            line-height: 1.1;
            
            /* Padding agar teks tidak mepet garis */
            padding: 10px 15px; 
            
            display: flex; align-items: center; /* Teks Vertikal Tengah */
            
            /* Text Wrap Otomatis */
            white-space: normal; 
            overflow-wrap: break-word; 
            word-wrap: break-word;
        }

        /* 3. TANGGAL (HITAM, ADA GARIS BATAS KIRI - FIX LEBAR) */
        .act-date-box {
            flex: 1; /* Rasio 1 bagian (25%) */
            width: 0; /* Trik wrapping */
            
            /* GARIS BATAS PERMANEN DI KIRI */
            border-left: 3px solid #000; 
            
            display: flex; flex-direction: column; 
            align-items: center; justify-content: center;
            
            padding: 5px 10px;
            text-align: center;
            
            /* Text Style */
            font-size: 3rem; /* Font tanggal sedikit lebih kecil agar muat */
            font-weight: 900; 
            color: #0A1AFF; 
            text-transform: uppercase;
            line-height: 1.1;
            
            /* Pastikan turun baris jika panjang */
            white-space: normal;
            overflow-wrap: break-word;
        }
        .act-day-row {
            font-size: 3rem; font-weight: 900; color: #0A1AFF; 
            text-transform: uppercase; margin-bottom: 2px;
            width: 100%; text-align: center;
        }
        .act-date-row {
            font-size: 3rem; font-weight: 900; color: #0A1AFF; 
            text-transform: uppercase;
            width: 100%; text-align: center;
        }

        /* 4. JAM (MERAH, TANPA KOTAK, ADA GARIS BATAS KIRI - FIX LEBAR) */
        .act-clock {
            flex: 1; /* Rasio 1 bagian (25%) */
            width: 0;
            
            /* GARIS BATAS PERMANEN DI KIRI */
            border-left: 3px solid #000; 
            
            background: transparent; 
            color: #FF0000; 
            font-size: 3rem; 
            font-weight: 900;
            
            display: flex; align-items: center; justify-content: center;
            padding: 5px 10px;
            text-align: center;
            
            white-space: normal; /* Jam juga boleh turun baris jika ada teks panjang */
            overflow-wrap: break-word;
        }

        .act-page-info {
            position: absolute; bottom: 15px; right: 40px;
            font-size: 1.5rem; color: #FFF; font-weight: bold;
            background: rgba(0,0,0,0.6); padding: 5px 15px; border-radius: 8px;
            border: 1px solid #FFF;
        }

        @keyframes slideInUp { from { opacity: 0; transform: translateY(30px); } to { opacity: 1; transform: translateY(0); } }

        /* ========================
           TEMPLATE 2 (SEAMLESS HEADER & SOLID RAMADHAN BOX)
           ======================== */
        
        :root { 
            --t2-bg-color: rgba(255, 255, 255, 0.7); 
            --t2-text-color: #000; 
            --t2-radius: 30px; 
        }

        /* HEADER T2: CONTAINER UTAMA */
        body.layout-t2 .header-content {
            position: fixed; top: 0; left: 0; width: 100%; z-index: 500;
            background-color: var(--t2-bg-color) !important;
            padding: 0; 
            
            /* Sudut melengkung HANYA di container utama */
            border-bottom-left-radius: var(--t2-radius); 
            border-bottom-right-radius: var(--t2-radius);
            box-shadow: 0 10px 20px rgba(0,0,0,0.2); 
            
            height: 180px; 
            
            /* Flexbox agar isi rata */
            display: flex; 
            justify-content: space-between; 
            align-items: stretch; /* PENTING: Agar tinggi anak sama rata */
            overflow: hidden;
        }

        body.layout-t2 { padding-top: 200px; } 

        /* --- FIX PENTING: RESET TOTAL GAYA BAWAAN (AGAR TIDAK NUMPUK) --- */
        /* Kita hilangkan semua background, border, bayangan, dan lengkungan pada anak header */
        body.layout-t2 .time-info, 
        body.layout-t2 .masjid-info, 
        body.layout-t2 #t2-date-box {
            background: transparent !important; /* Hapus Background */
            box-shadow: none !important;        /* Hapus Bayangan */
            border: none !important;            /* Hapus Garis Pinggir */
            border-radius: 0 !important;        /* Hapus Sudut Melengkung (JADI KOTAK MENYATU) */
            margin: 0 !important;               /* Hapus Jarak */
            height: auto;                       /* Ikuti tinggi parent */
            position: relative;
        }

        /* 1. JAM (25%) */
        body.layout-t2 .time-info {
            order: 1; width: 25%; 
            display: flex; flex-direction: column; align-items: center; justify-content: center;
        }
        /* Garis Pembatas Kanan */
        body.layout-t2 .time-info::after {
            content: ''; position: absolute; right: 0; top: 10%; height: 80%; width: 3px; background-color: #000;
        }
        body.layout-t2 .clock-big { 
            font-size: 7rem; color: #000 !important; margin: 0; line-height: 1; font-weight: 900; letter-spacing: -1px;
            text-shadow: none !important; 
        }
        body.layout-t2 .time-info .date-container { display: none; } 

        /* 2. NAMA MASJID (50%) */
        body.layout-t2 .masjid-info {
            order: 2; width: 50%; 
            display: flex; flex-direction: column; justify-content: center; text-align: center; 
            padding: 0 10px; overflow: hidden;
        }
        /* Garis Pembatas Kanan */
        body.layout-t2 .masjid-info::after {
            content: ''; position: absolute; right: 0; top: 10%; height: 80%; width: 3px; background-color: #000; 
        }
        /* FIX TEMPLATE 2: NAMA MASJID MULTILINE (Max 2 Baris, Sisanya ... ) */
        body.layout-t2 .masjid-info h1 { 
            color: #000; font-size: 4rem; margin: 0; line-height: 1.1; font-weight: 900; 
            
            /* Pastikan teks membungkus (wrap) dan dibatasi 2 baris */
            white-space: normal !important; 
            overflow: hidden; 
            text-overflow: ellipsis; 
            display: -webkit-box;
            -webkit-line-clamp: 2; 
            -webkit-box-orient: vertical;
            text-shadow: none !important; 
        }

        /* FIX TEMPLATE 1: ALAMAT PASTI WRAPPING (Pindah Baris) */
        /* Kita set default behavior alamat agar membungkus */
        .masjid-info h2 {
            white-space: normal; 
            word-wrap: break-word;
        }
        
        /* TEMPLATE 2 & 3: ALAMAT ONE LINE (Kecuali kalau running) */
        body.layout-t2 .masjid-info h2,
        body.layout-t3 .masjid-info h2 {
            white-space: nowrap; 
        }
        body.layout-t2 .masjid-info h2 { 
            color: #000; font-size: 2.5rem; font-weight: 700; width: 100%; margin-top: 5px;
            white-space: nowrap; background: transparent; overflow: hidden;
            text-shadow: none !important; 
        }

        /* 3. TANGGAL (25%) */
        body.layout-t2 #t2-date-box {
            order: 3; width: 25%; 
            display: flex; flex-direction: column; align-items: center; justify-content: center; 
            overflow: hidden;
        }
        #t2-date-running-container {
            width: 100%; overflow: hidden; white-space: nowrap;
            font-size: 4rem; font-weight: 900; color: #000;
            text-transform: uppercase; margin-bottom: 5px; text-align: center;
            text-shadow: none !important;
        }
        body.layout-t2 .hijri-row { 
            font-size: 3rem; color: #000; margin-top: 5px; font-weight: 800; 
            text-shadow: none !important;
        }

        /* --- KOTAK RAMADHAN (SOLID HIJAU, TEKS PUTIH 1 BARIS) --- */
        .ramadan-box {
            position: fixed;
            top: 190px; /* Di bawah header */
            right: 10px; /* Lurus kanan */
            width: 30%; 
            
            background-color: #006400 !important; /* HIJAU SOLID (DarkGreen) */
            color: #FFFFFF !important; /* TEKS PUTIH */
            
            padding: 12px 0;
            border-radius: 20px;
            
            font-size: 2rem;
            font-weight: 900;
            text-align: center;
            white-space: nowrap; /* WAJIB 1 BARIS */
            overflow: hidden; text-overflow: ellipsis;
            
            box-shadow: 0 5px 15px rgba(0,0,0,0.3);
            z-index: 400;
            display: none; 
            border: 2px solid #FFF;
        }
        /* Pastikan muncul di T2 */
        body.layout-t2 .ramadan-box { display: block; }
        body.layout-t3 .ramadan-box { display: none; } 

        /* ... CSS Footer & Animasi ... */
        .alamat-running span { display: inline-block; padding-left: 100%; animation: scroll-alamat linear infinite; }
        @keyframes scroll-alamat { 0% { transform: translateX(0); } 100% { transform: translateX(-100%); } }
        .date-always-run { display: inline-block; padding-left: 100%; animation: scroll-left 12s linear infinite; }

        body.layout-t2 .prayer-container { background-color: var(--t2-bg-color); border-radius: var(--t2-radius) var(--t2-radius) 0 0; padding: 0; margin-bottom: 0; overflow: hidden; }
        body.layout-t2 .prayer-card { background: transparent !important; color: var(--t2-text-color); border-right: 1px solid rgba(0,0,0,0.1); padding-top: 25px; position: relative; }
        body.layout-t2 .prayer-card::before { content: ''; position: absolute; top: 0; left: 0; width: 100%; height: 15px; }
        
        body.layout-t2 #card-imsak::before   { background: #444; }
        body.layout-t2 #card-shubuh::before  { background: #1E90FF; }
        body.layout-t2 #card-syuruq::before  { background: #FF8C00; }
        body.layout-t2 #card-dhuha::before   { background: #20B2AA; }
        body.layout-t2 #card-dzuhur::before  { background: #FFD700; }
        body.layout-t2 #card-ashar::before   { background: #32CD32; }
        body.layout-t2 #card-maghrib::before { background: #FF2400; }
        body.layout-t2 #card-isya::before    { background: #C300FF; }
        body.layout-t2 .p-line { background-color: #000; height: 3px; width: 85%; }
        
        body.layout-t2 .running-text-box { background: rgba(0, 0, 0, 0.6); border-top: none; color: #FFF; text-shadow: 1px 1px 2px #000; }
        body.layout-t2 .prayer-card.active-prayer { color: #FFF !important; border-radius: 0; transform: scale(1); z-index: 1; }
        body.layout-t2 .prayer-card.active-prayer::before { display: none; }
        body.layout-t2 #card-imsak.active-prayer   { background-color: #444 !important; }
        body.layout-t2 #card-shubuh.active-prayer  { background-color: #1E90FF !important; }
        body.layout-t2 #card-syuruq.active-prayer  { background-color: #FF8C00 !important; }
        body.layout-t2 #card-dhuha.active-prayer   { background-color: #20B2AA !important; }
        body.layout-t2 #card-dzuhur.active-prayer  { background-color: #FFD700 !important; }
        body.layout-t2 #card-ashar.active-prayer   { background-color: #32CD32 !important; }
        body.layout-t2 #card-maghrib.active-prayer { background-color: #FF2400 !important; }
        body.layout-t2 #card-isya.active-prayer    { background-color: #C300FF !important; }
        
        #t2-date-box { display: none; }

        /* ========================
           TEMPLATE 3 (FINAL: SQUARE HEADER, PLAIN TEXT, ROBUST FULLSCREEN)
           ======================== */
        
        /* 1. HEADER T3 (PUTIH BERSIH, SIKU, GARIS BAWAH HITAM) */
        body.layout-t3 .header-content {
            position: fixed; top: 0; left: 0; width: 100%; z-index: 500;
            
            background-color: rgba(255, 255, 255, 1) !important; /* Putih Solid */
            
            padding: 0; 
            border-radius: 0 !important; /* Sudut Siku */
            
            /* REQUEST: Garis Bawah Hitam Tebal */
            border-bottom: 5px solid #000 !important; 
            
            box-shadow: 0 5px 15px rgba(0,0,0,0.1); 
            height: 180px; 
            display: flex; justify-content: space-between; align-items: center; 
            overflow: hidden;
        }
        
        /* Reset Background Anak Header */
        body.layout-t3 .time-info, 
        body.layout-t3 .masjid-info, 
        body.layout-t3 #t2-date-box {
            background: transparent !important; 
            box-shadow: none !important; 
            height: 100%; position: relative;
        }

        /* Layout Kolom Header */
        body.layout-t3 .time-info { order: 1; width: 25%; display: flex; flex-direction: column; align-items: center; justify-content: center; }
        body.layout-t3 .masjid-info { order: 2; width: 50%; display: flex; flex-direction: column; justify-content: center; text-align: center; padding: 0 10px; overflow: hidden; }
        body.layout-t3 #t2-date-box { order: 3; width: 25%; display: flex; flex-direction: column; align-items: center; justify-content: center; overflow: hidden; }

        /* Garis Pembatas Header */
        body.layout-t3 .time-info::after, body.layout-t3 .masjid-info::after {
            content: ''; position: absolute; right: 0; top: 10%; height: 80%; width: 3px; background-color: #000;
        }
        
        /* FONT JAM & NAMA (POLOS TANPA BAYANGAN) */
        body.layout-t3 .clock-big { 
            font-size: 7rem; color: #000 !important; font-weight: 900; margin: 0; line-height: 1; letter-spacing: -1px; 
            text-shadow: none !important; /* HAPUS BAYANGAN */
        }
        body.layout-t3 .masjid-info h1 { 
            font-size: 4rem; color: #000; font-weight: 900; margin: 0; line-height: 1.1; 
            white-space: normal; overflow: hidden; text-overflow: ellipsis; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; 
            text-shadow: none !important; /* HAPUS BAYANGAN */
        }
        body.layout-t3 .masjid-info h2 { 
            font-size: 2.5rem; color: #000; font-weight: 700; margin-top: 5px; white-space: nowrap; 
            text-shadow: none !important; 
        }
        body.layout-t3 #t2-date-running-container { font-size: 4rem; font-weight: 900; color: #000; text-align: center; text-shadow: none !important; }
        body.layout-t3 .hijri-row { font-size: 3rem; color: #000; font-weight: 800; margin-top: 5px; text-shadow: none !important; }
        body.layout-t3 .time-info .date-container { display: none !important; }

        /* 2. MEDIA CONTAINER (DEFAULT: 75% DI KANAN) */
        body.layout-t3 .media-container {
            top: 180px !important;      
            left: 25% !important;       
            width: 75% !important;      
            height: calc(100vh - 180px - 60px) !important; 
            z-index: 0; background: #000;
            transition: all 0.5s ease;
        }
        body.layout-t3 .media-item { object-fit: cover; } 

        /* --- LOGIC FULLSCREEN T3 (SAAT KEUANGAN / HIDE UI) --- */
        /* Class ini ditambahkan via JS saat fase 2 & 3 */
        body.layout-t3.is-fullscreen .media-container {
            top: 0 !important;
            left: 0 !important;
            width: 100vw !important;
            height: 100vh !important;
            z-index: 0;
        }
        /* Geser sidebar & header keluar layar */
        body.layout-t3.is-fullscreen .prayer-container { left: -25% !important; opacity: 0; }
        body.layout-t3.is-fullscreen .header-content { top: -180px !important; opacity: 0; }

        /* 3. JADWAL SHOLAT VERTIKAL (KIRI 25% - PUTIH) */
        body.layout-t3 .prayer-container {
            position: fixed; top: 180px; left: 0; width: 25%; height: calc(100vh - 180px - 60px);
            display: flex; flex-direction: column; 
            background-color: #FFFFFF !important; 
            border-right: 2px solid #ddd;
            padding: 0; margin: 0; overflow: hidden;
            grid-template-columns: none !important;
            transition: all 0.5s ease;
        }

        body.layout-t3 .prayer-card {
            flex: 1; display: flex; flex-direction: row; justify-content: space-between; align-items: center;
            padding: 0 25px; border-bottom: 1px solid rgba(0,0,0,0.1); border-right: none !important; position: relative;
            background: #FFFFFF !important; color: #000 !important;
        }
        /* Reset ID Warna ke Putih */
        body.layout-t3 #card-imsak, body.layout-t3 #card-shubuh, body.layout-t3 #card-syuruq, body.layout-t3 #card-dhuha,
        body.layout-t3 #card-dzuhur, body.layout-t3 #card-ashar, body.layout-t3 #card-maghrib, body.layout-t3 #card-isya {
            background-color: #FFFFFF !important;
        }

        body.layout-t3 .p-label { font-size: 3rem; font-weight: 800; order: 1; margin: 0; }
        body.layout-t3 .p-time  { font-size: 4rem; font-weight: 900; order: 2; letter-spacing: -1px; }
        body.layout-t3 .p-line  { display: none; } 

        /* Strip Warna Kiri */
        body.layout-t3 .prayer-card::after { content: ''; position: absolute; left: 0; top: 0; height: 100%; width: 15px; }
        body.layout-t3 #card-imsak::after   { background: #444; }
        body.layout-t3 #card-shubuh::after  { background: #1E90FF; }
        body.layout-t3 #card-syuruq::after  { background: #FF8C00; }
        body.layout-t3 #card-dhuha::after   { background: #20B2AA; }
        body.layout-t3 #card-dzuhur::after  { background: #FFD700; }
        body.layout-t3 #card-ashar::after   { background: #32CD32; }
        body.layout-t3 #card-maghrib::after { background: #FF2400; }
        body.layout-t3 #card-isya::after    { background: #C300FF; }
        body.layout-t3 .prayer-card::before { display: none; } 

        /* Highlight Aktif (Full Warna) */
        body.layout-t3 .prayer-card.active-prayer { color: #FFF !important; z-index: 2; box-shadow: 0 5px 15px rgba(0,0,0,0.3); border-bottom: none; }
        body.layout-t3 #card-imsak.active-prayer   { background-color: #444 !important; }
        body.layout-t3 #card-shubuh.active-prayer  { background-color: #1E90FF !important; }
        body.layout-t3 #card-syuruq.active-prayer  { background-color: #FF8C00 !important; }
        body.layout-t3 #card-dhuha.active-prayer   { background-color: #20B2AA !important; }
        body.layout-t3 #card-dzuhur.active-prayer  { background-color: #FFD700 !important; }
        body.layout-t3 #card-ashar.active-prayer   { background-color: #32CD32 !important; }
        body.layout-t3 #card-maghrib.active-prayer { background-color: #FF2400 !important; }
        body.layout-t3 #card-isya.active-prayer    { background-color: #C300FF !important; }
        body.layout-t3 .prayer-card.active-prayer::after { display: none; }

        /* 4. RUNNING TEXT */
        body.layout-t3 .running-text-box {
            position: fixed; bottom: 0; left: 0; width: 100%; height: 60px;
            background: rgba(0, 0, 0, 0.6); 
            display: flex; align-items: center; border-top: 2px solid #FFD700; z-index: 500;
        }
        body.layout-t3 #running-text { font-size: 2.5rem; margin-top: -5px; color: #FFF; text-shadow: 1px 1px 2px #000; }

        /* 5. KOORDINAT */
        body.layout-t3 .coordinate-box {
            top: auto; bottom: 70px; right: 20px; left: auto;
            text-align: right; background: transparent !important; 
            padding: 0; z-index: 100;
        }
        body.layout-t3 #lat-display, body.layout-t3 #long-display, body.layout-t3 #tz-display {
            font-size: 1.2rem; color: #FFF; font-weight: bold; text-shadow: 2px 2px 4px #000;
        }
        body.layout-t3 .custom-coord-text { font-size: 1.3rem; margin-top: 2px; color: #FFD700; text-shadow: 2px 2px 4px #000; }

        /* 1. AKTIFKAN KOTAK RAMADHAN DI T3 */
        body.layout-t3 .ramadan-box { 
            display: block !important; 
            /* Sesuaikan posisi jika perlu agar tidak tabrakan dengan garis header */
            top: 190px; 
            right: 10px;
        }

        /* KOTAK HITUNG MUNDUR SHOLAT (MERAH) - KHUSUS T3 */
        .t3-countdown-box {
            position: fixed;
            bottom: 70px; /* Di atas running text */
            left: 26%;    /* Di sebelah kanan sidebar jadwal (25% + 1%) */
            
            background-color: #D50000 !important; /* MERAH SOLID */
            color: #FFFFFF !important; /* TEKS PUTIH */
            
            padding: 10px 25px;
            border-radius: 10px;
            
            font-size: 2.2rem; /* Ukuran Font */
            font-weight: 900;
            white-space: nowrap;
            text-transform: uppercase;
            
            box-shadow: 0 5px 15px rgba(0,0,0,0.5);
            z-index: 500;
            
            display: none; /* Default Sembunyi */
            border: 2px solid #FFF;
        }

        /* PAKSA TAMPIL DI LAYOUT T3 */
        body.layout-t3 .t3-countdown-box { display: block !important; }
        
        /* SEMBUNYIKAN DI LAYOUT LAIN */
        body.layout-t1 .t3-countdown-box,
        body.layout-t2 .t3-countdown-box { display: none !important; }

        /* =========================================
           REVISI V2: EFEK STARFIELD WARP (TIMELAPSE PADAT)
           ========================================= */
        #starfield-container {
            position: absolute;
            top: 0; left: 0; width: 100%; height: 100%;
            perspective: 1000px;
            z-index: 0;
            overflow: hidden;
            pointer-events: none;
            /* Tambahkan background gradient tipis agar tidak hitam pekat */
            background: radial-gradient(ellipse at bottom, #1B2735 0%, #090A0F 100%);
        }

        .intro-content {
            position: relative;
            z-index: 2 !important; 
        }

        .star {
            position: absolute;
            top: 50%; left: 50%;
            background: #fff;
            border-radius: 50%;
            opacity: 0;
            box-shadow: 0 0 4px rgba(255, 255, 255, 0.8);
            will-change: transform, opacity;
            /* Default animation (akan ditimpa oleh class size) */
            animation: warp 1.5s linear infinite;
        }

        /* VARIASI UKURAN & KECEPATAN AGAR TERASA DALAM */
        .s-small { 
            width: 1px; height: 1px; 
            animation-duration: 2s; /* Bintang jauh bergerak lebih lambat */
            opacity: 0.5;
        }
        .s-medium { 
            width: 2px; height: 2px; 
            animation-duration: 1.5s; 
            opacity: 0.8;
        }
        .s-large { 
            width: 3px; height: 3px; 
            animation-duration: 1s; /* Bintang dekat bergerak sangat cepat */
            box-shadow: 0 0 8px rgba(255, 255, 255, 1); /* Lebih bersinar */
            opacity: 1;
        }

        @keyframes warp {
            0% {
                /* Mulai dari jauh sekali */
                transform: translate3d(var(--x), var(--y), -2000px) scale(0.1);
                opacity: 0;
            }
            5% {
                opacity: var(--target-opacity, 0.8); /* Muncul cepat */
            }
            100% {
                /* Bergerak ke depan sampai melewati layar */
                transform: translate3d(calc(var(--x) * 5), calc(var(--y) * 5), 800px) scale(4);
                opacity: 0;
            }
        }

        /* =========================================
           STYLE STANDBY MODE (22:00 - 03:00)
           ========================================= */
        #standby-overlay {
            position: fixed;
            top: 0; left: 0;
            width: 100vw; height: 100vh;
            background-color: #000000; /* Layar Hitam Pekat */
            z-index: 9999; /* Paling atas menutupi semua */
            display: none; /* Default sembunyi */
            align-items: flex-end;
            justify-content: flex-end;
        }

        .standby-info {
            margin: 0 30px 30px 0;
            color: #FFFFFF;
            font-size: 1.2rem;
            font-weight: bold;
            font-family: 'Courier New', monospace;
            letter-spacing: 2px;
            opacity: 0.7;
        }
    </style>
</head>
<body>

    <!-- LAYER STANDBY MODE -->
    <div id="standby-overlay">
        <div class="standby-info">STANDBY 22:00-03:00</div>
    </div>
    
    <div class="media-container">
        <img id="bg-image" class="media-item active" src="media/bgutama.jpg" alt="Background" onerror="this.style.backgroundColor='#333'; console.log('Gambar error');">
        <video id="bg-video" class="media-item" muted playsinline></video>
        <div class="overlay" id="main-overlay"></div>
    </div>

    <div id="intro-overlay" onclick="startSystem()">
        <div class="intro-content">
            <div class="islamic-icon"><div class="crescent-moon"></div><div class="star-shape">★</div></div>
            <div class="bismillah">بِسْمِ اللهِ الرَّحْمٰنِ الرَّحِيْمِ</div>
            <h1 class="intro-title">JWS TV MICROBAN <span class="version">PRO</span></h1>
            <div class="loading-bar-container"><div class="loading-bar"></div></div>
            <div class="loading-text">Memuat Sistem...</div>
            <div class="click-hint">©MICROBAN JWS TV 2026 V1.0</div>
        </div>
    </div>

    <div id="finance-overlay">
        <h1 class="fin-title">LAPORAN KEUANGAN</h1>
        <h2 class="fin-subtitle">BULAN <span id="fin-month">...</span> TAHUN <span id="fin-year">...</span></h2>
        
        <!-- TAMBAHAN: INDIKATOR HALAMAN TERPISAH -->
        <div class="fin-page-info">HAL <span id="fin-page-curr">1</span>/<span id="fin-page-total">1</span></div>
        
        <div class="fin-table-container">
            <table class="fin-table">
                <thead>
                    <tr>
                        <th width="5%">NO</th>
                        <th width="15%">TANGGAL</th>
                        <th width="35%">KETERANGAN</th>
                        <th width="15%">MASUK</th>
                        <th width="15%">KELUAR</th>
                        <th width="15%">SALDO</th>
                    </tr>
                </thead>
                <tbody id="fin-body">
                    </tbody>
                <tfoot class="fin-tfoot">
                    <tr>
                        <td colspan="3" style="text-align:center">TOTAL AKHIR</td>
                        <td id="fin-total-in" class="col-money">0</td>
                        <td id="fin-total-out" class="col-money">0</td>
                        <td id="fin-grand-total" class="col-money">0</td>
                    </tr>
                </tfoot>
            </table>
        </div>
    </div>

    <div id="activities-overlay">
        <h1 class="act-title">KEGIATAN KEAGAMAAN</h1>
        <div class="act-container" id="act-list-container"></div>
        <div class="act-page-info">HAL <span id="act-page-curr">1</span>/<span id="act-page-total">1</span></div>
    </div>

    <div id="alert-overlay">
        <div class="alert-box" id="alert-box-content">
            <h1 class="alert-title" id="alert-text">ADZAN</h1>
            <h2 class="alert-subtitle" id="alert-subtext">MAGHRIB</h2>
        </div>
    </div>

    <div class="top-section" id="ui-top">
        <div class="header-content">
            <div class="masjid-info">
                <h1 id="nama-masjid">MASJID DEFAULT</h1>
                <h2 id="alamat-masjid">Menunggu Data...</h2>
            </div>
            
            <div class="time-info">
                <div class="clock-big" id="jam-digital">00:00:00</div>
                <div class="date-container">
                    <span id="date-line-1" class="date-line">...</span>
                    <span id="date-line-2" class="date-line">...</span>
                    <div class="date-line hijri-row"><span id="h-year">...</span><span id="h-month">...</span><span id="h-day">...</span></div>
                </div>
            </div>

            <div id="t2-date-box">
                <div id="t2-date-running-container">
                    <span id="t2-date-text" class="date-always-run">LOADING...</span>
                </div>
                
                <div class="date-line hijri-row">
                    <span id="t2-h-year">...</span>
                    <span id="t2-h-month">...</span>
                    <span id="t2-h-day">...</span>
                </div>
            </div>    
        </div>

        <div id="ramadan-countdown" class="ramadan-box">
            LOADING...
        </div>

        <div class="coordinate-box">
            <div id="lat-display">Latitude: ...</div><div id="long-display">Longitude: ...</div>
            <div id="tz-display">Time Zone: ...</div>
            <div class="custom-coord-text">JWS TV by MICROBAN</div>
        </div>
    </div>

    <div id="t3-prayer-countdown" class="t3-countdown-box ui-hidden">
    MEMUAT JADWAL...
</div>

    <div class="bottom-section" id="ui-bottom">
        <div class="prayer-container">
            <div class="prayer-card" id="card-imsak" data-color="#444"><span class="p-label">IMSAK</span> <div class="p-line"></div> <span class="p-time" id="t-imsak">--:--</span></div>
            <div class="prayer-card" id="card-shubuh" data-color="#00BFFF"><span class="p-label">SUBUH</span> <div class="p-line"></div> <span class="p-time" id="t-subuh">--:--</span></div>
            <div class="prayer-card" id="card-syuruq" data-color="#FF8C00"><span class="p-label">SYURUQ</span> <div class="p-line"></div> <span class="p-time" id="t-syuruq">--:--</span></div>
            <div class="prayer-card" id="card-dhuha" data-color="#20B2AA"><span class="p-label">DHUHA</span> <div class="p-line"></div> <span class="p-time" id="t-dhuha">--:--</span></div>
            <div class="prayer-card" id="card-dzuhur" data-color="#FFD700"><span class="p-label">DZUHUR</span> <div class="p-line"></div> <span class="p-time" id="t-dzuhur">--:--</span></div>
            <div class="prayer-card" id="card-ashar" data-color="#32CD32"><span class="p-label">ASHAR</span> <div class="p-line"></div> <span class="p-time" id="t-ashar">--:--</span></div>
            <div class="prayer-card" id="card-maghrib" data-color="#FF2400"><span class="p-label">MAGHRIB</span> <div class="p-line"></div> <span class="p-time" id="t-maghrib">--:--</span></div>
            <div class="prayer-card" id="card-isya" data-color="#1E90FF"><span class="p-label">ISYA</span> <div class="p-line"></div> <span class="p-time" id="t-isya">--:--</span></div>
        </div>
        <div class="running-text-box">
            <div id="running-text">Loading...</div>
        </div>
    </div>

    <script>
    var prayTimes = new function() {
        var calcMethod = 'singapore'; var setting = { imsak: '10 min', dhuhr: '0 min', asr: 'Standard', highLats: 'NightMiddle' }; var timeFormat = '24h'; var invalidTime = '-----'; var numIterations = 1; var offset = {}; var lat, lng, elv, timeZone, jDate;
        var methods = { MWL: { name: 'Muslim World League', params: { fajr: 18, isha: 17 } }, ISNA: { name: 'Islamic Society of North America', params: { fajr: 15, isha: 15 } }, Egypt: { name: 'Egyptian General Authority of Survey', params: { fajr: 19.5, isha: 17.5 } }, Makkah: { name: 'Umm Al-Qura University', params: { fajr: 18.5, isha: '90 min' } }, Karachi: { name: 'University of Islamic Sciences, Karachi', params: { fajr: 18, isha: 18 } }, Tehran: { name: 'Institute of Geophysics, Tehran', params: { fajr: 17.7, isha: 14, maghrib: 4.5, midnight: 'Jafari' } }, Jafari: { name: 'Shia Ithna-Ashari', params: { fajr: 16, isha: 14, maghrib: 4, midnight: 'Jafari' } }, Singapore: { name: 'Singapore', params: { fajr: 20, isha: 18 } } };
        function dtr(d) { return (d * Math.PI) / 180.0; } function rtd(r) { return (r * 180.0) / Math.PI; } function sin(d) { return Math.sin(dtr(d)); } function cos(d) { return Math.cos(dtr(d)); } function tan(d) { return Math.tan(dtr(d)); } function arccos(d) { return rtd(Math.acos(d)); } function arctan2(y, x) { return rtd(Math.atan2(y, x)); } function fix(a, b) { a = a - b * (Math.floor(a / b)); return (a < 0) ? a + b : a; } function fixHour(a) { return fix(a, 24); }
        function computeTime(G, t) { var D = sunPosition(jDate + t); var Z = midDay(t); var V = ((1 / 15) * arccos((-sin(G) - sin(D.declination) * sin(lat)) / (cos(D.declination) * cos(lat)))); return Z + (G > 90 ? -V : V); }
        function midDay(t) { var T = equationOfTime(jDate + t); return fixHour(12 - T); }
        function sunPosition(jd) { var D = jd - 2451545.0; var g = fix(357.529 + 0.98560028 * D, 360); var q = fix(280.459 + 0.98564736 * D, 360); var L = fix(q + 1.915 * sin(g) + 0.020 * sin(2 * g), 360); var e = 23.439 - 0.00000036 * D; var RA = arctan2(cos(e) * sin(L), cos(L)) / 15; var eqt = q / 15 - fixHour(RA); var decl = rtd(Math.asin(sin(e) * sin(L))); return { declination: decl, equation: eqt }; }
        function equationOfTime(jd) { return sunPosition(jd).equation; }
        function julian(year, month, day) { if (month <= 2) { year -= 1; month += 12; } var A = Math.floor(year / 100); var B = 2 - A + Math.floor(A / 4); return Math.floor(365.25 * (year + 4716)) + Math.floor(30.6001 * (month + 1)) + day + B - 1524.5; }
        function computePrayerTimes(times) { times = dayPortion(times); var imsak = computeTime(180 - 20, times.imsak); var fajr = computeTime(180 - 20, times.fajr); var sunrise = computeTime(180 - 0.833, times.sunrise); var dhuhr = midDay(times.dhuhr); var asr = computeAsr(1, times.asr); var sunset = computeTime(0.833, times.sunset); var maghrib = computeTime(0.833, times.maghrib); var isha = computeTime(18, times.isha); return { imsak: imsak, fajr: fajr, sunrise: sunrise, dhuhr: dhuhr, asr: asr, sunset: sunset, maghrib: maghrib, isha: isha }; }
        function computeAsr(step, t) { var D = sunPosition(jDate + t); var G = -rtd(Math.atan(1 / (step + tan(Math.abs(lat - D.declination))))); return computeTime(G, t); }
        function dayPortion(times) { for (var i in times) times[i] /= 24; return times; }
        this.getTimes = function(date, coords, timezone, dst, format) { lat = 1 * coords[0]; lng = 1 * coords[1]; elv = 0; if (date.constructor === Date) date = [date.getFullYear(), date.getMonth() + 1, date.getDate()]; timeZone = 1 * timezone; jDate = julian(date[0], date[1], date[2]) - lng / (15 * 24); return this.compute(date); };
        this.compute = function(date) { var times = { imsak: 5, fajr: 5, sunrise: 6, dhuhr: 12, asr: 13, sunset: 18, maghrib: 18, isha: 18 }; for (var i = 1; i <= numIterations; i++) times = computePrayerTimes(times); times = this.adjustTimes(times); return this.modifyFormats(times); };
        this.adjustTimes = function(times) { for (var i in times) times[i] += timeZone - lng / 15; times.imsak = times.fajr - 10 / 60; return times; };
        this.modifyFormats = function(times) { for (var i in times) times[i] = this.getFormattedTime(times[i], timeFormat); return times; };
        this.getFormattedTime = function(time, format) { if (isNaN(time)) return invalidTime; time = fixHour(time + 0.5 / 60); var hours = Math.floor(time); var minutes = Math.floor((time - hours) * 60); var hour = (hours < 10 ? '0' + hours : hours); return hour + ':' + (minutes < 10 ? '0' + minutes : minutes); };
    }();
    </script>

    <script>
        var settings = { nama_masjid: "MASJID RAYA", alamat: "Loading...", latitude: -7.7956, longitude: 110.3695, timezone: 7, mode: "auto", clock_mode: "auto", running_texts: [], hijri_adjust: 0, esp_ip: "0.0.0.0", manual_date: "2024-01-01", manual_time: "12:00", manual_prayers: {}, iqomah_timers: {}, audio_settings: {}, design_template: 1 };
        var financeData = { month: "-", year: "-", items: [] };

        var countdownTimer = null; // <--- WAJIB DITAMBAHKAN AGAR TIDAK ERROR

        var activitiesData = { items: [] }; 
        var activitiesInterval = null; 
        var timerActShow = null; 
        var timerActHide = null;

        var lastManualData = "";
        var hasSyncedDefaults = false;

        var currentTextIndex = 0; var clockOffset = 0; 
        var isAdzan = false; var isOverlayActive = false; 
        var isFinanceActive = false; // Flag khusus laporan keuangan
        var hasShownFinanceThisLoop = false; // Flag agar hanya muncul sekali per loop

        var mediaPlaylist = []; var mediaIndex = 0; var mediaTimeout = null;

        var timerFinShow = null; 
        var timerFinHide = null;
        var financeInterval = null;

        const audioCtx = new (window.AudioContext || window.webkitAudioContext)();
        var mp3Player = new Audio();
        var isMurottalPlaying = false;
        
        function startSystem() {
            if(audioCtx.state==='suspended') audioCtx.resume();
            document.getElementById('intro-overlay').classList.add('hidden');
            if(mediaPlaylist.length===0) { 
                 mediaPlaylist=[{type:'image',url:'media/bgutama.jpg'}, {type:'video',url:'media/videoutama.mp4'}]; 
            }
            playNextMedia();
        }

        // =======================================================
        // LOGIKA PLAYLIST & DURASI DINAMIS (URUTAN FIX)
        // =======================================================
        function playNextMedia() {
            // 1. Bersihkan Semua Timer & Interval Sebelumnya
            if(mediaTimeout) clearTimeout(mediaTimeout);
            if(timerFinShow) clearTimeout(timerFinShow);
            if(timerFinHide) clearTimeout(timerFinHide);
            if(timerActShow) clearTimeout(timerActShow); // Tambahan
            if(timerActHide) clearTimeout(timerActHide); // Tambahan
            if(financeInterval) clearInterval(financeInterval); 
            if(activitiesInterval) clearInterval(activitiesInterval); // Tambahan

            // 2. KONDISI AWAL (PHASE 1): MENIT 0-1 -> UI TAMPIL
            hideFinanceOverlayOnly(); 
            hideActivitiesOverlayOnly(); // Tambahan
            toggleUI(true); 

            // 3. Cek Playlist
            if (!mediaPlaylist || mediaPlaylist.length === 0) { 
                showImage("media/bgutama.jpg"); 
                mediaTimeout = setTimeout(playNextMedia, 10000); 
                return; 
            }
            if (mediaIndex >= mediaPlaylist.length) { mediaIndex = 0; }
            
            var item = mediaPlaylist[mediaIndex];
            
            if (item.type === 'video') {
                showVideo(item.url); 
                toggleUI(true); 
            } else {
                showImage(item.url);
                
                // --- A. HITUNG DURASI KEUANGAN ---
                var totalDataFin = financeData.items.length;
                var totalPagesFin = Math.ceil(totalDataFin / 8) || 1;
                
                // --- B. HITUNG DURASI KEGIATAN (Max 5 per halaman) ---
                var totalDataAct = activitiesData.items.length || 0;
                var totalPagesAct = Math.ceil(totalDataAct / 5) || 1;
                if (totalDataAct === 0) totalPagesAct = 0; // Skip jika kosong

                // --- C. ATUR DURASI TIAP FASE ---
                var durUI = 60000;                     // Fase 1: UI Standar (1 Menit)
                var durFin = totalPagesFin * 60000;    // Fase 2: Laporan Keuangan
                var durAct = totalPagesAct * 60000;    // Fase 3: Kegiatan Keagamaan
                var durFull = 60000;                   // Fase 4: Fullscreen Foto

                // --- D. URUTAN TIMER ---

                // 1. Tampilkan Laporan Keuangan (Setelah UI selesai)
                timerFinShow = setTimeout(() => {
                    showFinanceReport(totalPagesFin); 
                }, durUI); 

                // 2. Sembunyikan Keuangan & TAMPILKAN KEGIATAN (Jika ada data)
                var timeEndFin = durUI + durFin;
                
                timerActShow = setTimeout(() => {
                    hideFinanceOverlayOnly(); 
                    if (totalDataAct > 0) {
                        showActivitiesReport(totalPagesAct); 
                    }
                }, timeEndFin);

                // 3. Sembunyikan Kegiatan & Masuk Fullscreen
                var timeEndAct = durUI + durFin + durAct;

                timerActHide = setTimeout(() => {
                    hideActivitiesOverlayOnly(); 
                    toggleUI(false);             
                }, timeEndAct);

                // 4. Pindah ke Media Berikutnya
                var timeNext = durUI + durFin + durAct + durFull;
                
                mediaTimeout = setTimeout(() => {
                    toggleUI(true); 
                    mediaIndex++; 
                    playNextMedia(); 
                }, timeNext); 
            }
        }

        // Tampilkan Overlay Laporan dengan Mode Slide Per Menit
        function showFinanceReport(totalPages) {
            isFinanceActive = true;
            
            // Matikan UI Utama
            var uiElements = document.querySelectorAll('#ui-top, #ui-bottom, #t3-prayer-countdown, #ramadan-countdown');
            uiElements.forEach(el => { el.classList.add('ui-hidden'); });
            
            // Aktifkan Mode Fullscreen di Body (Template 3)
            document.body.classList.add('is-fullscreen');
            
            // Tampilkan Overlay Laporan
            var overlay = document.getElementById('finance-overlay');
            overlay.classList.add('show');
            overlay.style.visibility = 'visible';
            overlay.style.opacity = '1';
            
            // 1. Render Footer Total (Sekali saja di awal)
            renderFinanceFooter();

            // 2. Tampilkan Halaman 1 Langsung
            var currentPage = 1;
            renderFinancePage(currentPage, totalPages); 

            // 3. Atur Interval Ganti Halaman (Jika lebih dari 1 halaman)
            if (totalPages > 1) {
                if(financeInterval) clearInterval(financeInterval);
                
                financeInterval = setInterval(() => {
                    currentPage++;
                    // Reset ke 1 jika sudah habis (looping), meski nanti akan di-cut timer utama
                    if (currentPage > totalPages) currentPage = 1; 
                    renderFinancePage(currentPage, totalPages);
                }, 60000); // Ganti halaman tiap 1 menit
            }
        }

        // Sembunyikan Overlay
        function hideFinanceOverlayOnly() {
            isFinanceActive = false;
            if(financeInterval) clearInterval(financeInterval); // Stop slide halaman
            
            var overlay = document.getElementById('finance-overlay');
            overlay.classList.remove('show');
            overlay.style.visibility = 'hidden';
            overlay.style.opacity = '0';
        }

        // =========================================================
        // 2. LOGIKA PEMUTAR VIDEO (FIX: LANGSUNG NEXT SAAT SELESAI)
        // =========================================================
        function showVideo(url) {
            // Sembunyikan Image
            imgEl.classList.remove('active'); 
            imgEl.style.display = 'none'; 
            
            // Setup URL Video
            var safeUrl = (url.startsWith('media/') || url.startsWith('/media/')) ? url : 'media/' + url;
            vidEl.src = safeUrl; 
            vidEl.style.display = 'block'; 
            vidEl.classList.add('active'); 
            vidEl.muted = true; 
            vidEl.load(); 

            // Coba Play Video
            vidEl.oncanplay = function() { 
                var playPromise = vidEl.play(); 
                if (playPromise !== undefined) { 
                    playPromise.then(_ => {}).catch(error => { 
                        console.log("Video Error/Autoplay Blocked: " + error);
                        // Jika video gagal play, paksa skip setelah 3 detik
                        mediaTimeout = setTimeout(() => {
                            mediaIndex++;
                            playNextMedia();
                        }, 3000); 
                    }); 
                } 
            };
            
            // --- EVENT SAAT VIDEO SELESAI (FIXED) ---
            // Hapus logika 'isFinanceActive' agar tidak looping/stuck.
            // Pokoknya video selesai -> Lanjut Next.
            vidEl.onended = function() { 
                mediaIndex++; 
                playNextMedia(); 
            };
            
            // Jika file rusak/error -> Lanjut Next
            vidEl.onerror = function() { 
                console.log("Video File Error");
                mediaIndex++; 
                playNextMedia(); 
            };
        }

        function showImage(url) {
            vidEl.pause(); vidEl.classList.remove('active'); vidEl.style.display = 'none';
            var safeUrl = (url.startsWith('media/') || url.startsWith('/media/')) ? url : 'media/' + url;
            imgEl.src = safeUrl;
            imgEl.style.display = 'block'; 
            imgEl.classList.add('active'); 
        }

        // A. Render Footer (Total Keseluruhan Data)
        function renderFinanceFooter() {
            document.getElementById('fin-month').innerText = financeData.month || "-";
            document.getElementById('fin-year').innerText = financeData.year || "-";

            var totalMasuk = 0, totalKeluar = 0, saldoAkhir = 0;
            
            // Hitung total dari SEMUA data
            financeData.items.forEach(item => {
                var m = parseInt(item.in) || 0; 
                var k = parseInt(item.out) || 0;
                totalMasuk += m; 
                totalKeluar += k;
                saldoAkhir += (m - k);
            });

            document.getElementById('fin-total-in').innerText = formatRupiah(totalMasuk);
            document.getElementById('fin-total-out').innerText = formatRupiah(totalKeluar);
            document.getElementById('fin-grand-total').innerText = formatRupiah(saldoAkhir);
        }

        // B. Render Isi Tabel Per Halaman (Pagination)
        function renderFinancePage(page, totalPages) {
            var itemsPerPage = 8;
            var startIndex = (page - 1) * itemsPerPage;
            var endIndex = startIndex + itemsPerPage;
            
            // Ambil hanya 10 data untuk halaman ini
            var pageData = financeData.items.slice(startIndex, endIndex);
            var tbody = document.getElementById('fin-body'); 
            tbody.innerHTML = "";
            
            // HITUNG SALDO BERJALAN
            var currentRunningSaldo = 0;
            for(var i=0; i<startIndex; i++) {
                var preItem = financeData.items[i];
                currentRunningSaldo += ((parseInt(preItem.in)||0) - (parseInt(preItem.out)||0));
            }

            // Render Baris
            pageData.forEach((item, idx) => {
                var m = parseInt(item.in) || 0; 
                var k = parseInt(item.out) || 0;
                
                currentRunningSaldo += (m - k); 
                
                var realIndex = startIndex + idx + 1; 

                var row = `<tr>
                    <td class="col-center">${realIndex}</td>
                    <td class="col-center">${item.date}</td>
                    <td>${item.desc}</td>
                    <td class="col-money">${formatRupiah(m)}</td>
                    <td class="col-money">${formatRupiah(k)}</td>
                    <td class="col-money">${formatRupiah(currentRunningSaldo)}</td>
                </tr>`;
                tbody.innerHTML += row;
            });

            // --- REVISI: UPDATE TEXT TERPISAH (TIDAK GANGGU SUBTITLE) ---
            
            // 1. Pastikan Subtitle Bersih (Hanya Bulan & Tahun)
            document.getElementById('fin-month').innerText = financeData.month;
            document.getElementById('fin-year').innerText = financeData.year;
            
            // 2. Update Kotak Halaman di Pojok Kanan
            document.getElementById('fin-page-curr').innerText = page;
            document.getElementById('fin-page-total').innerText = totalPages;
        }


        function formatRupiah(angka) {
            return new Intl.NumberFormat('id-ID', { style: 'currency', currency: 'IDR', minimumFractionDigits: 0 }).format(angka);
        }
        
        // --- DATA SYNC YANG DIPERBAIKI ---
        function syncData() { 
            fetch('/get_data?t=' + Date.now()).then(r=>r.json()).then(d=>{ 
                if(d.latitude) settings = d;

                applyDesign();
                
                var newPlStr = JSON.stringify(d.playlist); 
                var oldPlStr = JSON.stringify(mediaPlaylist); 
                
                if (d.playlist && newPlStr !== oldPlStr) { 
                    mediaPlaylist = d.playlist; 
                    mediaIndex = 0; 
                } else if (!mediaPlaylist || mediaPlaylist.length === 0) { 
                    mediaPlaylist = [{type:'image', url:'media/bgutama.jpg'}, {type:'video', url:'media/videoutama.mp4'}]; 
                    if(!mediaTimeout) playNextMedia(); 
                } 
                
                updateInfo(); 
                
                // --- PERBAIKAN LOGIKA JAM MANUAL ---
                // Kita tidak perlu lagi membandingkan string manual_date/time disini.
                // Cukup panggil calculateClockOffset(), server yang akan menentukan waktunya.
                calculateClockOffset();
                
            }).catch(e=>{}); 
            
            fetch('/get_finance?t=' + Date.now()).then(r=>r.json()).then(d=>{ if(d.month) financeData = d; }).catch(e=>{});
            fetch('/get_activities?t=' + Date.now()).then(r=>r.json()).then(d=>{ if(d.items) activitiesData = d; }).catch(e=>{});
        }
        // --- FUNGSI GANTI TEMPLATE (FIXED: TIDAK TIMPA STATUS FULLSCREEN) ---
    function applyDesign() {
        var t = parseInt(settings.design_template) || 1;
        
        // Hapus class layout lama tanpa menghapus class 'is-fullscreen'
        document.body.classList.remove("layout-t1", "layout-t2", "layout-t3");
        
        // Tambahkan class layout baru
        document.body.classList.add("layout-t" + t);
        
        // Logic Display Tanggal (T1 Hidden, T2/T3 Show)
        var dateBox = document.getElementById('t2-date-box');
        if(dateBox) {
            if(t === 1) dateBox.style.display = 'none';
            else dateBox.style.display = 'flex';
        }
    }

    // --- FUNGSI HIGHLIGHT SHOLAT (KHUSUS T2 & T3) - REVISI IMSAK/SYURUQ/DHUHA 1 MENIT ---
    function highlightNextPrayer(nowDate) {
        var t = parseInt(settings.design_template);
        if (t !== 2 && t !== 3) return; // Hanya untuk T2 & T3
        
        var nowHM = (nowDate.getHours() * 60) + nowDate.getMinutes();
        var cards = document.querySelectorAll('.prayer-card');
        cards.forEach(c => c.classList.remove('active-prayer'));
        
        var times = [];
        cards.forEach(c => {
            var tStr = c.getAttribute('data-time');
            // Pastikan data waktu valid
            if (tStr && tStr !== "--:--" && tStr !== "") {
                var p = tStr.split(':');
                var mVal = (parseInt(p[0]) * 60) + parseInt(p[1]);
                
                // Ambil label dan normalisasi
                var labelName = c.querySelector('.p-label').innerText.toLowerCase();
                if(labelName === 'shubuh') labelName = 'subuh';
                
                var activeWindow = 0; // Durasi aktif dalam MENIT

                // --- LOGIKA DURASI AKTIF ---
                // KELOMPOK 1: IMSAK, SYURUQ, DHUHA -> HANYA 1 MENIT
                if (labelName === 'imsak' || labelName === 'syuruq' || labelName === 'dhuha') {
                    activeWindow = 1; 
                } 
                // KELOMPOK 2: SHOLAT WAJIB -> ADZAN (4) + IQOMAH (Settingan)
                else {
                    if(nowDate.getDay() === 5 && labelName === 'dzuhur') labelName = 'jumat';
                    
                    var iqomahDur = 10; // Default
                    if(settings.iqomah_timers && settings.iqomah_timers[labelName]) {
                        iqomahDur = parseInt(settings.iqomah_timers[labelName]);
                    }
                    activeWindow = iqomahDur + 4; 
                }

                times.push({ 
                    el: c, 
                    start: mVal, 
                    end: mVal + activeWindow 
                });
            }
        });
        
        // --- PROSES SELEKSI HIGHLIGHT ---
        
        // 1. Cek Prioritas Utama: Apakah sekarang sedang masa "Aktif"?
        // (Entah itu 1 menit untuk Imsak, atau masa Iqomah untuk Sholat Wajib)
        var currentActive = times.find(t => nowHM >= t.start && nowHM < t.end);
        
        if (currentActive) {
            // JIKA YA: Kunci Highlight di waktu tersebut
            currentActive.el.classList.add('active-prayer');
        } else {
            // JIKA TIDAK: Cari sholat BERIKUTNYA (Waktu Mulai > Sekarang)
            var next = times.find(t => t.start > nowHM);
            
            if (next) {
                // Highlight sholat yang akan datang
                next.el.classList.add('active-prayer');
            } else {
                // Jika tidak ada 'next' (sudah lewat Isya), Highlight Imsak/Subuh besok
                if(times.length > 0) times[0].el.classList.add('active-prayer');
            }
        }
    }
    
        const imgEl = document.getElementById('bg-image');
        const vidEl = document.getElementById('bg-video');
        const overlayEl = document.getElementById('main-overlay');

        // Fungsi Toggle UI (Header, Footer, Sidebar, dan Kotak Tambahan)
        function toggleUI(show) {
            if(isFinanceActive) return; 
            
            // --- UPDATE: MENAMBAHKAN #t3-prayer-countdown DAN #ramadan-countdown AGAR IKUT HILANG ---
            const elements = document.querySelectorAll('.top-section, .bottom-section, .coordinate-box, .masjid-info, .time-info, #t3-prayer-countdown, #ramadan-countdown');
            
            elements.forEach(el => {
                if(show) { 
                    el.classList.remove('ui-hidden'); 
                    if(overlayEl) {
                        overlayEl.style.opacity = '1'; 
                        overlayEl.style.visibility = 'visible';
                    }
                    
                    // --- KEMBALI KE 75% (NORMAL) ---
                    document.body.classList.remove('is-fullscreen');
                } 
                else { 
                    el.classList.add('ui-hidden'); 
                    if(overlayEl) {
                        overlayEl.style.opacity = '0'; 
                        overlayEl.style.visibility = 'hidden';
                    }
                    
                    // --- JADI FULLSCREEN (FOTO/VIDEO ONLY) ---
                    document.body.classList.add('is-fullscreen');
                }
            });
        }

        // --- HELPER LAINNYA ---
        function getSecondsToPrayer(timeStr, nowObj) {
            var parts = timeStr.split(':');
            var h = parseInt(parts[0]); var m = parseInt(parts[1]);
            var pDate = new Date(nowObj.getTime());
            pDate.setHours(h); pDate.setMinutes(m); pDate.setSeconds(0); pDate.setMilliseconds(0);
            var diff = (pDate.getTime() - nowObj.getTime()) / 1000;
            return Math.floor(diff);
        }

        function checkMurottal(dateObj) {
            var prayers = ['subuh', 'dzuhur', 'ashar', 'maghrib', 'isya'];
            var day = dateObj.getDay(); if (day === 5) prayers[1] = 'jumat'; 
            prayers.forEach(p => {
                var domId = (p === 'jumat') ? 't-dzuhur' : 't-' + p; 
                var timeEl = document.getElementById(domId);
                if (timeEl) {
                    var pTime = timeEl.innerText;
                    var secondsLeft = getSecondsToPrayer(pTime, dateObj);
                    var triggerTime = 900; 
                    if (p === 'subuh') triggerTime = 598; // REVISI KHUSUS SUBUH (595 Detik)

                    if (secondsLeft === triggerTime && !isMurottalPlaying) {
                        var fileList = settings.audio_settings[p].murottal;
                        if (fileList && fileList !== 'off' && fileList.length > 0) {
                            triggerEsp('start');
                            setTimeout(function() { playMp3Sequence(fileList); }, 5000); 
                        }
                    }
                }
            });
        }

        // ... (SISANYA SAMA) ...
        function playBuzzer() { if(audioCtx.state==='suspended') audioCtx.resume(); function beep(t){ const o=audioCtx.createOscillator(); const g=audioCtx.createGain(); o.connect(g); g.connect(audioCtx.destination); o.type='square'; o.frequency.value=2000; g.gain.value=0.1; o.start(t); o.stop(t+1.5); } const n=audioCtx.currentTime; beep(n); beep(n+2.0); beep(n+4.0); }
        function playMp3(filename) { mp3Player.pause(); mp3Player.src = "/mp3/" + encodeURIComponent(filename); mp3Player.play().catch(e => console.log("Audio Error:", e)); }
        function stopMp3() {
            // Panggil endpoint Python untuk mematikan suara sistem
            fetch('/api_stop_audio').catch(e => console.log(e));
            
            isMurottalPlaying = false; 
            triggerEsp('stop'); 
        }
        function triggerEsp(action) { fetch('/proxy_esp?action=' + action).catch(e => {}); }
        function syncEspClock(dateObj) { var h = dateObj.getHours(); var m = dateObj.getMinutes(); var timeStr = (h<10?'0'+h:h) + ":" + (m<10?'0'+m:m); var d = dateObj.getDate(); var mo = dateObj.getMonth()+1; var y = dateObj.getFullYear(); var dateStr = (d<10?'0'+d:d) + "-" + (mo<10?'0'+mo:mo) + "-" + y; fetch('/proxy_esp_sync?time=' + timeStr + '&date=' + dateStr).catch(e=>{}); }
        function calculateClockOffset() { 
            fetch('/get_server_time').then(r=>r.json()).then(d=>{ 
                if(d.server_time) {
                    // Waktu Server (detik) dikurangi Waktu Browser Sekarang (ms)
                    // Ini memastikan Browser sinkron dengan Server (baik mode Manual maupun Auto)
                    var serverTimeMs = d.server_time * 1000;
                    clockOffset = serverTimeMs - Date.now(); 
                }
            }).catch(e=>{}); 
        }
        var lastAddressText = "";
        var lastTemplate = -1;
        function updateInfo() { 
            // 1. Update Nama Masjid
            document.getElementById('nama-masjid').innerText = settings.nama_masjid; 
            
            // 2. LOGIKA ALAMAT (Anti Tabrakan Antar Template)
            var alamatContainer = document.getElementById('alamat-masjid');
            var currentTmpl = parseInt(settings.design_template) || 1;
            
            // Cek: Apakah Alamat berubah ATAU Template berubah?
            if (settings.alamat !== lastAddressText || currentTmpl !== lastTemplate || alamatContainer.innerHTML === "Menunggu Data...") {
                
                // Simpan status terbaru
                lastAddressText = settings.alamat; 
                lastTemplate = currentTmpl;

                // --- KASUS TEMPLATE 2 ATAU 3 (Running Text Logic) ---
                if (currentTmpl === 2 || currentTmpl === 3) {
                    // Reset konten ke span untuk pengukuran
                    alamatContainer.innerHTML = "<span>" + settings.alamat + "</span>";
                    var spanText = alamatContainer.querySelector('span');
                    
                    // Pastikan style dasar T2/T3 aktif (satu baris dulu)
                    alamatContainer.style.whiteSpace = 'nowrap';
                    alamatContainer.style.overflow = 'hidden';
                    alamatContainer.style.display = 'flex'; // Flex agar mudah di-align
                    
                    // Ukur Lebar
                    var containerWidth = alamatContainer.clientWidth;
                    var textWidth = spanText.offsetWidth;

                    // Cek Panjang Teks vs Lebar Layar
                    if (textWidth > containerWidth) {
                        // JIKA KEPANJANGAN -> JALANKAN ANIMASI (RUNNING)
                        alamatContainer.classList.add('alamat-running');
                        
                        var duration = (textWidth + containerWidth) / 60; // Kecepatan
                        spanText.style.animationDuration = duration + "s";
                        
                        alamatContainer.style.justifyContent = 'flex-start'; 
                        alamatContainer.style.textAlign = 'left'; 
                    } else {
                        // JIKA MUAT -> DIAM DI TENGAH
                        alamatContainer.classList.remove('alamat-running');
                        spanText.style.animation = 'none';
                        spanText.style.paddingLeft = '0';
                        
                        alamatContainer.style.justifyContent = 'center'; 
                        alamatContainer.style.textAlign = 'center';
                    }
                } 
                // --- KASUS TEMPLATE 1 (Static Wrapping Logic) ---
                else {
                    // Reset Total CSS agar tidak membawa efek T2/T3
                    alamatContainer.classList.remove('alamat-running');
                    
                    // Hapus span, kembalikan ke plain text
                    alamatContainer.innerText = settings.alamat;
                    
                    // Paksa style CSS untuk diam dan bungkus teks (Pindah Baris)
                    alamatContainer.style.whiteSpace = 'normal'; 
                    alamatContainer.style.overflow = 'visible';
                    alamatContainer.style.display = 'block'; 
                    alamatContainer.style.textAlign = 'left';
                    alamatContainer.style.justifyContent = 'flex-start';
                }
            }

            // 3. Update Koordinat (Tetap sama)
            document.getElementById('lat-display').innerText = "Latitude: " + parseFloat(settings.latitude).toFixed(4); 
            document.getElementById('long-display').innerText = "Longitude: " + parseFloat(settings.longitude).toFixed(4); 
            var tz = settings.timezone; 
            var tzStr = (tz >= 0) ? "+" + tz : tz; 
            document.getElementById('tz-display').innerText = "TimeZone: UTC " + tzStr; 
        }

    function updateRamadanCountdown(targetTime) {
        var tmpl = parseInt(settings.design_template);
        
        // --- IZINKAN TEMPLATE 2 DAN 3 ---
        if (tmpl !== 2 && tmpl !== 3) return;

        try {
            // 1. Ambil Tanggal Hijriyah Standar (Base Date)
            var hParts = new Intl.DateTimeFormat('en-u-ca-islamic-umalqura-nu-latn', {day:'numeric', month:'numeric', year:'numeric'}).formatToParts(targetTime);
            var hYear = parseInt(hParts.find(p=>p.type==='year').value);
            var hMonth = parseInt(hParts.find(p=>p.type==='month').value); // 1=Muharram ... 9=Ramadhan
            var hDay = parseInt(hParts.find(p=>p.type==='day').value);

            // 2. Ambil Nilai Koreksi User (+/- Hari)
            var adjust = parseInt(settings.hijri_adjust) || 0;

            // 3. Konstanta Rata-rata 1 Bulan Hijriyah (Astronomi)
            var lunarMonth = 29.53059;

            // 4. Hitung "Posisi Absolut Hari Ini" (Berapa hari berlalu sejak awal tahun)
            // Rumus: (BulanBerjalan - 1) * 29.53 + HariIni + KOREKSI
            // Dengan menambahkan 'adjust' di sini, posisi hari ini bergeser sesuai keinginan user.
            var currentPos = ((hMonth - 1) * lunarMonth) + hDay + adjust;

            // 5. Hitung "Posisi Target" (1 Ramadhan / Awal Bulan 9)
            // Rumus: (8 bulan penuh) + 1 hari
            var ramadanStartPos = (8 * lunarMonth) + 1;

            // 6. Hitung Selisih
            var diff = ramadanStartPos - currentPos;
            var daysRemaining = Math.floor(diff);

            // 7. Tentukan Teks Output
            var el = document.getElementById('ramadan-countdown');
            if(el) {
                // KONDISI A: Belum Masuk Ramadhan (Masih ada sisa hari positif)
                if (daysRemaining > 0) {
                    el.innerText = "1 RAMADHAN " + hYear + " H  -  " + daysRemaining + " HARI";
                }
                // KONDISI B: Sedang Dalam Bulan Ramadhan (Selisih 0 sampai -29 hari)
                // Artinya hari ini >= 1 Ramadhan tapi belum lewat Syawal
                else if (daysRemaining <= 0 && daysRemaining > -30) {
                    el.innerText = "MARHABAN YA RAMADHAN " + hYear + " H";
                }
                // KONDISI C: Sudah Lewat Ramadhan (Syawal, Dzulqa'dah, dll)
                // Hitung mundur ke Ramadhan Tahun Depan
                else {
                    var nextYear = hYear + 1;
                    // Tambahkan 1 Tahun Hijriyah (~354.36 hari) ke target Ramadhan
                    var nextRamadanDiff = (ramadanStartPos + 354.36) - currentPos;
                    var nextDays = Math.floor(nextRamadanDiff);
                    
                    el.innerText = "1 RAMADHAN " + nextYear + " H  -  " + nextDays + " HARI";
                }
            }
            
        } catch(e) {
            console.log("Err Ramadhan:", e);
        }
    }

    // --- FUNGSI UPDATE HITUNG MUNDUR (T3 ONLY) - REVISI IMSAK/SYURUQ/DHUHA 1 MENIT ---
    function updateNextPrayerCountdown(nowDate) {
        // Hanya jalan di Template 3
        if (parseInt(settings.design_template) !== 3) return;

        var el = document.getElementById('t3-prayer-countdown');
        if (!el) return; 

        var prayers = [
            { name: 'IMSAK',   id: 't-imsak' },
            { name: 'SUBUH',   id: 't-subuh' },
            { name: 'SYURUQ',  id: 't-syuruq' },
            { name: 'DHUHA',   id: 't-dhuha' },
            { name: 'DZUHUR',  id: 't-dzuhur' },
            { name: 'ASHAR',   id: 't-ashar' },
            { name: 'MAGHRIB', id: 't-maghrib' },
            { name: 'ISYA',    id: 't-isya' }
        ];

        var nowH = nowDate.getHours();
        var nowM = nowDate.getMinutes();
        var nowS = nowDate.getSeconds();
        var currentSeconds = (nowH * 3600) + (nowM * 60) + nowS;

        // Loop untuk mencari status waktu saat ini
        for (var i = 0; i < prayers.length; i++) {
            var pObj = prayers[i];
            var timeEl = document.getElementById(pObj.id);
            if (!timeEl) continue;

            var timeStr = timeEl.innerText;
            if (timeStr === "--:--" || timeStr === "") continue;

            var p = timeStr.split(':');
            var pH = parseInt(p[0]);
            var pM = parseInt(p[1]);
            var pSeconds = (pH * 3600) + (pM * 60);

            // --- A. TENTUKAN DURASI JENDELA AKTIF (DALAM DETIK) ---
            var labelName = pObj.name.toLowerCase();
            if(labelName === 'shubuh') labelName = 'subuh';
            
            var windowSeconds = 0;

            // KELOMPOK 1: IMSAK, SYURUQ, DHUHA -> HANYA 60 DETIK (1 Menit)
            if (labelName === 'imsak' || labelName === 'syuruq' || labelName === 'dhuha') {
                windowSeconds = 60; 
            }
            // KELOMPOK 2: SHOLAT WAJIB -> ADZAN + IQOMAH
            else {
                if(nowDate.getDay() === 5 && labelName === 'dzuhur') labelName = 'jumat';
                
                var iqomahDur = 10; // default
                if(settings.iqomah_timers && settings.iqomah_timers[labelName]) {
                    iqomahDur = parseInt(settings.iqomah_timers[labelName]);
                }
                // (Iqomah + 4 menit Adzan) * 60 detik
                windowSeconds = (iqomahDur + 4) * 60;
            }

            // --- B. CEK KONDISI ---

            // KONDISI 1: SEDANG MASUK WAKTU "AKTIF"
            // (Sekarang >= Waktu Sholat DAN Sekarang < Batas Akhir Durasi)
            if (currentSeconds >= pSeconds && currentSeconds < (pSeconds + windowSeconds)) {
                el.innerText = pObj.name; // Tampilkan Nama Saja (Contoh: "IMSAK")
                return; // Stop, jangan cari next prayer
            }

            // KONDISI 2: WAKTU AKAN DATANG (Belum masuk)
            if (pSeconds > currentSeconds) {
                // Hitung Mundur ke Sholat Ini
                var diff = pSeconds - currentSeconds;
                var h = Math.floor(diff / 3600);
                var m = Math.floor((diff % 3600) / 60);
                var s = diff % 60;
                
                var hStr = (h < 10 ? "0" + h : h);
                var mStr = (m < 10 ? "0" + m : m);
                var sStr = (s < 10 ? "0" + s : s);
                
                el.innerText = pObj.name + " -" + hStr + ":" + mStr + ":" + sStr;
                return; // Stop fungsi karena sudah ketemu next prayer
            }
        }

        // KONDISI 3: JIKA LEWAT ISYA (Cari Imsak Besok)
        var imsakEl = document.getElementById('t-imsak');
        if (imsakEl) {
            var p = imsakEl.innerText.split(':');
            if(p.length > 1) {
                var pH = parseInt(p[0]);
                var pM = parseInt(p[1]);
                var pSeconds = (pH * 3600) + (pM * 60);
                
                var diffSeconds = (86400 - currentSeconds) + pSeconds; 
                var h = Math.floor(diffSeconds / 3600);
                var m = Math.floor((diffSeconds % 3600) / 60);
                var s = diffSeconds % 60;

                var hStr = (h < 10 ? "0" + h : h);
                var mStr = (m < 10 ? "0" + m : m);
                var sStr = (s < 10 ? "0" + s : s);

                el.innerText = "IMSAK -" + hStr + ":" + mStr + ":" + sStr;
            }
        } else {
            el.innerText = "";
        }
    }

    // --- INTERVAL UTAMA ---
    setInterval(() => {
        // 1. Ambil Waktu Sistem (UTC) + Offset Manual (Jika ada)
        var nowMs = Date.now() + clockOffset;
        
        // 2. Hitung Offset Target (Dari Settingan JWS, misal +7)
        var targetOffset = settings.timezone * 3600000;
        
        // 3. Hitung Offset Browser (Kompensasi agar tampilan tidak ngaco ikut jam PC)
        // Kita ambil offset browser saat ini dalam milidetik
        var browserOffset = new Date().getTimezoneOffset() * 60000;
        
        // 4. BUAT WAKTU TARGET (RUMUS ANTI BUG)
        // Rumus: WaktuUTC + TargetOffset + OffsetBrowser
        // Ini memaksa objek Date menampilkan waktu tujuan, meskipun browser ada di zona waktu lain.
        var targetTime = new Date(nowMs + targetOffset + browserOffset);

        // ============================================
        // LOGIKA STANDBY MODE (22:00 - 03:00)
        // ============================================
        var sHours = targetTime.getHours();
        var standbyEl = document.getElementById('standby-overlay');
        
        // Cek apakah jam sekarang >= 22 ATAU jam sekarang < 3
        if (sHours >= 22 || sHours < 3) {
            // Jika Overlay belum muncul, munculkan sekarang
            if (standbyEl.style.display !== 'flex') {
                standbyEl.style.display = 'flex';
                
                // Opsional: Matikan Video & Audio agar hemat resource/hening
                var v = document.getElementById('bg-video');
                if(v) v.pause(); 
                stopMp3(); 
            }
        } else {
            // Jika diluar jam standby dan Overlay masih muncul, sembunyikan
            if (standbyEl.style.display === 'flex') {
                standbyEl.style.display = 'none';
                
                // Lanjut putar media lagi (Wake up)
                playNextMedia(); 
            }
        }
        // ============================================
        
        // 5. Ambil Jam, Menit, Detik (Pakai method biasa aman karena sudah dikompensasi di no 4)
        var h = targetTime.getHours(); 
        var m = targetTime.getMinutes(); 
        var s = targetTime.getSeconds(); 
        
        // 1. JAM
        var jamStr = (h<10?'0'+h:h) + ":" + (m<10?'0'+m:m) + ":" + (s<10?'0'+s:s); 
        if(s === 0) syncEspClock(targetTime);
        var jamEl = document.getElementById('jam-digital'); 
        jamEl.innerText = jamStr; 
        jamEl.style.color = (settings.clock_mode === 'manual') ? "#FF0000" : ((parseInt(settings.design_template)===2 || parseInt(settings.design_template)===3) ? "#000" : "#FF0000");
        
        // 2. TANGGAL
        var days = ['MINGGU', 'SENIN', 'SELASA', 'RABU', 'KAMIS', 'JUMAT', 'SABTU'];
        var months = ['JANUARI', 'FEBRUARI', 'MARET', 'APRIL', 'MEI', 'JUNI', 'JULI', 'AGUSTUS', 'SEPTEMBER', 'OKTOBER', 'NOVEMBER', 'DESEMBER'];
        var dayName = days[targetTime.getDay()];
        var tgl = targetTime.getDate().toString().padStart(2, '0');
        var blnName = months[targetTime.getMonth()]; 
        var thn = targetTime.getFullYear();
        var fullDateStr = dayName + ", " + tgl + " " + blnName + " " + thn; 
        
        // Update DOM T1
        var options = { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' }; 
        var dateStrOld = targetTime.toLocaleDateString('id-ID', options); 
        var dateParts = dateStrOld.split(','); 
        var d1 = (dateParts.length > 1) ? dateParts[0] : dateStrOld; 
        var d2 = (dateParts.length > 1) ? dateParts[1].trim() : "";
        document.getElementById('date-line-1').innerText = d1; 
        document.getElementById('date-line-2').innerText = d2;

        // Update DOM T2 & T3
        if (parseInt(settings.design_template) === 2 || parseInt(settings.design_template) === 3) {
            var t2DateText = document.getElementById('t2-date-text');
            if(t2DateText && t2DateText.innerText !== fullDateStr) {
                t2DateText.innerText = fullDateStr;
            }
        }

        // 3. HIJRIAH
        try { 
            var parts = new Intl.DateTimeFormat('en-u-ca-islamic-umalqura-nu-latn', {day:'numeric', year:'numeric', month:'long'}).formatToParts(targetTime); 
            var hYear = parts.find(p=>p.type==='year').value; 
            var hDay = parseInt(parts.find(p=>p.type==='day').value) + (parseInt(settings.hijri_adjust)||0); 
            var hMonth = new Intl.DateTimeFormat('ar-SA-u-ca-islamic-umalqura', {month:'long'}).format(targetTime); 
            
            document.getElementById('h-year').innerText = hYear; document.getElementById('h-month').innerText = hMonth; document.getElementById('h-day').innerText = hDay; 
            document.getElementById('t2-h-year').innerText = hYear; document.getElementById('t2-h-month').innerText = hMonth; document.getElementById('t2-h-day').innerText = hDay; 
        } catch(e){}
        
        // 4. FUNGSI INTI & COUNTDOWN
        calculatePrayer(targetTime); 
        checkTriggers(jamStr, targetTime);
        highlightNextPrayer(targetTime); 
        
        // --- UPDATE PENTING: PANGGIL FUNGSI INI ---
        updateRamadanCountdown(targetTime);     // Update Ramadhan (T2 & T3)
        updateNextPrayerCountdown(targetTime);  // Update Waktu Sholat (T3 Only)

    }, 1000);

        function calculatePrayer(nowDate) { 
    // JIKA MODE MANUAL: Gunakan data dari settingan manual
    if (settings.mode === 'manual') { 
        var m = settings.manual_prayers; 
        setVal('t-imsak', 'card-imsak', m.imsak); 
        setVal('t-subuh', 'card-shubuh', m.subuh); 
        setVal('t-syuruq', 'card-syuruq', m.syuruq); 
        setVal('t-dhuha', 'card-dhuha', m.dhuha); 
        setVal('t-dzuhur', 'card-dzuhur', m.dzuhur); 
        setVal('t-ashar', 'card-ashar', m.ashar); 
        setVal('t-maghrib', 'card-maghrib', m.maghrib); 
        setVal('t-isya', 'card-isya', m.isya); 
        return; 
    } 

    // JIKA MODE AUTO: Hitung waktu sholat
    var lat = parseFloat(settings.latitude); 
    var lng = parseFloat(settings.longitude); 
    var tz = parseFloat(settings.timezone); 
    var times = prayTimes.getTimes(nowDate, [lat, lng], tz); 

    // Fungsi helper penambah 2 menit (ihtiyati)
    function add2Min(timeStr) { 
        var p = timeStr.split(':'); 
        var tot = (parseInt(p[0])*60) + parseInt(p[1]) + 2; 
        var h = Math.floor(tot/60)%24; 
        var m = tot%60; 
        return (h<10?'0'+h:h)+':'+(m<10?'0'+m:m); 
    } 

    // Hitung Syuruq & Dhuha
    var srStr = times.sunrise.split(':'); 
    var srMins = (parseInt(srStr[0])*60) + parseInt(srStr[1]) + 15; // Dhuha = Syuruq + 15 menit (biasanya)
    var dhH = Math.floor(srMins/60); 
    var dhM = srMins % 60; 
    var dhuhaTime = (dhH<10?'0'+dhH:dhH)+':'+(dhM<10?'0'+dhM:dhM); 

    // Simpan hasil perhitungan ke variabel agar bisa dikirim balik
    var val_imsak   = add2Min(times.imsak);
    var val_subuh   = add2Min(times.fajr);
    var val_syuruq  = add2Min(times.sunrise);
    var val_dhuha   = add2Min(dhuhaTime); // Dhuha juga ditambah 2 menit ihtiyati sesuai logika lama
    var val_dzuhur  = add2Min(times.dhuhr);
    var val_ashar   = add2Min(times.asr);
    var val_maghrib = add2Min(times.maghrib);
    var val_isya    = add2Min(times.isha);

    // Update Tampilan UI
    setVal('t-imsak', 'card-imsak', val_imsak); 
    setVal('t-subuh', 'card-shubuh', val_subuh); 
    setVal('t-syuruq', 'card-syuruq', val_syuruq); 
    setVal('t-dhuha', 'card-dhuha', val_dhuha); 
    setVal('t-dzuhur', 'card-dzuhur', val_dzuhur); 
    setVal('t-ashar', 'card-ashar', val_ashar); 
    setVal('t-maghrib', 'card-maghrib', val_maghrib); 
    setVal('t-isya', 'card-isya', val_isya); 
    
    // --- FITUR BARU: SINKRONISASI MANUAL DEFAULT ---
    // Jika belum pernah disync sesi ini, kirim data otomatis ke settingan manual
    if (!hasSyncedDefaults) {
        var calculatedData = {
            imsak: val_imsak, subuh: val_subuh, syuruq: val_syuruq,
            dhuha: val_dhuha, dzuhur: val_dzuhur, ashar: val_ashar,
            maghrib: val_maghrib, isya: val_isya
        };

        // 1. Update variabel lokal di browser agar jika pindah mode langsung berubah
        settings.manual_prayers = calculatedData;

        // 2. Kirim ke Server Python agar tersimpan di file (system.dat)
        // Cek dulu apakah data di server beda (misal masih 04:00 default)
        // Kita kirim saja untuk memastikan "Default Manual" selalu update hari ini.
        fetch('/update_data', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ manual_prayers: calculatedData })
        }).then(() => {
            console.log(" [SYSTEM] Waktu Manual Default telah disinkronkan dengan Waktu Otomatis.");
            hasSyncedDefaults = true; // Tandai sudah selesai agar tidak spam server
        }).catch(e => console.log("Gagal Sync Manual:", e));
    }
}
        function setVal(idT, idC, val) { document.getElementById(idT).innerText = val; document.getElementById(idC).setAttribute('data-time', val); }
        
        // --- VARIABEL GLOBAL BARU ---
        var lastTriggeredTime = ""; // Menyimpan waktu terakhir adzan bunyi (HH:MM)

        // --- LOGIKA PENGECEKAN WAKTU DAN AUDIO (REVISI ANTI SKIP) ---
        function checkTriggers(jamStr, dateObj) { 
            if (!settings.audio_settings) return; 
            
            // Cek Murottal (Tetap pakai logika detik/waktu mundur)
            checkMurottal(dateObj); 
            
            var curHM = jamStr.substring(0, 5); // Ambil Jam:Menit (Contoh: "12:00")
            
            // REVISI: Jangan pakai detik === "00".
            // Pakai logika: Jika Jam:Menit cocok DAN Belum pernah bunyi di menit ini.
            if(curHM !== lastTriggeredTime && !isAdzan && !isOverlayActive) { 
                
                var found = false;

                document.querySelectorAll('.prayer-card').forEach(c => { 
                    var t = c.getAttribute('data-time'); 
                    var n = c.querySelector('.p-label').innerText; 
                    var clr = c.getAttribute('data-color'); 
                    
                    // Jika Waktu Card SAMA DENGAN Waktu Sekarang
                    if(t === curHM) { 
                        found = true; // Tandai ketemu jadwal

                        var key = n.toLowerCase(); 
                        if (key === 'shubuh') key = 'subuh'; 
                        var day = dateObj.getDay(); 
                        if (day === 5 && key === 'dzuhur') key = 'jumat'; 
                        
                        // IMSAK, SYURUQ, DHUHA -> HANYA BEEP
                        if (n==="IMSAK"||n==="SYURUQ"||n==="DHUHA") { 
                            triggerSimpleNotification(n, clr); 
                        } else { 
                            // SHOLAT WAJIB -> CEK SETTINGAN (adzan/beep/off)
                            var audioCfg = 'beep'; 
                            if (settings.audio_settings[key]) {
                                audioCfg = settings.audio_settings[key].adzan.toLowerCase();
                            }
                            triggerAdzanSequence(n, clr, audioCfg); 
                        } 
                    } 
                }); 

                // Jika ditemukan jadwal sholat, simpan menit ini agar tidak bunyi berulang-ulang
                // di menit yang sama (looping).
                if (found) {
                    lastTriggeredTime = curHM;
                }
            } 
        }

        var murottalQueue = []; 
        var murottalIndex = 0; 

        function playMp3Sequence(fileList) { 
            if(!fileList || fileList.length === 0) return; 
            murottalQueue = fileList; 
            murottalIndex = 0; 
            isMurottalPlaying = true; 
            playNextMurottal(); 
        } 

        function playNextMurottal() { 
            if(!isMurottalPlaying || murottalIndex >= murottalQueue.length) { 
                isMurottalPlaying = false; 
                stopMp3(); // Pastikan stop
                return; 
            } 
            
            var filename = murottalQueue[murottalIndex]; 
            
            // Tipe 'jack' untuk Murottal
            fetch('/api_play_audio?type=jack&file=' + encodeURIComponent(filename))
                .then(r => r.json())
                .then(d => {
                    console.log("Playing Murottal on Jack:", d);
                    
                    // KARENA PYTHON PLAY NON-BLOCKING, KITA PERLU ESTIMASI WAKTU
                    // ATAU KITA BUAT SEDERHANA: Tunggu durasi file (perkiraan) atau polling status.
                    // UNTUK KEMUDAHAN: Kita akan gunakan estimasi waktu via API metadata 
                    // TAPI karena kode harus pendek: 
                    // Kita gunakan event listener 'ended' di Python susah didapat via HTTP.
                    // SOLUSI: Murottal biasanya panjang, untuk versi simpel ini,
                    // kita asumsikan file diputar satu per satu dengan delay manual atau 
                    // (Opsi Terbaik) Gunakan event onended di HTML5 Audio HANYA UNTUK TIMER, 
                    // tapi suaranya di-mute.
                    
                    // TRICK: Gunakan Audio HTML dummy (mute) untuk timing durasi, 
                    // tapi suara asli keluar via Python.
                    var dummyAudio = new Audio("/mp3/" + encodeURIComponent(filename));
                    dummyAudio.muted = true; // Mute browser output
                    dummyAudio.play().catch(e=>{});
                    
                    dummyAudio.onended = function() {
                        murottalIndex++;
                        playNextMurottal();
                    };
                })
                .catch(e => {
                    console.log("Audio Error:", e);
                    // Jika error, lanjut next
                    murottalIndex++; 
                    playNextMurottal(); 
                });
        } 

        function playSingleMp3(filename) {
            // Tipe 'hdmi' akan dikirim ke backend
            fetch('/api_play_audio?type=hdmi&file=' + encodeURIComponent(filename))
                .then(r => r.json())
                .then(d => console.log("Playing Adzan on HDMI:", d))
                .catch(e => console.log("Audio Err:", e));
        } 

        function subtractMinutes(timeStr, mins) { 
            var parts = timeStr.split(':'); 
            var d = new Date(); 
            d.setHours(parseInt(parts[0])); 
            d.setMinutes(parseInt(parts[1]) - mins); 
            var h = d.getHours().toString().padStart(2, '0'); 
            var m = d.getMinutes().toString().padStart(2, '0'); 
            return h + ':' + m; 
        } 

        function triggerSimpleNotification(name, color) { 
        isAdzan = true; isOverlayActive = true; 
        playBuzzer(); // Selalu Beep
        document.getElementById('alert-text').innerText = "WAKTU"; 
        document.getElementById('alert-subtext').innerText = name; 
        document.getElementById('alert-box-content').style.borderColor = color; 
        document.getElementById('alert-overlay').classList.add('show'); 
        setTimeout(() => { document.getElementById('alert-overlay').classList.remove('show'); isAdzan = false; isOverlayActive = false; }, 60000); 
    }

        function triggerAdzanSequence(name, color, audioType) { 
        isAdzan = true; isOverlayActive = true; 
        stopMp3(); // Matikan audio lain
        
        // PILIH SUARA
        if (audioType === 'adzan') { 
            // Cek subuh atau shubuh
            var nameLower = name.toLowerCase();
            if (nameLower === 'subuh' || nameLower === 'shubuh') playSingleMp3('G_AdzanSubuh.wav'); 
            else playSingleMp3('H_Adzan.wav');  
        } else if (audioType === 'beep') { 
            playBuzzer(); 
        }
        // JIKA 'off', TIDAK ADA SUARA (HANYA VISUAL DI BAWAH)

        document.getElementById('alert-text').innerText = "ADZAN"; 
        document.getElementById('alert-subtext').innerText = name; 
        document.getElementById('alert-box-content').style.borderColor = color; 
        document.getElementById('alert-overlay').classList.add('show'); 
        
        setTimeout(() => { startOverlayCountdown(name, color); }, 205000); 
    } 

        function startOverlayCountdown(name, color) { 
            document.getElementById('alert-subtext').innerText = "IQOMAH"; 
            var titleEl = document.getElementById('alert-text'); 
            
            // 1. Tentukan Hari berdasarkan Waktu JWS (Bukan Waktu PC Murni)
            // Ini penting agar jika mode manual diubah ke Jumat, sistem ikut mendeteksi Jumat
            var jwsTime = new Date(Date.now() + clockOffset);
            var day = jwsTime.getDay(); // 0=Minggu, 5=Jumat
            
            var dur = 10; // Default 10 menit
            
            if(settings.iqomah_timers) { 
                var key = name.toLowerCase().trim(); 
                
                // Normalisasi
                if(key === 'shubuh') key = 'subuh';
                
                // --- LOGIKA KHUSUS JUMAT ---
                // Jika hari ini JUMAT (5) dan waktu sholat adalah DZUHUR
                // Maka ganti kunci pencarian menjadi 'jumat'
                if (day === 5 && key === 'dzuhur') {
                    key = 'jumat';
                }
                
                // Ambil durasi dari settingan
                if (settings.iqomah_timers[key] !== undefined) {
                    dur = parseInt(settings.iqomah_timers[key]);
                }
            } 
            
            console.log("Countdown IQOMAH: " + name + " (Mode: " + key + ") | Durasi: " + dur + " menit");

            var sec = dur * 60; 
            stopMp3(); 
            
            // 2. Reset Timer Lama (Pengecekan Aman)
            if(typeof countdownTimer !== 'undefined' && countdownTimer !== null) {
                clearInterval(countdownTimer);
            }

            // 3. Mulai Timer Baru
            countdownTimer = setInterval(() => { 
                sec--; 
                var m = Math.floor(sec/60); 
                var s = sec%60; 
                titleEl.innerText = (m<10?"0"+m:m)+":"+(s<10?"0"+s:s); 
                
                if(sec <= 0) { 
                    clearInterval(countdownTimer); 
                    triggerIqomahDisplay(name); 
                } 
            }, 1000); 
        } 

        function triggerIqomahDisplay(name) { 
            playBuzzer(); 
            document.getElementById('alert-text').innerText = "IQOMAH"; 
            document.getElementById('alert-subtext').innerText = name; 
            setTimeout(() => { 
                document.getElementById('alert-overlay').classList.remove('show'); 
                isAdzan = false; 
                isOverlayActive = false; 
            }, 60000); 
        } 

        const runningTextEl = document.getElementById('running-text'); 
        function updateRunningText() { 
            if(settings.running_texts && settings.running_texts.length > 0) { 
                runningTextEl.innerText = settings.running_texts[currentTextIndex]; 
                var dur = (document.body.clientWidth + runningTextEl.offsetWidth) / 150; 
                runningTextEl.style.animation = 'none'; 
                runningTextEl.offsetHeight; 
                runningTextEl.style.animation = `scroll-left ${dur}s linear infinite`; 
                currentTextIndex = (currentTextIndex + 1) % settings.running_texts.length; 
            } 
        } 
        setTimeout(updateRunningText, 1000); 
        runningTextEl.addEventListener('animationiteration', updateRunningText);

        // --- LOGIKA TAMPILAN KEGIATAN ---
        function showActivitiesReport(totalPages) {
            hideFinanceOverlayOnly(); // Pastikan keuangan tutup
            
            // Matikan UI Utama
            var uiElements = document.querySelectorAll('#ui-top, #ui-bottom, #t3-prayer-countdown, #ramadan-countdown');
            uiElements.forEach(el => { el.classList.add('ui-hidden'); });
            document.body.classList.add('is-fullscreen'); 

            var overlay = document.getElementById('activities-overlay');
            overlay.classList.add('show');
            overlay.style.visibility = 'visible';
            overlay.style.opacity = '1';

            var currentPage = 1;
            renderActivitiesPage(currentPage, totalPages);

            if (totalPages > 1) {
                if(activitiesInterval) clearInterval(activitiesInterval);
                activitiesInterval = setInterval(() => {
                    currentPage++;
                    if (currentPage > totalPages) currentPage = 1;
                    renderActivitiesPage(currentPage, totalPages);
                }, 60000); 
            }
        }

        function hideActivitiesOverlayOnly() {
            if(activitiesInterval) clearInterval(activitiesInterval);
            var overlay = document.getElementById('activities-overlay');
            overlay.classList.remove('show');
            overlay.style.visibility = 'hidden';
            overlay.style.opacity = '0';
        }

        function renderActivitiesPage(page, totalPages) {
            var itemsPerPage = 5; 
            var startIndex = (page - 1) * itemsPerPage;
            var endIndex = startIndex + itemsPerPage;
            var pageData = activitiesData.items.slice(startIndex, endIndex);

            var container = document.getElementById('act-list-container');
            container.innerHTML = ""; 

            pageData.forEach((item, idx) => {
                var realIndex = startIndex + idx; 
                var displayNum = realIndex + 1;
                var colorClass = "clr-" + (realIndex % 5);

                // --- UPDATE: HAPUS LOGIKA KOMA (SPLIT) ---
                // Data tanggal langsung ditampilkan apa adanya.
                // CSS yang akan mengurus "pindah baris" (wrapping).
                var dateText = item.date || ""; 

                // LOGIKA JAM
                var rawTime = item.time || "--:--";
                var finalTime = rawTime.toLowerCase().includes("jam") ? rawTime : "JAM: " + rawTime;

                var html = `
                <div class="act-box ${colorClass}">
                    <div class="act-num">${displayNum}.</div>
                    
                    <div class="act-name">${item.name}</div>
                    
                    <!-- HANYA MENAMPILKAN TANGGAL UTUH -->
                    <div class="act-date-box">
                        ${dateText}
                    </div>
                    
                    <div class="act-clock">${finalTime}</div>
                </div>
                `;
                container.innerHTML += html;
            });

            document.getElementById('act-page-curr').innerText = page;
            document.getElementById('act-page-total').innerText = totalPages;
        }
        
        window.onload = function() {
            calculateClockOffset(); syncData();
            setInterval(syncData, 3000);
            setInterval(() => { if(settings.clock_mode === 'auto') calculateClockOffset(); }, 10000);
            document.body.addEventListener('click', function() { if (audioCtx.state==='suspended') audioCtx.resume(); });
            setTimeout(() => { 
                document.getElementById('intro-overlay').classList.add('hidden');
                if(mediaPlaylist.length===0) { 
                    mediaPlaylist=[{type:'image',url:'media/bgutama.jpg'}, {type:'video',url:'media/videoutama.mp4'}]; 
                }
                playNextMedia(); 
            }, 4000);
        };
    </script>
</body>
</html>
"""

# --- DEFAULT SETTINGS & DATA KEUANGAN ---
default_settings = {
    "nama_masjid": "MASJID RAYA YOGYAKARTA",
    "alamat": "Menunggu Sinkronisasi Aplikasi...",
    "latitude": -7.8060,
    "longitude": 110.2718,
    "timezone": 7,
    "clock_mode": "auto",
    "time_offset": 0,
    "hijri_adjust": 0,
    "esp_ip": "0.0.0.0",
    "design_template": 1,
    "running_texts": ["Teks Halaman 1", "Teks Halaman 2", "Teks Halaman 3"],
    "manual_date": "2026-01-01", "manual_time": "07:00",       
    "manual_prayers": { "imsak": "04:00", "subuh": "04:10", "syuruq": "05:30", "dhuha": "06:00", "dzuhur": "12:00", "ashar": "15:15", "maghrib": "18:00", "isya": "19:15" },
    "iqomah_timers": { "subuh": 10, "dzuhur": 10, "ashar": 10, "maghrib": 10, "isya": 10, "jumat": 30 },
    "audio_settings": {
        "subuh":   {"adzan": "beep", "murottal": []},
        "dzuhur":  {"adzan": "beep",  "murottal": []},
        "ashar":   {"adzan": "beep",  "murottal": []},
        "maghrib": {"adzan": "beep", "murottal": []},
        "isya":    {"adzan": "beep",  "murottal": []},
        "jumat":   {"adzan": "beep", "murottal": []}
    }
}
DEFAULT_CONFIG = default_settings

# --- DATA KEUANGAN DEFAULT ---
default_finance = {
    "month": "JANUARI",
    "year": "2026",
    "items": [
        {"date": "01-01-26", "desc": "Saldo Awal", "in": 500000, "out": 0}
    ]
}

# --- DATA KEGIATAN DEFAULT ---
default_activities = {
    "items": [
        {
            "name": "KAJIAN RUTIN AHAD PAGI", 
            "date": "AHAD, 04 JANUARI 2026", 
            "time": "07:00"
        }
    ]
}

# --- FUNGSI LOAD & SAVE ---
def save_config(data):
    try:
        json_str = json.dumps(data)
        b64_bytes = base64.b64encode(json_str.encode('utf-8'))
        with open(CONFIG_FILE, 'wb') as f: f.write(b64_bytes)
    except Exception as e: print("Gagal menyimpan config:", e)

def load_config():
    if not os.path.exists(CONFIG_FILE):
        save_config(DEFAULT_CONFIG)
        return DEFAULT_CONFIG
    try:
        with open(CONFIG_FILE, 'rb') as f: b64_bytes = f.read()
        json_str = base64.b64decode(b64_bytes).decode('utf-8')
        return json.loads(json_str)
    except: return DEFAULT_CONFIG

# --- FUNGSI KEUANGAN (ENCRYPTED) ---
def save_finance(data):
    try:
        json_str = json.dumps(data)
        # Ubah ke Base64 (Agar tidak bisa dibaca manusia)
        b64_bytes = base64.b64encode(json_str.encode('utf-8'))
        # Simpan sebagai binary write (wb)
        with open(FINANCE_FILE, 'wb') as f: f.write(b64_bytes)
    except Exception as e: print("Gagal simpan keuangan:", e)

def load_finance():
    if not os.path.exists(FINANCE_FILE):
        save_finance(default_finance)
        return default_finance
    try:
        with open(FINANCE_FILE, 'rb') as f: file_content = f.read()
        
        try:
            # Coba decode Base64 (Format Baru)
            json_str = base64.b64decode(file_content).decode('utf-8')
            return json.loads(json_str)
        except:
            # JAGA-JAGA: Jika gagal decode, mungkin masih format lama (Plain Text)
            # Kita coba baca sebagai teks biasa agar data lama tidak hilang
            return json.loads(file_content.decode('utf-8'))
            
    except: return default_finance

# --- FUNGSI KEGIATAN (ENCRYPTED) ---
def save_activities(data):
    try:
        json_str = json.dumps(data)
        # Ubah ke Base64
        b64_bytes = base64.b64encode(json_str.encode('utf-8'))
        with open(ACTIVITIES_FILE, 'wb') as f: f.write(b64_bytes)
    except Exception as e: print("Gagal simpan kegiatan:", e)

def load_activities():
    if not os.path.exists(ACTIVITIES_FILE):
        save_activities(default_activities)
        return default_activities
    try:
        with open(ACTIVITIES_FILE, 'rb') as f: file_content = f.read()
        
        try:
            # Coba decode Base64
            json_str = base64.b64decode(file_content).decode('utf-8')
            return json.loads(json_str)
        except:
            # Fallback ke Plain Text jika file belum terenkripsi
            return json.loads(file_content.decode('utf-8'))
            
    except: return default_activities  

settings = load_config()

# --- FUNGSI MEDIA ---
def get_playlist():
    playlist = []
    
    def get_ver(path):
        try: return str(os.path.getmtime(path))
        except: return str(time.time())

    # 1. Cari FOTO USER (bg1 - bg3) -> Masukkan Playlist Duluan
    for i in range(1, 4):
        fname = f"bg{i}.jpg"
        fpath = os.path.join(MEDIA_FOLDER, fname)
        if os.path.exists(fpath):
            playlist.append({"type": "image", "url": f"/media/{fname}?v={get_ver(fpath)}", "name": fname})
            
    # 2. Cari VIDEO USER (vid1 - vid3) -> Masukkan Playlist Setelah Foto
    for i in range(1, 4):
        fname = f"vid{i}.mp4"
        fpath = os.path.join(MEDIA_FOLDER, fname)
        if os.path.exists(fpath):
            playlist.append({"type": "video", "url": f"/media/{fname}?v={get_ver(fpath)}", "name": fname})
            
    # 3. LOGIKA DEFAULT: Hanya jika Playlist MASIH KOSONG (User belum upload apa-apa)
    if len(playlist) == 0:
        # Masukkan Foto Default Dulu
        if os.path.exists(os.path.join(MEDIA_FOLDER, "bgutama.jpg")):
            playlist.append({"type": "image", "url": "media/bgutama.jpg", "name": "Default"})
        
        # Baru Masukkan Video Default
        if os.path.exists(os.path.join(MEDIA_FOLDER, "videoutama.mp4")):
            playlist.append({"type": "video", "url": "media/videoutama.mp4", "name": "Default"})
            
    return playlist

# --- ROUTES ---
@app.route('/')
def index():
    return render_template_string(HTML_PAGE)

@app.route('/media/<path:filename>')
def serve_media(filename): return send_from_directory(MEDIA_FOLDER, filename)

@app.route('/mp3/<path:filename>')
def serve_mp3(filename): return send_from_directory(AUDIO_FOLDER, filename)

@app.route('/get_data', methods=['GET'])
def get_data():
    data = load_config()
    data['playlist'] = get_playlist()
    return jsonify(data)

@app.route('/get_server_time', methods=['GET'])
def get_server_time():
    # 1. Ambil Waktu Sistem Asli (Waktu PC / NTP)
    srv_time = time.time()
    if HAS_NTP_LIB:
        try:
            client = ntplib.NTPClient()
            response = client.request('id.pool.ntp.org', version=3, timeout=1)
            srv_time = response.tx_time
        except: pass
    
    # 2. Cek Mode Jam
    mode = settings.get('clock_mode', 'auto')
    
    # 3. Jika Manual, tambahkan OFFSET yang tersimpan
    if mode == 'manual':
        offset = settings.get('time_offset', 0)
        final_time = srv_time + offset
        return jsonify({"server_time": final_time})
    else:
        # Jika Auto, kirim waktu asli (Offset dianggap 0)
        return jsonify({"server_time": srv_time})

# --- LIST NAMA BULAN INDONESIA ---
INDO_MONTHS = ["", "JANUARI", "FEBRUARI", "MARET", "APRIL", "MEI", "JUNI", 
               "JULI", "AGUSTUS", "SEPTEMBER", "OKTOBER", "NOVEMBER", "DESEMBER"]

@app.route('/get_finance', methods=['GET'])
def get_finance():
    # 1. Load data transaksi yang tersimpan (item masuk/keluar)
    data = load_finance()
    
    # 2. --- LOGIKA OTOMATIS BULAN & TAHUN ---
    # Tujuannya agar Judul Laporan Keuangan selalu mengikuti Tanggal UI (Realtime)
    try:
        # Cek apakah sistem sedang dalam Mode Manual atau Auto
        if settings.get('clock_mode') == 'manual':
            # Jika Manual: Ambil waktu berdasarkan offset yang disetting user
            offset = settings.get('time_offset', 0)
            current_ts = time.time() + offset
            dt_now = datetime.fromtimestamp(current_ts)
        else:
            # Jika Auto: Ambil waktu Server/PC langsung
            dt_now = datetime.now()

        # TIMPA data bulan dan tahun dengan waktu saat ini
        # Index bulan 1=Januari, dst.
        data['month'] = INDO_MONTHS[dt_now.month]
        data['year'] = str(dt_now.year)
        
    except Exception as e:
        print(f" [ERROR] Gagal set tanggal otomatis keuangan: {e}")
        # Jika error, data akan tetap menggunakan data terakhir yang tersimpan
    
    return jsonify(data)

@app.route('/update_finance', methods=['POST'])
def update_finance():
    try:
        new_data = request.json
        save_finance(new_data)
        return jsonify({"status": "sukses"})
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 400
    
# === ROUTE UNTUK KEGIATAN KEAGAMAAN ===
@app.route('/get_activities', methods=['GET'])
def get_activities():
    return jsonify(load_activities())

@app.route('/update_activities', methods=['POST'])
def update_activities():
    try:
        new_data = request.json
        save_activities(new_data)
        return jsonify({"status": "sukses"})
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 400    
# ================================

@app.route('/proxy_esp', methods=['GET'])
def proxy_esp():
    action = request.args.get('action', 'stop')
    esp_ip = settings.get('esp_ip', '0.0.0.0')
    if esp_ip == "0.0.0.0": return jsonify({"status": "skip"})
    url = f"http://{esp_ip}/murottal?action={action}"
    try:
        urllib.request.urlopen(url, timeout=1)
        return jsonify({"status": "sukses"})
    except: return jsonify({"status": "error"}), 500

@app.route('/proxy_esp_sync', methods=['GET'])
def proxy_esp_sync():
    date_str = request.args.get('date', '')
    time_str = request.args.get('time', '')
    esp_ip = settings.get('esp_ip', '0.0.0.0')
    if esp_ip == "0.0.0.0": return jsonify({"status": "skip"})
    url = f"http://{esp_ip}/sync?time={time_str}&date={date_str}"
    try:
        urllib.request.urlopen(url, timeout=1)
        return jsonify({"status": "sukses"})
    except: return jsonify({"status": "error"}), 500

@app.route('/update_data', methods=['POST'])
def update_data():
    global settings
    try:
        new_data = request.json
        
        # ---------------------------------------------------------
        # 1. LOGIKA JAM MANUAL
        # ---------------------------------------------------------
        if 'manual_date' in new_data and 'manual_time' in new_data:
            try:
                target_str = f"{new_data['manual_date']} {new_data['manual_time']}"
                target_dt = datetime.strptime(target_str, "%Y-%m-%d %H:%M")
                target_ts = target_dt.timestamp()
                current_sys_ts = time.time()
                settings['time_offset'] = target_ts - current_sys_ts
                settings['clock_mode'] = 'manual'
            except Exception as e: print(f"Error Offset: {e}")

        # ---------------------------------------------------------
        # 2. UPDATE IQOMAH (PERBAIKAN UTAMA)
        # ---------------------------------------------------------
        # Pastikan data iqomah masuk dengan benar dan bertipe Angka (Int)
        if "iqomah_timers" in new_data:
            if "iqomah_timers" not in settings: settings["iqomah_timers"] = {}
            
            for k, v in new_data["iqomah_timers"].items():
                try:
                    # Paksa ubah jadi integer agar tidak error di Javascript
                    settings["iqomah_timers"][k] = int(v)
                except:
                    settings["iqomah_timers"][k] = 10 # Default aman jika data error
            
            # Hapus dari new_data agar tidak tertimpa logika update biasa
            del new_data["iqomah_timers"]

        # ---------------------------------------------------------
        # 3. UPDATE AUDIO SETTINGS
        # ---------------------------------------------------------
        if "audio_settings" in new_data:
            if "audio_settings" not in settings: settings["audio_settings"] = {}
            for k, v in new_data["audio_settings"].items():
                if k in settings["audio_settings"]: settings["audio_settings"][k].update(v)
                else: settings["audio_settings"][k] = v
            del new_data["audio_settings"]

        # ---------------------------------------------------------
        # 4. UPDATE DATA LAINNYA
        # ---------------------------------------------------------
        if "manual_prayers" in new_data:
            if "manual_prayers" not in settings: settings["manual_prayers"] = {}
            settings["manual_prayers"].update(new_data["manual_prayers"])
            del new_data["manual_prayers"]

        settings.update(new_data) 

        # ---------------------------------------------------------
        # 5. AUTO TIMEZONE
        # ---------------------------------------------------------
        if 'longitude' in new_data:
            try:
                lon = float(new_data['longitude'])
                utc_offset = int(round(lon / 15))
                settings['timezone'] = utc_offset
            except: pass

        # Finalisasi Tipe Data
        try:
            if "latitude" in settings: settings["latitude"] = float(settings["latitude"])
            if "longitude" in settings: settings["longitude"] = float(settings["longitude"])
            if "design_template" in settings: settings["design_template"] = int(settings["design_template"])
        except: pass
        
        save_config(settings)
        return jsonify({"status": "sukses", "iqomah": settings.get("iqomah_timers")})
        
    except Exception as e: 
        print(f"Error Update: {e}")
        return jsonify({"status": "error", "msg": str(e)}), 400

@app.route('/upload_media', methods=['POST'])
def upload_media():
    if 'file' not in request.files: return jsonify({"status": "error"}), 400
    file = request.files['file']
    slot_name = request.form.get('slot_name')
    if file and slot_name:
        try:
            file.save(os.path.join(MEDIA_FOLDER, slot_name))
            return jsonify({"status": "sukses"})
        except: return jsonify({"status": "error"}), 500
    return jsonify({"status": "error"}), 400

@app.route('/delete_media', methods=['POST'])
def delete_media():
    filename = request.json.get('filename')
    if filename in ['bgutama.jpg', 'videoutama.mp4', 'bgutama.png']:
        return jsonify({"status": "error", "msg": "Default file locked"}), 403
    fpath = os.path.join(MEDIA_FOLDER, filename)
    try:
        if os.path.exists(fpath): os.remove(fpath); return jsonify({"status": "sukses"})
        else: return jsonify({"status": "error", "msg": "File not found"})
    except: return jsonify({"status": "error"}), 500

@app.route('/reset_data', methods=['POST'])
def reset_data():
    global settings
    try:
        # 1. Kembalikan ke pengaturan awal (Default)
        settings = default_settings.copy()
        
        # 2. Ambil settingan lama yang PENTING (Lokasi, IP, Template) agar tidak hilang
        try:
            current_config = load_config()
            
            # Daftar kunci yang TIDAK BOLEH di-reset:
            keys_to_keep = ['latitude', 'longitude', 'timezone', 'esp_ip', 'design_template']
            
            for k in keys_to_keep:
                if k in current_config: 
                    settings[k] = current_config[k]
                    
        except: pass
        
        # 3. Simpan perubahan
        save_config(settings)
        return jsonify({"status": "sukses"})
    except: return jsonify({"status": "error"}), 500

def udp_broadcast():
    global settings
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try: sock.bind(('0.0.0.0', 5005))
    except: return
    while True:
        try:
            data, addr = sock.recvfrom(1024)
            message = data.decode('utf-8', errors='ignore')
            
            # --- PERBAIKAN: TAMBAHKAN RESPON UNTUK APLIKASI ANDROID ---
            if message.startswith("JWS_SEARCH"):
                sock.sendto(b"JWS_HERE", addr)
            # ----------------------------------------------------------
            
            elif message.startswith("JWS_AMPLI_HERE"):
                esp_ip_baru = addr[0]
                if settings.get("esp_ip") != esp_ip_baru:
                    print(f" [AUTO DISCOVERY] NEW ESP IP: {esp_ip_baru}")
                    settings["esp_ip"] = esp_ip_baru
                    save_config(settings)
                sock.sendto(b"SERVER_ACK", addr)
        except: time.sleep(1)

def get_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try: s.connect(("8.8.8.8", 80)); ip = s.getsockname()[0]
    except: ip = "127.0.0.1"
    finally: s.close()
    return ip

def open_browser():
    time.sleep(3)
    url = "http://localhost:5000"
    user_data_dir = os.path.join(os.getenv('TEMP'), 'JWS_Chrome_Profile')
    flags = [f'--user-data-dir={user_data_dir}', '--no-first-run', '--kiosk', '--autoplay-policy=no-user-gesture-required', '--disable-infobars', '--check-for-update-interval=31536000', url]
    browser_path = None
    possible_paths = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        os.path.expanduser(r"~\AppData\Local\Google\Chrome\Application\chrome.exe")
    ]
    for p in possible_paths:
        if os.path.exists(p): browser_path = p; break
    if browser_path:
        try:
            proc = subprocess.Popen([browser_path] + flags)
            proc.wait()
            os._exit(0) 
        except: pass

@app.route('/api_play_audio', methods=['GET'])
def api_play_audio():
    global current_stream
    filename = request.args.get('file')
    out_type = request.args.get('type') # 'hdmi' atau 'jack'
    
    file_path = os.path.join(AUDIO_FOLDER, filename)
    
    if not os.path.exists(file_path):
        return jsonify({"status": "error", "msg": "File not found"}), 404

    try:
        # Stop audio sebelumnya jika ada
        if current_stream:
            sd.stop()
            current_stream = None

        # Baca file audio
        data, fs = sf.read(file_path, dtype='float32')
        
        # Tentukan Output Device ID
        device_id = audio_devices.get(out_type, audio_devices["jack"])
        
        # Play Audio (Non-blocking)
        sd.play(data, fs, device=device_id)
        
        return jsonify({"status": "playing", "device": device_id})
    except Exception as e:
        print(f"Audio Error: {e}")
        return jsonify({"status": "error", "msg": str(e)}), 500

@app.route('/api_stop_audio', methods=['GET'])
def api_stop_audio():
    try:
        sd.stop()
        return jsonify({"status": "stopped"})
    except:
        return jsonify({"status": "error"})

if __name__ == '__main__':
    t = threading.Thread(target=udp_broadcast, daemon=True)
    t.start()
    threading.Thread(target=open_browser).start()
    print(f" SERVER READY | IP: {get_ip()}")
    app.run(host='0.0.0.0', port=5000, debug=True, use_reloader=False)

    #pyinstaller --noconsole --onefile server.py
    #pyinstaller --noconsole --onefile --icon=logo.ico server.py