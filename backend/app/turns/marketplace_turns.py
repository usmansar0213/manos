"""Marketplace intent handling: prepare approved browser opens for shopping sites.

ManOs can help the user reach a marketplace search/product page, but it must
not complete checkout, payment, or account actions automatically.
"""

import re
from html import unescape
import json
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request as UrlRequest, urlopen

from ..core.patterns import WHITESPACE_RE, is_small_talk_message
from ..core.selection import clear_pending_selection, set_pending_selection
from ..memory.conversation_store import get_working_context, update_working_context


TOKOPEDIA_SEARCH_SOURCE = "Tokopedia search"
MARKETPLACE_FOLLOWUP_BLOCK_RE = re.compile(
    r"\b(?:agenda(?:nya)?|jadwal(?:nya)?|kalender|calendar|reminder|email|gmail|whatsapp|vscode|vs\s*code|status|koneksi|flyer|fliyer|poster|banner|gambar|image|jpg|jpeg|png|webp|presentasi|ppt|slide)\b",
    re.IGNORECASE,
)


PRICE_WORDS = {
    "satu": 1,
    "dua": 2,
    "tiga": 3,
    "empat": 4,
    "lima": 5,
    "enam": 6,
    "tujuh": 7,
    "delapan": 8,
    "sembilan": 9,
    "sepuluh": 10,
}


def _budget_filter_from_text(text: str) -> dict | None:
    match = re.search(r"\b(?:budget|harga|maks(?:imal)?|sekitar)\s+(\d+(?:[,.]\d+)?|satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh)\s*(?:juta|jutaan|jt)\b", text or "", re.IGNORECASE)
    if not match:
        return None
    raw_value = match.group(1).lower()
    value = PRICE_WORDS.get(raw_value)
    if value is None:
        value = float(raw_value.replace(",", "."))
    amount = int(value * 1_000_000)
    if "jutaan" in match.group(0).lower() or "sekitar" in match.group(0).lower():
        return {"pmin": max(0, int(amount * 0.8)), "pmax": int(amount * 1.5)}
    return {"pmax": amount}


def _strip_budget_terms(text: str) -> str:
    return re.sub(r"\b(?:budget|harga|maks(?:imal)?|sekitar)\s+(?:\d+(?:[,.]\d+)?|satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh)\s*(?:juta|jutaan|jt)\b", " ", text or "", flags=re.IGNORECASE)


def _tokopedia_search_url(query: str, price_filter: dict | None = None) -> str:
    url = f"https://www.tokopedia.com/search?st=product&q={quote(query)}"
    if price_filter:
        if price_filter.get("pmin") is not None:
            url += f"&pmin={price_filter['pmin']}"
        if price_filter.get("pmax") is not None:
            url += f"&pmax={price_filter['pmax']}"
    return url


def _latest_marketplace_intent_text(message: str) -> str:
    text = message or ""
    intent_matches = list(
        re.finditer(
            r"\b(?:belikan|beli(?:kan)?|beliin|elikan|carikan|cariin|cari|find|buy|get\s+me|checkout|pesankan|order(?:kan)?)\b",
            text,
            re.IGNORECASE,
        )
    )
    if not intent_matches:
        return text
    segment = text[intent_matches[-1].start():]
    return re.split(r"[\r\n.!?]+", segment, maxsplit=1)[0] or segment


def _marketplace_query_from_message(message: str) -> str:
    cleaned = re.sub(
        r"\b(?:tolong|please|dong|ya|saya|aku|gue|gua|kami|me|for\s+me|i|want|to|belikan|beli(?:kan)?|beliin|elikan|carikan|cariin|cari|find|buy|get|checkout|pesankan|order(?:kan)?|di|at|on|from|tokopedia|toped|official\s+store|toko\s+resmi)\b",
        " ",
        _strip_budget_terms(_latest_marketplace_intent_text(message)),
        flags=re.IGNORECASE,
    )
    query = WHITESPACE_RE.sub(" ", cleaned).strip(" :'\".,!?;()[]{}")
    query = re.sub(r"^\d+\s+", "", query)
    if re.fullmatch(r"motor\s+listrik", query or "", re.IGNORECASE):
        query = "sepeda motor listrik"
    if re.fullmatch(r"iphone\s+\d{1,2}(?:\s+(?:pro|max|plus|air))*", query or "", re.IGNORECASE):
        query = f"{query} garansi resmi"
    return query or "iPhone 17 garansi resmi"


