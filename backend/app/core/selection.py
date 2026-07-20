"""Kontrak selection-flow bersama untuk skill yang menampilkan daftar
kandidat bernomor ke pengguna (marketplace, email, dan skill lain di masa
depan) -- lihat CATATAN_PROYEK.md bagian hardening routing.

Kenapa ini modul terpisah, bukan logic ad hoc per skill: tanpa kontrak
bersama, "pilih nomor 2" gampang disalahartikan classifier/LLM sebagai
pesan baru, dan kalau dua skill sama-sama pernah menampilkan daftar
bernomor di sesi yang sama (mis. marketplace lalu email), tidak ada aturan
jelas nomor itu merujuk ke daftar yang mana. Modul ini menyediakan:

1. Ekstraksi index (1..N) dari berbagai bentuk kalimat: "nomor 2", "no 2",
   "pilih 2", "yang ke-2", angka kata ("dua"), atau cuma "2" polos.
2. Deteksi penolakan index tertentu ("bukan nomor 1") dan pembatalan
   generik ("batal", "gak jadi").
3. State pendingSelection di working_context: domain mana yang "punya"
   nomor berikutnya -- selalu di-set ulang oleh skill yang PALING TERAKHIR
   menampilkan daftar bernomor ("daftar terakhir menang"), termasuk lintas
   domain berbeda (marketplace -> email atau sebaliknya).

Policy yang diimplementasikan di dispatcher (lihat _selection_followup_lane):
kalau ada pendingSelection aktif dan pesan user terlihat seperti balasan
selection (nomor/kata bilangan/pembatalan), request itu SELALU diproses
lewat jalur backend deterministik ini -- sebelum classifier LLM apa pun
sempat memprosesnya sebagai query baru.
"""

import re

from ..memory.conversation_store import get_working_context, update_working_context

_WORD_TO_INDEX = {
    "pertama": 1, "satu": 1,
    "kedua": 2, "dua": 2,
    "ketiga": 3, "tiga": 3,
    "keempat": 4, "empat": 4,
    "kelima": 5, "lima": 5,
    "keenam": 6, "enam": 6,
    "ketujuh": 7, "tujuh": 7,
    "kedelapan": 8, "delapan": 8,
    "kesembilan": 9, "sembilan": 9,
    "kesepuluh": 10, "sepuluh": 10,
}
_WORDS_ALTERNATION = "|".join(sorted(_WORD_TO_INDEX.keys(), key=len, reverse=True))

SELECTION_INDEX_RE = re.compile(
    r"\b(?:nomor|no\.?|pilih(?:kan)?|ambil|buka|baca|ringkas|yang\s+ke-?|ke-?)\s*(\d{1,2})\b"
    r"|^\s*(\d{1,2})\s*$",
    re.IGNORECASE,
)

_SELECTION_WORD_RE = re.compile(
    rf"\b(?:nomor|no\.?|pilih(?:kan)?|ambil|buka|baca|ringkas|yang(?:\s+ke)?)\s*({_WORDS_ALTERNATION})\b"
    rf"|^\s*({_WORDS_ALTERNATION})\s*$",
    re.IGNORECASE,
)

_NEGATION_RE = re.compile(r"\b(?:bukan|jangan|nggak|ga|gak|tidak)\b", re.IGNORECASE)

SELECTION_CANCEL_RE = re.compile(
    r"\b(?:batal(?:kan)?|gak\s*jadi|nggak\s*jadi|tidak\s*jadi|skip(?:\s+aja)?|lupakan|lain\s*kali|cancel)\b",
    re.IGNORECASE,
)


def extract_selection_index(message: str, max_index: int = 10) -> int | None:
    """Return index 1-based kalau pesan merujuk ke salah satu kandidat
    bernomor dalam rentang 1..max_index, atau None kalau tidak."""
    text = (message or "").strip()
    if not text:
        return None
    match = SELECTION_INDEX_RE.search(text)
    if match:
        value = int(match.group(1) or match.group(2))
        return value if 1 <= value <= max_index else None
    word_match = _SELECTION_WORD_RE.search(text)
    if word_match:
        word = (word_match.group(1) or word_match.group(2) or "").lower()
        value = _WORD_TO_INDEX.get(word)
        return value if value and 1 <= value <= max_index else None
    return None


def is_cancel_message(message: str) -> bool:
    return bool(SELECTION_CANCEL_RE.search(message or ""))


def is_reject_specific_index(message: str, max_index: int = 10) -> bool:
    """True kalau pesan menolak nomor tertentu ("bukan nomor 1", "jangan
    yang kedua") -- beda makna dari MEMILIH nomor itu, jadi harus dicek
    SEBELUM extract_selection_index dipakai untuk memilih kandidat."""
    text = message or ""
    if not _NEGATION_RE.search(text):
        return False
    return extract_selection_index(text, max_index=max_index) is not None


def looks_like_selection_reply(message: str, max_index: int = 10) -> bool:
    """Gate murah (tanpa LLM) buat dispatcher: apakah pesan ini SECARA UMUM
    terlihat seperti balasan terhadap daftar kandidat bernomor -- baik itu
    memilih, menolak nomor tertentu, atau membatalkan. Handler domain yang
    sesungguhnya (marketplace/email) tetap yang memutuskan final valid atau
    tidak; ini cuma gate awal supaya dispatcher tahu request ini WAJIB
    diprioritaskan ke jalur deterministik, bukan classifier/LLM."""
    if is_cancel_message(message):
        return True
    if is_reject_specific_index(message, max_index=max_index):
        return True
    return extract_selection_index(message, max_index=max_index) is not None


def set_pending_selection(session_id: str, domain: str, count: int) -> None:
    """Skill yang menampilkan daftar bernomor WAJIB memanggil ini supaya
    follow-up nomor dari user tahu daftar mana yang dimaksud. Daftar
    terakhir yang ditampilkan selalu menang (overwrite penuh key ini),
    termasuk lintas domain berbeda."""
    if count <= 0:
        return
    update_working_context(session_id, {"pendingSelection": {"domain": domain, "count": count}})


def get_pending_selection(session_id: str) -> dict | None:
    pending = (get_working_context(session_id) or {}).get("pendingSelection")
    if not isinstance(pending, dict) or not pending.get("domain") or not pending.get("count"):
        return None
    return pending


def clear_pending_selection(session_id: str) -> None:
    update_working_context(session_id, {"pendingSelection": {"domain": None, "count": 0}})
