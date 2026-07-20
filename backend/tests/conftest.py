"""
Pytest bootstrap: redirect the SQLite conversation store to an isolated
temp directory BEFORE any test module imports app.main (which imports
app.memory.conversation_store, which reads MANOS_DATA_DIR at import time).

Kenapa perlu ini: tanpa isolasi, tes akan memakai backend/data/manos_memory.db
yang sama dengan backend yang benar-benar berjalan. Selain mencemari data
asli, SQLite dengan journal_mode=WAL butuh membuat/menghapus/me-rename file
sidecar (-wal/-shm) tiap kali connect/checkpoint -- kalau folder tempat file
itu berada tidak mendukung penghapusan/rename secara andal (mis. mount
tersinkron/virtual), operasi itu gagal senyap dan meninggalkan file
.fuse_hidden* yang menumpuk, sampai akhirnya database gagal dibuka sama
sekali ("unable to open database file"). Redirect ke folder temp bersih
per sesi test menghindari kelas masalah ini sepenuhnya.

conftest.py di root folder tests/ dijamin diimpor pytest sebelum modul tes
mana pun dikumpulkan, jadi env var ini sudah terpasang sebelum baris
`from app.main import app` di test_*.py dieksekusi.
"""

import os
import tempfile

os.environ.setdefault("MANOS_DATA_DIR", tempfile.mkdtemp(prefix="manos-test-data-"))