def _marketplace_followup_query(message: str, session_id: str) -> str | None:
    if is_small_talk_message(message or ""):
        return None
    if MARKETPLACE_FOLLOWUP_BLOCK_RE.search(message or ""):
        return None
    context = get_working_context(session_id)
    marketplace = context.get("lastMarketplace") or {}
    base_query = str(marketplace.get("query") or "").strip()
    if not base_query:
        return None
    if _selection_index_from_message(message) is not None:
        return None

    cleaned = re.sub(
        r"\b(?:bebas(?:lah)?|yang|dari|bahan|pilih(?:kan)?|carikan|cari|tokopedia|toped|saja|aja|dong|ya|kamu)\b",
        " ",
        _strip_budget_terms(message),
        flags=re.IGNORECASE,
    )
    spec = WHITESPACE_RE.sub(" ", cleaned).strip(" :'\".,!?;()[]{}")
    if not spec:
        return None

    # Jika user memulai ulang permintaan dengan kata-kata shopping yang jelas
    # dan spesifikasi hanya sebuah produk baru (bukan perbaikan seperti "yang lebih murah"),
    # gunakan permintaan baru daripada meneruskan konteks lastMarketplace.
    if re.match(
        r"^\s*(?:\d+\s+)?(?:please\s+)?(?:(?:i\s+want\s+to\s+)?(?:belikan|beli(?:kan)?|beliin|elikan|carikan|cariin|cari|find|buy|get\s+me|checkout|pesankan|order(?:kan)?))\b",
        message or "",
        flags=re.IGNORECASE,
    ) and not re.search(r"\b(?:yang|dari|untuk|dengan|lebih|lagi|selain|juga|seperti|baru|lain|serupa)\b", spec, re.IGNORECASE):
        return None

    if spec.lower() in base_query.lower():
        return base_query
    return WHITESPACE_RE.sub(" ", f"{base_query} {spec}").strip()


def _selection_index_from_message(message: str) -> int | None:
    text = message or ""
    match = re.search(
        r"\b(?:nomor|no\.?|number|choose|pick|pilih|ambil|beli|yang(?:\s+ke)?)\s*([1-3])\b|^\s*([1-3])\s*$",
        text,
        re.IGNORECASE,
    )
    if not match:
        word_match = re.search(
            r"\b(?:nomor|no\.?|number|choose|pick|pilih|ambil|beli|yang(?:\s+ke)?)\s*(satu|dua|tiga|one|two|three|first|second|third)\b|^\s*(satu|dua|tiga|one|two|three|first|second|third)\s*$",
            text,
            re.IGNORECASE,
        )
        if not word_match:
            return None
        word = (word_match.group(1) or word_match.group(2) or "").lower()
        word_to_index = {
            "satu": 0,
            "one": 0,
            "first": 0,
            "dua": 1,
            "two": 1,
            "second": 1,
            "tiga": 2,
            "three": 2,
            "third": 2,
        }
        return word_to_index.get(word)
    value = match.group(1) or match.group(2)
    return int(value) - 1


def _is_selection_rejection_message(message: str) -> bool:
    return bool(
        re.search(
            r"\b(?:bukan|jangan|nggak|ga|gak|not|don't)\s+(?:nomor|no\.?|number|yang\s+ke)?\s*(?:1|satu|pertama|one|first)\b",
            message or "",
            re.IGNORECASE,
        )
    )


def _is_marketplace_selection_message(message: str) -> bool:
    return _selection_index_from_message(message) is not None


