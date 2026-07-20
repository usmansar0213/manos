"""Regex constants, session defaults, and file-classification constants shared
across the chat routing layer (core/text_utils, turns/*, routing/dispatcher).
Kept isolated from any client/model imports so any module can depend on it
without risking circular imports.
"""

import re


ZERO_WIDTH_RE = re.compile(r"[​-‏‪-‮⁠-⁯﻿]+")
BULLET_RE = re.compile(r"[•‣⁃∙◦]+")
URL_RE = re.compile(r"https?://\S+|www\.\S+|<https?://[^>]+>", re.IGNORECASE)
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
MOJIBAKE_REPLACEMENTS = {
    "â€¢": "-",
    "â€¦": "...",
    "â¦": "...",
    "â€“": "-",
    "â€”": "-",
    "â€˜": "'",
    "â€™": "'",
    "â€œ": '"',
    "â€": '"',
}
WHITESPACE_RE = re.compile(r"\s+")
VSCODE_AGENT_PREFIX_RE = re.compile(r"^\s*(tanya\s+)?(vscode|vs code|copilot)(\s+agent)?\s*[:,\-]?\s*", re.IGNORECASE)
VSCODE_CREATION_RE = re.compile(
    r"\b(?:buat(?:kan)?|bikin(?:kan)?|create|creat|crate|greate?|generate)\b.*\b(?:html|htm|dashboard|dashboar|website|page|file|app|komponen|component|landing|form|formulir|pendaftaran|pendapftaran|ppdb|registrasi|registration)\b",
    re.IGNORECASE,
)
OPENAI_IMAGE_CREATION_RE = re.compile(
    r"\b(?:buat(?:kan)?|bikin(?:kan)?|create|generate)\b.*\b(?:gambar|image|jpg|jpeg|png|webp|ilustrasi|flyer|fliyer|poster|banner|pamflet|leaflet)\b",
    re.IGNORECASE,
)
PRESENTATION_CREATION_RE = re.compile(r"\b(?:buat(?:kan)?|bikin(?:kan)?|create|generate)\b.*\b(?:ppt|powerpoint|presentasi|presentation|slide|slides)\b", re.IGNORECASE)
QUICK_MOCKUP_RE = re.compile(r"\b(?:mockup|prototype|contoh)\b|\b(?:ngarang aja|bebas|terserah|asumsi(?:kan)?)\b", re.IGNORECASE)
OPEN_LAST_HTML_RE = re.compile(r"\b(?:buka|open)\b.*\b(?:file\s+)?html(?:nya)?\b", re.IGNORECASE)
LOCAL_SEARCH_RE = re.compile(r"\b(?:cari|carikan|temukan|find|search)\b.*\b(?:laptop|komputer|pc|windows|aplikasi|folder|file)\b", re.IGNORECASE)
LOCAL_INSPECT_FOLDER_RE = re.compile(r"\b(?:lihat|cek|periksa|buka|inspect)\b.*\bfolder\b", re.IGNORECASE)
LOCAL_CONTENT_READ_RE = re.compile(r"\b(?:baca(?:lah)?|telusuri|analisis|analyze|rangkum|fungsi(?:-fungsi)?|fungsional|menu(?:-menu)?(?:nya)?|lanjut)\b", re.IGNORECASE)
ATTACHMENT_STUDY_RE = re.compile(r"\b(?:pelajari|analisis|analyze|rangkum|baca|cek|olah)\b.*\b(?:data|file|dokumen|attachment|lampiran|ini)\b|\b(?:data|file|dokumen|attachment|lampiran)\s+ini\b", re.IGNORECASE)
ATTACHMENT_FOLLOWUP_RE = re.compile(r"^\s*(?:pelajari|analisis|analyze|rangkum|baca|cek|olah|review)(?:\s+(?:ini|dong|ya|file|data|lampiran|dokumen))*\s*$", re.IGNORECASE)
OPEN_LOCAL_FOLDER_IN_VSCODE_RE = re.compile(r"\b(?:buka|open|tambahkan|masukkan)\b.*\b(?:folder|project|proyek|aplikasi|app)?\b.*\b(?:vscode|vs code)\b|\b(?:vscode|vs code)\b.*\b(?:buka|open|tambahkan)\b.*\b(?:folder|project|proyek|aplikasi|app)?\b", re.IGNORECASE)
APP_IDENTIFY_RE = re.compile(r"\b(?:ini|itu)\b.*\b(?:aplikasi|app|project|proyek)\b.*\b(?:apa|jenis|tipe)\b|\baplikasi\s+apa\b", re.IGNORECASE)
DRIVE_ACCESS_RE = re.compile(r"\b(?:bisa|dapat|mampu)\b.*\b(?:akses|buka|lihat)\b.*\b(?:drive|disk|harddisk|folder|file)\b|\bdrive\s+lain\b|\bakses\s+file", re.IGNORECASE)
# Dipakai sebagai penyaring murah sebelum _vscode_local_tool_intent (yang
# memanggil VS Code Bridge/Copilot -- round-trip tambahan yang lambat).
# has_local_context gampang tetap True sepanjang sesi begitu satu folder
# pernah disebut, jadi tanpa penyaring ini hampir semua pesan lanjutan di
# sesi itu diam-diam membayar dua kali lipat latensi (router + jawaban).
LOCAL_TOOL_ROUTER_HINT_RE = re.compile(
    r"\b(?:file|folder|berkas|direktori|baca|lihat|buka|isi|struktur|fungsi|fitur|menu|kode|source|"
    r"project|proyek|aplikasi|dashboard|halaman|script|workspace|vscode|vs\s?code)\b",
    re.IGNORECASE,
)
LONG_INPUT_VSCODE_MIN_CHARS = 700
LONG_INPUT_VSCODE_MIN_LINES = 8
LONG_INPUT_STRUCTURE_RE = re.compile(r"(^|\n)\s*(?:[*-]\s+|[*-]?\s*\d+[.)]\s*|\d{1,2}[:.]\d{2}\s*(?:-|sampai|sd|s/d))|(^|\n)\s*[^\n]{1,80}:\s*$", re.IGNORECASE | re.MULTILINE)
HTML_CODE_BLOCK_RE = re.compile(r"```html\s*(.*?)```", re.IGNORECASE | re.DOTALL)
EMAIL_INDEX_RE = re.compile(r"\b(?:email|nomor|no\.?|ke)[\s:#-]*(\d{1,2})\b", re.IGNORECASE)
EMAIL_COUNT_RE = re.compile(r"\b(\d{1,2})\s+(?:email|e-mail|gmail|inbox|pesan\s+masuk|surat)\b", re.IGNORECASE)
EMAIL_SENDER_RE = re.compile(r"Pengirim\s*:\s*(.+?)(?=\s+Judul\s*:|\s+Subject\s*:|\s+Subjek\s*:|$)", re.IGNORECASE)
EMAIL_SUBJECT_RE = re.compile(r"(?:Judul|Subject|Subjek)\s*:\s*(.+?)(?=\s+Status\s*:|$)", re.IGNORECASE)
EMAIL_DRAFT_WORD_RE = re.compile(r"\b(?:balas|jawab|jawaban|jawawaban|reply|draf|draft|drafft)\b", re.IGNORECASE)
EMAIL_STATUS_DIRECT_RE = re.compile(r"\b(?:gmail|email|e-mail|inbox)\b.*\b(?:tersambung|terhubung|connect(?:ed)?|status|akun|dipakai|digunakan|terpakai|pakai)\b|\b(?:tersambung|terhubung|connect(?:ed)?|status|dipakai|digunakan|terpakai|pakai)\b.*\b(?:gmail|email|e-mail|inbox)\b", re.IGNORECASE)
EMAIL_UNREPLIED_DIRECT_RE = re.compile(r"\b(?:email|e-mail|gmail|inbox)\b.*\b(?:belum\s+(?:dibalas|terbalas)|perlu\s+(?:dibalas|reply)|unreplied)\b|\b(?:belum\s+(?:dibalas|terbalas)|unreplied)\b.*\b(?:email|e-mail|gmail|inbox)\b", re.IGNORECASE)
EMAIL_LATEST_DIRECT_RE = re.compile(r"\b(?:cek|check|lihat|baca|bacakan|tampilkan|ambil|periksa|ada)\b.*\b(?:email|e-mail|gmail|inbox|pesan\s+masuk|surat)\b|\b(?:email|e-mail|gmail|inbox|pesan\s+masuk|surat)\b.*\b(?:terakhir|terbaru|masuk|inbox|baru|apa|cek|check|lihat|baca|tampilkan)\b", re.IGNORECASE)
EMAIL_SEARCH_DIRECT_RE = re.compile(r"\b(?:cari|search|temukan|find|lihat|cek|baca)\b.*\b(?:email|e-mail|gmail|inbox|surat)\b.*\b(?:dari|pengirim|sender|subject|subjek|judul)\b|\b(?:email|e-mail|gmail)\b.*\b(?:dari|pengirim|sender|subject|subjek|judul)\b", re.IGNORECASE)
EMAIL_READ_INDEX_RE = re.compile(r"\b(?:baca|lihat|open|ringkas)\b.*\b(?:email|e-mail|gmail|inbox)?\s*(?:nomor|no\.?|ke)?\s*(\d{1,2})\b|\b(?:email|e-mail|gmail)\s*(?:nomor|no\.?|ke)\s*(\d{1,2})\b", re.IGNORECASE)
WHATSAPP_STATUS_DIRECT_RE = re.compile(r"\b(?:whatsapp|wa|pesan\s+wa|chat\s+wa)\b.*\b(?:tersambung|terhubung|connect(?:ed)?|status|aktif|koneksi|konfigurasi)\b|\b(?:tersambung|terhubung|connect(?:ed)?|status|aktif|koneksi|konfigurasi)\b.*\b(?:whatsapp|wa|pesan\s+wa|chat\s+wa)\b", re.IGNORECASE)
WHATSAPP_LATEST_DIRECT_RE = re.compile(r"\b(?:cek|check|lihat|baca|bacakan|tampilkan|ambil|periksa|ada)\b.*\b(?:whatsapp|wa|pesan\s+wa|chat\s+wa)\b|\b(?:whatsapp|wa|pesan\s+wa|chat\s+wa)\b.*\b(?:terakhir|terbaru|masuk|inbox|baru|apa|cek|check|lihat|baca|tampilkan|teratas)\b", re.IGNORECASE)
WHATSAPP_READ_INDEX_RE = re.compile(r"\b(?:baca|lihat|open|ringkas)\b.*\b(?:whatsapp|wa|pesan\s+wa|chat\s+wa)?\s*(?:nomor|no\.?|ke)?\s*(\d{1,2})\b|\b(?:whatsapp|wa|pesan\s+wa|chat\s+wa)\s*(?:nomor|no\.?|ke)\s*(\d{1,2})\b", re.IGNORECASE)
WHATSAPP_COUNT_RE = re.compile(r"\b(\d{1,2})\s*(?:pesan\s+)?(?:whatsapp|wa|pesan\s+wa|chat\s+wa)?\b|\b(?:whatsapp|wa|pesan\s+wa|chat\s+wa)?\s*(?:top|teratas|terbaru|terakhir)?\s*(?:ke)?(?:satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh)\b", re.IGNORECASE)
FOOTBALL_WORLD_CUP_SCHEDULE_RE = re.compile(r"\b(?:jadwal|schedule|pertandingan|match|laga)\b.*\b(?:bola|sepak\s*bola|piala\s+dunia|world\s+cup|fifa)\b|\b(?:piala\s+dunia|world\s+cup|fifa)\b.*\b(?:jadwal|schedule|pertandingan|match|laga|bola)\b", re.IGNORECASE)
SMALL_TALK_RE = re.compile(r"^\s*(?:h+a+(?:lo|llo)?|halo+|hello+|hi+|hai+|hey+|yo+|pagi|siang|sore|malam|apa\s+kabar|gimana\s+kabar(?:nya)?|bagaimana\s+kabar(?:nya)?|how\s+are\s+you(?:\s+(?:bro|sis|man|dude))?|what'?s\s+up(?:\s*,?\s*(?:bro|sis|man|dude))?|sup(?:\s+(?:bro|sis|man|dude))?|terima\s+kasih|makasih|thanks|thank\s+you)\s*[.!?]*\s*$", re.IGNORECASE)
SMALL_TALK_PHRASE_RE = re.compile(
    r"\b(?:halo+|h+a+(?:lo|llo)?|hello+|hi+|hai+|hey+|yo+|pagi|siang|sore|malam|"
    r"apa\s+kabar|gimana\s+kabar(?:nya)?|bagaimana\s+kabar(?:nya)?|how\s+are\s+you|"
    r"what'?s\s+up|sup|nama\s+siapa|terima\s+kasih|makasih|thanks|thank\s+you)\b",
    re.IGNORECASE,
)
SMALL_TALK_FILLER_RE = re.compile(r"\b(?:bro|sis|man|dude|bapak|pak|bu|ibu|min|admin|manos|m|ya|dong)\b", re.IGNORECASE)
IDENTITY_QUESTION_RE = re.compile(
    r"\b(?:nama\s+(?:kamu|anda|mu)|(?:kamu|anda)\s+siapa|siapa\s+(?:nama(?:mu)?|kamu|anda)|nggak\s+punya\s+nama|gak\s+punya\s+nama|ga\s+punya\s+nama|tidak\s+punya\s+nama|"
    r"(?:what(?:'s|\s+is)?|who(?:\s+are)?)\s+(?:is\s+)?(?:your\s+)?name|who\s+are\s+you)\b",
    re.IGNORECASE,
)


