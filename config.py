"""
Konfigurasi untuk API keys dan pengaturan sensitif.

Prioritas: baca dari variabel lingkungan `GOOGLE_MAPS_API_KEY` jika tersedia.
Ini membuatnya mudah menjalankan aplikasi tanpa mengedit file ini langsung.
"""
import os

# Ambil API key dari environment variable jika diset, atau None
GOOGLE_MAPS_API_KEY = os.environ.get('GOOGLE_MAPS_API_KEY') or None

# Untuk pengembangan lokal Anda juga bisa langsung menuliskan kunci di bawah,
# tapi jangan commit kunci sensitif ke repositori.
# Example (commented):
# GOOGLE_MAPS_API_KEY = 'AIza...'