def _candidate_from_object(item: dict) -> dict | None:
    name = item.get("name") or item.get("title") or item.get("productName") or item.get("product_name")
    url = item.get("url") or item.get("product_url") or item.get("productURL") or item.get("link")
    rating = item.get("rating") or item.get("ratingAverage") or item.get("rating_average") or item.get("ratingScore")
    price = item.get("price") or item.get("priceText") or item.get("price_text") or item.get("priceFormat")
    shop = item.get("shopName") or item.get("shop_name") or item.get("shop") or item.get("merchantName")
    if isinstance(shop, dict):
        shop = shop.get("name") or shop.get("shopName")
    try:
        rating_value = float(str(rating).replace(",", ".")) if rating not in (None, "") else None
    except ValueError:
        rating_value = None
    if not name or not url or rating_value is None:
        return None
    url = str(url)
    if url.startswith("//"):
        url = "https:" + url
    if url.startswith("/"):
        url = "https://www.tokopedia.com" + url
    if "tokopedia.com" not in url.lower():
        return None
    return {
        "name": WHITESPACE_RE.sub(" ", str(name)).strip(),
        "url": url.split("?", 1)[0],
        "rating": rating_value,
        "price": WHITESPACE_RE.sub(" ", str(price)).strip() if price else None,
        "shop": WHITESPACE_RE.sub(" ", str(shop)).strip() if shop else None,
    }


def _walk_candidates(value) -> list[dict]:
    found = []
    if isinstance(value, dict):
        candidate = _candidate_from_object(value)
        if candidate:
            found.append(candidate)
        for child in value.values():
            found.extend(_walk_candidates(child))
    elif isinstance(value, list):
        for child in value:
            found.extend(_walk_candidates(child))
    return found


def _fetch_json_url(url: str) -> dict:
    request = UrlRequest(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36",
            "Accept": "application/json,text/plain,*/*",
            "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8",
            "Referer": "https://www.tokopedia.com/",
        },
    )
    with urlopen(request, timeout=18) as response:
        return json.loads(response.read().decode("utf-8", errors="ignore"))


def _fetch_tokopedia_candidates(query: str) -> list[dict]:
    encoded = quote(query)
    urls = [
        f"https://ace.tokopedia.com/search/v2.5/product?q={encoded}&source=universe&st=product&rows=20&start=0",
        f"https://ace.tokopedia.com/search/product/v3?q={encoded}&st=product&rows=20&start=0",
    ]
    candidates = []
    for url in urls:
        try:
            candidates.extend(_walk_candidates(_fetch_json_url(url)))
        except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError):
            continue

    unique = {}
    for candidate in candidates:
        if not _is_relevant_marketplace_candidate(query, candidate):
            continue
        key = candidate["url"].lower()
        if key not in unique or candidate["rating"] > unique[key]["rating"]:
            unique[key] = candidate
    api_candidates = sorted(unique.values(), key=lambda item: item["rating"], reverse=True)[:3]
    if len(api_candidates) >= 3:
        return api_candidates

    browser_candidates = _fetch_tokopedia_candidates_with_browser(query)
    if browser_candidates:
        return browser_candidates
    # Fallback: keep partial API candidates (1-2 items) instead of failing hard.
    return api_candidates


def _sold_count_value(text: str | None) -> int:
    if not text:
        return 0
    match = re.search(r"(\d+(?:[,.]\d+)?)\s*(rb|ribu|jt|juta)?\+?\s+terjual", text, re.IGNORECASE)
    if not match:
        return 0
    value = float(match.group(1).replace(",", "."))
    suffix = (match.group(2) or "").lower()
    if suffix in {"rb", "ribu"}:
        value *= 1000
    elif suffix in {"jt", "juta"}:
        value *= 1_000_000
    return int(value)


def _price_value(text: str | None) -> int | None:
    if not text:
        return None
    match = re.search(r"rp\s*([\d.]+)", text, re.IGNORECASE)
    if not match:
        return None
    return int(match.group(1).replace(".", ""))