def is_small_talk_message(text: str) -> bool:
    value = WHITESPACE_RE.sub(" ", text or "").strip()
    if not value:
        return False
    if SMALL_TALK_RE.match(value):
        return True
    without_phrases = SMALL_TALK_PHRASE_RE.sub(" ", value)
    without_fillers = SMALL_TALK_FILLER_RE.sub(" ", without_phrases)
    leftover = re.sub(r"[\s,.;:!?'\"]+", "", without_fillers)
    return not leftover and bool(SMALL_TALK_PHRASE_RE.search(value))
MANOS_STATUS_RE = re.compile(r"\b(?:status|cek|check|periksa)\b.*\b(?:manos|semua\s+koneksi|koneksi|sistem|backend|frontend|bridge|gemini|gmail|whatsapp)\b|\b(?:manos|backend|frontend|bridge)\b.*\b(?:status|aktif|hidup|koneksi)\b", re.IGNORECASE)
LATENCY_DIAGNOSTIC_RE = re.compile(r"\b(?:latency|latensi|lambat|lama|delay|response\s*time|waktu\s+respons|kenapa\s+lambat)\b", re.IGNORECASE)
ROUTE_INTROSPECTION_RE = re.compile(r"\b(?:jalur|route|routing|trace|lane|sumber)\b.*\b(?:apa|mana|query|pakai|masuk|tampilkan|kenapa)\b|\b(?:kenapa)\b.*\b(?:gemini|vscode|web|backend)\b", re.IGNORECASE)
LOCAL_FILE_STATS_RE = re.compile(r"\b(?:file)\b.*\b(?:terbaru|terakhir|terbesar|paling\s+besar|largest|newest|recent)\b|\b(?:terbaru|terbesar|largest|newest)\b.*\bfile\b", re.IGNORECASE)
WEB_WEATHER_RE = re.compile(r"\b(?:cuaca|weather|hujan|panas|suhu)\b", re.IGNORECASE)
WEB_FX_RE = re.compile(r"\b(?:kurs|nilai\s+tukar|exchange\s+rate|usd|dollar|dolar|idr|rupiah|sgd|eur|jpy)\b", re.IGNORECASE)
WEB_STOCK_RE = re.compile(r"\b(?:saham|stock|harga\s+saham|ihsg|bbca|bbri|tsla|aapl|googl|msft|nvda)\b", re.IGNORECASE)
WEB_NEWS_RE = re.compile(r"\b(?:berita|news|terbaru\s+tentang|kabar\s+terbaru)\b", re.IGNORECASE)
PRAYER_SCHEDULE_RE = re.compile(r"\b(?:jadwal|waktu|jam|cek|lihat|tampilkan)\b.*\b(?:sholat|shalat|salat|prayer|subuh|dzuhur|zuhur|ashar|asar|maghrib|isya)\b|\b(?:sholat|shalat|salat|prayer)\b.*\b(?:jadwal|waktu|jam|hari\s+ini|today)\b", re.IGNORECASE)
FOOTBALL_CLUB_SCHEDULE_RE = re.compile(r"\b(?:persib|persija|persebaya|arema|bali\s+united|psm|pss|borneo\s+fc|madura\s+united|liga\s*1)\b.*\b(?:main|bermain|tanding|pertandingan|jadwal|kapan|lawan)\b|\b(?:kapan|jadwal)\b.*\b(?:persib|persija|persebaya|arema|bali\s+united|psm|pss|borneo\s+fc|madura\s+united|liga\s*1)\b", re.IGNORECASE)
# Dipakai sebagai penyaring murah (broad, sengaja longgar) sebelum
# _web_info_intent (yang memanggil LLM). Enam regex sempit di atas
# (FOOTBALL_*_RE, WEB_*_RE) dulu langsung dipakai untuk memutuskan rute --
# gampang salah tangkap karena cuma cocokkan kata kunci, bukan maksud
# kalimat (contoh nyata: "Prediksi kamu siapa pemenang Piala Dunia Bola
# 2026?" ke-match rute jadwal cuma karena urutan kata "piala dunia ... bola",
# padahal user tanya prediksi/opini, bukan jadwal). Sekarang regex ini cuma
# jadi filter awal biar pesan yang jelas tidak menyinggung topik ini sama
# sekali tidak perlu memanggil LLM; keputusan intent sesungguhnya diserahkan
# ke LLM lewat _web_info_intent supaya paham konteks kalimat, bukan cuma
# kata kunci.
WEB_INFO_HINT_RE = re.compile(
    r"\b(?:cuaca|weather|hujan|panas|suhu|kurs|nilai\s+tukar|exchange\s+rate|usd|dollar|dolar|idr|rupiah|sgd|eur|jpy|"
    r"saham|stock|ihsg|bbca|bbri|tsla|aapl|googl|msft|nvda|berita|news|"
    r"jadwal|schedule|hasil|skor|score|menang|winner|pertandingan|match|laga|bola|sepak\s*bola|piala\s+dunia|world\s+cup|fifa|"
    r"sholat|shalat|salat|prayer|subuh|dzuhur|zuhur|ashar|asar|maghrib|isya|"
    r"persib|persija|persebaya|arema|bali\s+united|psm|pss|borneo\s+fc|madura\s+united|liga\s*1)\b",
    re.IGNORECASE,
)
WEB_INFO_INTENTS = {
    "football-world-cup-schedule",
    "football-world-cup-result",
    "football-club-schedule",
    "weather",
    "fx",
    "stock",
    "news",
}
CALENDAR_TASK_RE = re.compile(r"\b(?:jadwalkan|buat\s+reminder|ingatkan|agenda(?:nya)?|kalender|calendar|reminder|ubah\s+jadwal|hapus\s+reminder)\b|\b(?:lihat|cek|tampilkan|baca)\b.*\bjadwal\s+(?:saya|ku|ini)\b|\b(?:sudah|udah)\s+masuk\s+belum\b", re.IGNORECASE)
CALENDAR_CONNECTOR_SETUP_RE = re.compile(r"\b(?:aktifkan|sambungkan|menyambungkan|hubungkan|menghubungkan|koneksikan|setup|set\s*up|konfigurasi|buat(?:kan)?|implementasikan|tambahkan)\b.*\b(?:calendar|kalender|google\s+calendar|connector|konektor)\b|\b(?:calendar|kalender|google\s+calendar)\b.*\b(?:aktif|tersambung|terhubung|connector|konektor)", re.IGNORECASE)
MEMORY_DIRECT_RE = re.compile(r"\b(?:ingat\s+bahwa|simpan\s+ke\s+memory|apa\s+yang\s+kamu\s+ingat|hapus\s+memory|memory)\b", re.IGNORECASE)
VOICE_CONTROL_RE = re.compile(r"\b(?:nyalakan|matikan|stop|aktifkan|nonaktifkan)\b.*\b(?:suara|speaker|voice|mic|mikrofon|microphone|bicara)\b", re.IGNORECASE)
MEDIA_PLAY_RE = re.compile(r"\b(?:putar(?:kan)?|mainkan|play|buka|nyalakan|setel|cari(?:kan)?|temukan)\b.*\b(?:musik|lagu|video|youtube|spotify|mp3|mp4|media)\b|\b(?:musik|lagu|video|youtube|spotify|mp3|mp4|media)\b.*\b(?:putar(?:kan)?|mainkan|play|buka|nyalakan|setel|cari(?:kan)?|temukan)\b", re.IGNORECASE)
MEDIA_FOLLOWUP_PLAY_RE = re.compile(r"^\s*(?:tolong\s+)?(?:putar(?:kan)?|mainkan|play|setel)\b", re.IGNORECASE)
MEDIA_CONTROL_RE = re.compile(r"\b(?:pause|jeda|resume|lanjutkan|stop|hentikan|volume)\b.*\b(?:musik|lagu|video|media|suara)\b", re.IGNORECASE)
MARKETPLACE_RE = re.compile(r"\b(?:belikan|beli(?:kan)?|beliin|elikan|carikan|checkout|pesankan|order(?:kan)?|buy)\b(?:\s+\S+){0,12}|\b(?:tokopedia|toped)\b.*\b(?:belikan|beli(?:kan)?|beliin|elikan|carikan|checkout|pesankan|order(?:kan)?|buy|cari)\b", re.IGNORECASE)
DEFAULT_SESSION_ID = "default"
ATTACHMENT_TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".json", ".html", ".htm", ".css", ".js", ".jsx", ".ts", ".tsx", ".py", ".xml", ".yaml", ".yml", ".sql"}
MUSIC_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".avi", ".mov", ".wmv"}
MAX_ATTACHMENT_BYTES = 50 * 1024 * 1024
MAX_ATTACHMENT_TEXT_CHARS = 12000
MAX_LOCAL_TEXT_CHARS = 30000