def _is_relevant_marketplace_candidate(query: str, candidate: dict) -> bool:
    if not _is_relevant_marketplace_product(query, str(candidate.get("name") or "")):
        return False
    if "motor listrik" in (query or "").lower() or "sepeda motor listrik" in (query or "").lower():
        price = _price_value(str(candidate.get("price") or ""))
        if price is not None and price < 1_000_000:
            return False
    return True


def _is_relevant_marketplace_product(query: str, name: str) -> bool:
    lowered_query = (query or "").lower()
    lowered_name = (name or "").lower()
    if "iphone" in lowered_query:
        accessory_words = (
            "case", "casing", "tempered", "glass", "magsafe", "magfit", "anti gores",
            "lens protector", "camera lens", "cover", "soft box", "softcase", "hardcase",
            "charger", "powerbank", "power bank", "kabel", "cable", "cord", "usb", "adaptor",
            "adapter", "ugreen", "vivan", "hagibis", "kepala charger", "pelindung", "kamera",
            "ring metal", "ring pelindung",
        )
        if any(word in lowered_name for word in accessory_words):
            return False
    if "motor listrik" in lowered_query or "sepeda motor listrik" in lowered_query:
        vehicle_terms = (
            "motor listrik", "sepeda motor listrik", "kendaraan listrik", "electric motorcycle",
            "electric moped", "electric scooter", "polytron fox", "alva", "gesits", "viar", "uwinfly",
            "united", "smoot", "selis", "volta", "yadea", "exotic",
        )
        hard_accessory_words = (
            "pembersih", "scrub", "descaling", "cleaner", "foam", "busa", "cat semprot",
            "helm", "holder", "dudukan", "braket", "bracket", "sparepart", "aksesoris",
            "cover", "sarung", "impact wrench", "cordless", "brushless motor", "drill", "grinder",
            "rotary hammer", "bor", "gerinda", "baut", "mur", "obeng", "dinamo", "mainan",
            "ornamen", "stang", "setang", "spion", "lampu", "kabel", "cable", "kampas",
            "rem", "tromol", "brake",
        )
        accessory_words = (
            "charger", "cas", "aki", "baterai", "kunci",
        )
        if any(word in lowered_name for word in hard_accessory_words):
            return False
        has_vehicle_term = any(term in lowered_name for term in vehicle_terms)
        has_accessory_term = any(word in lowered_name for word in accessory_words)
        if has_accessory_term and not has_vehicle_term:
            return False
        if not has_vehicle_term:
            return False
    return True


def _candidate_from_rendered_text(query: str, href: str, text: str) -> dict | None:
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    if not lines:
        return None
    bad_name_re = re.compile(
        r"^(?:product-image|beli lokal|mall|power shop|\d+%|rp[\d.,]+|hemat\b|bisa cod|[0-5](?:[,.]\d)|\d+(?:[,.]\d+)?\s*(?:rb|ribu|jt|juta)?\+?\s+terjual)$",
        re.IGNORECASE,
    )
    name = next((line for line in lines if not bad_name_re.search(line) and len(line) >= 12), lines[0])
    if not _is_relevant_marketplace_product(query, name):
        return None
    rating = None
    for line in lines:
        if re.fullmatch(r"[0-5](?:[,.]\d)", line):
            rating = float(line.replace(",", "."))
            break
    if rating is None:
        return None
    price = next((line for line in lines if line.startswith("Rp")), None)
    sold_text = next((line for line in lines if "terjual" in line.lower()), None)
    sold_index = lines.index(sold_text) if sold_text in lines else -1
    shop = lines[sold_index + 1] if sold_index >= 0 and sold_index + 1 < len(lines) else None
    return {
        "name": WHITESPACE_RE.sub(" ", unescape(name)).strip(),
        "url": href.split("?", 1)[0],
        "rating": rating,
        "price": price,
        "shop": shop,
        "soldText": sold_text,
        "soldCount": _sold_count_value(sold_text),
    }


def _fetch_tokopedia_candidates_with_browser(query: str) -> list[dict]:
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except ImportError:
        return []

    search_url = f"https://www.tokopedia.com/search?st=product&q={quote(query)}"
    candidates = []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=False,
                args=["--window-position=-32000,-32000", "--window-size=1200,900"],
            )
            page = browser.new_page(locale="id-ID")
            try:
                page.goto(search_url, wait_until="domcontentloaded", timeout=45_000)
                page.wait_for_timeout(7_000)
                for _ in range(3):
                    page.mouse.wheel(0, 1800)
                    page.wait_for_timeout(1_500)
                rendered_items = page.eval_on_selector_all(
                    'a[href*="tokopedia.com/"]',
                    """
                    els => els
                      .map(a => ({ href: a.href, text: a.innerText }))
                      .filter(x => x.text.includes('Rp') && /\\n[0-5]\\.\\d\\n/.test(x.text))
                      .slice(0, 140)
                    """,
                )
            finally:
                browser.close()
    except Exception:  # noqa: BLE001 - marketplace lookup falls back gracefully
        return []

    unique = {}
    for item in rendered_items:
        candidate = _candidate_from_rendered_text(query, str(item.get("href") or ""), str(item.get("text") or ""))
        if not candidate:
            continue
        if not _is_relevant_marketplace_candidate(query, candidate):
            continue
        key = candidate["url"].lower()
        if key not in unique:
            unique[key] = candidate
    candidates = list(unique.values())
    candidates.sort(key=lambda item: (item.get("rating") or 0, item.get("soldCount") or 0), reverse=True)
    return candidates[:3]


def _format_candidate(candidate: dict, index: int) -> str:
    price = f" - {candidate['price']}" if candidate.get("price") else ""
    shop = f" - {candidate['shop']}" if candidate.get("shop") else ""
    sold = f" - {candidate['soldText']}" if candidate.get("soldText") else ""
    return f"{index}. {candidate['name']}{price}{shop}{sold} - rating {candidate['rating']:.1f}"


def _marketplace_selection_turn(message: str, session_id: str) -> dict | None:
    index = _selection_index_from_message(message)
    context = get_working_context(session_id)
    marketplace = context.get("lastMarketplace") or {}
    candidates = marketplace.get("candidates") or []
    if _is_selection_rejection_message(message):
        if not candidates:
            return {
                "capability": "Automation",
                "department": "operations",
                "agent": "Marketplace Agent",
                "objectives": ["Meminta pengguna mengulang pilihan produk"],
                "tasks": ["Cek kandidat dari konteks terakhir", "Minta user memilih nomor kandidat yang tersedia"],
                "actionType": None,
                "resultText": "I do not have an active candidate list to choose from. Please mention the product again and I will show the options.",
                "memoryProposal": None,
                "aiSource": "marketplace-router",
            }
        return {
            "capability": "Automation",
            "department": "operations",
            "agent": "Marketplace Agent",
            "objectives": ["Meminta pengguna memilih kandidat selain nomor satu"],
            "tasks": ["Deteksi penolakan nomor satu", "Minta user memilih nomor lain dari daftar yang sama"],
            "actionType": None,
            "resultText": "Okay, not number 1. Please choose number 2 or 3 from the same list.",
            "memoryProposal": None,
            "aiSource": "marketplace-router",
        }
    if index is None:
        return None
    if not candidates:
        return {
            "capability": "Automation",
            "department": "operations",
            "agent": "Marketplace Agent",
            "objectives": ["Meminta pengguna mengulang pencarian sebelum memilih nomor"],
            "tasks": ["Cek kandidat dari konteks", "Hindari salah tafsir nomor sebagai query baru"],
            "actionType": None,
            "resultText": "I do not have an active candidate list to choose from. Please mention the product again and I will show the options.",
            "memoryProposal": None,
            "aiSource": "marketplace-router",
        }
    if index >= len(candidates):
        return None
    selected = candidates[index]
    # Selesai: hapus pendingSelection dan buang daftar kandidat supaya
    # nomor lama tidak nyangkut dan salah kepilih lagi kalau user
    # menyebut angka lain nanti untuk keperluan yang tidak berkaitan.
    clear_pending_selection(session_id)
    update_working_context(session_id, {"lastMarketplace": {"query": marketplace.get("query"), "priceFilter": marketplace.get("priceFilter")}})
    return {
        "capability": "Automation",
        "department": "operations",
        "agent": "Marketplace Agent",
        "objectives": ["Membuka produk marketplace yang dipilih pengguna"],
        "tasks": ["Ambil pilihan dari konteks", "Minta approval sebelum membuka browser eksternal"],
        "actionType": "open_marketplace",
        "resultText": (
            f"You selected number {index + 1}: {selected['name']}. "
            "I need your approval before opening the product page in the browser. Checkout and payment will still be done manually by you."
        ),
        "actionPayload": {
            "marketplace": "tokopedia",
            "url": selected["url"],
            "query": selected["name"],
        },
        "memoryProposal": None,
        "aiSource": "marketplace-router",
    }


def _has_marketplace_context(session_id: str) -> bool:
    marketplace = (get_working_context(session_id).get("lastMarketplace") or {})
    return bool(marketplace.get("query") or marketplace.get("candidates"))


def _is_marketplace_followup_message(message: str, session_id: str) -> bool:
    if _is_marketplace_selection_message(message):
        return True
    return _marketplace_followup_query(message, session_id) is not None


def _marketplace_turn(message: str, session_id: str = "default") -> dict:
    selection = _marketplace_selection_turn(message, session_id)
    if selection:
        return selection

    context = get_working_context(session_id)
    previous_marketplace = context.get("lastMarketplace") or {}
    price_filter = _budget_filter_from_text(message) or previous_marketplace.get("priceFilter")
    query = _marketplace_followup_query(message, session_id) or _marketplace_query_from_message(message)
    search_url = _tokopedia_search_url(query, price_filter)
    candidates = _fetch_tokopedia_candidates(query)
    if len(candidates) == 0:
        update_working_context(session_id, {"lastMarketplace": {"query": query, "priceFilter": price_filter}})
        result_text = (
            f"I could not recommend the top 3 Tokopedia products by rating for \"{query}\" because rating data is not available from the endpoint I can access right now. "
            f"Relevant search page: {search_url}"
        )
        return {
            "capability": "Automation",
            "department": "operations",
            "agent": "Marketplace Agent",
            "objectives": ["Find top-rated Tokopedia product candidates"],
            "tasks": ["Fetch Tokopedia product data", "Avoid fabricating ratings when rating data is unavailable"],
            "actionType": None,
            "resultText": result_text,
            "memoryProposal": None,
            "aiSource": "marketplace-router",
        }

    update_working_context(session_id, {"lastMarketplace": {"query": query, "priceFilter": price_filter, "source": TOKOPEDIA_SEARCH_SOURCE, "candidates": candidates}})
    set_pending_selection(session_id, "marketplace", len(candidates))
    lines = [_format_candidate(candidate, index) for index, candidate in enumerate(candidates, start=1)]
    if len(candidates) < 3:
        result_text = (
            f"I found {len(candidates)} Tokopedia candidates for \"{query}\" right now:\n"
            + "\n".join(lines)
            + "\n\nWhich number should I open? I will only open the browser after you choose a number and approve it."
        )
        return {
            "capability": "Automation",
            "department": "operations",
            "agent": "Marketplace Agent",
            "objectives": ["Recommend available Tokopedia product candidates"],
            "tasks": ["Fetch Tokopedia product data", "Return available candidates when fewer than 3 are found", "Wait for the user's numeric selection"],
            "actionType": None,
            "resultText": result_text,
            "memoryProposal": None,
            "aiSource": "marketplace-router",
        }
    result_text = (
        f"I found 3 top-rated Tokopedia candidates for \"{query}\":\n"
        + "\n".join(lines)
        + "\n\nWhich number should I open? I will only open the browser after you choose a number and approve it."
    )
    return {
        "capability": "Automation",
        "department": "operations",
        "agent": "Marketplace Agent",
        "objectives": ["Recommend 3 top-rated Tokopedia products"],
        "tasks": ["Fetch Tokopedia product data", "Sort by rating", "Wait for the user's numeric selection"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "marketplace-router",
    }
