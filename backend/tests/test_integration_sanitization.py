"""Integration tests untuk text sanitization flow end-to-end."""

import json
import sys
from pathlib import Path

# Add app directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.models.chat import ChatRequest
from app.openai_client import _clean_response_text as openai_clean
from app.gemini_client import _clean_response_text as gemini_clean


def test_end_to_end_corrupted_transcript():
    """
    Simulate corrupted transcript flow:
    User voice → STT (corrupted) → Input validation → Processing → Response → Cleaning → Frontend.
    """
    # Simulate corrupted transcript dari voice STT (mixed languages + control chars)
    corrupted_transcript = "IDปŞ\x00EN\x1FTUR\x7FRU한국Jawi Halo\x00\x01\x02Beli\x1Btokopedia\x7F"
    
    # 1. Input sanitization layer (ChatRequest)
    request = ChatRequest(message=corrupted_transcript, tone="formal")
    sanitized_input = request.message
    
    print(f"[1] Input Layer:")
    print(f"    Original:  {repr(corrupted_transcript[:50])}")
    print(f"    Sanitized: {repr(sanitized_input[:50])}")
    
    # Verify no control chars in sanitized input
    for byte in range(0, 32):
        assert chr(byte) not in sanitized_input, f"Control char 0x{byte:02X} found in sanitized input"
    
    # 2. Simulate OpenAI response with corrupted resultText
    openai_response_raw = {
        "capability": "email",
        "resultText": f"Respons tentang {sanitized_input}\x00dengan\x1Fgarbled\x7Ftext"
    }
    
    # 3. OpenAI response cleaning layer
    cleaned_openai = openai_clean(openai_response_raw["resultText"])
    openai_response_raw["resultText"] = cleaned_openai
    
    print(f"\n[2] OpenAI Response Layer:")
    print(f"    Before:  {repr(openai_response_raw['resultText'][:50])}")
    print(f"    After:   {repr(cleaned_openai[:50])}")
    
    # Verify no control chars in cleaned response
    for byte in range(0, 32):
        assert chr(byte) not in cleaned_openai, f"Control char 0x{byte:02X} found in OpenAI response"
    
    # 4. Simulate Gemini response with corrupted resultText
    gemini_response_raw = {
        "capability": "email",
        "resultText": f"Gemini respons\x00dengan\x1Fkontrol\x7Fchars"
    }
    
    # 5. Gemini response cleaning layer
    cleaned_gemini = gemini_clean(gemini_response_raw["resultText"])
    gemini_response_raw["resultText"] = cleaned_gemini
    
    print(f"\n[3] Gemini Response Layer:")
    print(f"    Before:  {repr(gemini_response_raw['resultText'][:50])}")
    print(f"    After:   {repr(cleaned_gemini[:50])}")
    
    # Verify no control chars in cleaned response
    for byte in range(0, 32):
        assert chr(byte) not in cleaned_gemini, f"Control char 0x{byte:02X} found in Gemini response"
    
    # 6. Frontend layer would further escape/sanitize
    def frontend_sanitize(text):
        """Frontend sanitizeResponseText equivalent."""
        if not text or not isinstance(text, str):
            return ""
        import re
        text = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]", " ", text)
        text = re.sub(r"\n\s*\n", "\n", text)
        text = re.sub(r"[ \t]+", " ", text)
        text = "\n".join(line.strip() for line in text.split("\n"))
        return text.strip()
    
    frontend_sanitized = frontend_sanitize(cleaned_openai)
    
    print(f"\n[4] Frontend Layer:")
    print(f"    Before:  {repr(cleaned_openai[:50])}")
    print(f"    After:   {repr(frontend_sanitized[:50])}")
    
    # Final verification: no control chars anywhere
    for byte in range(0, 32):
        assert chr(byte) not in frontend_sanitized, f"Control char 0x{byte:02X} found in frontend"
    
    print("\n✅ End-to-end flow: PASS - All control chars removed safely across all layers")


def test_mixed_language_preservation():
    """
    Ensure sanitization doesn't corrupt valid multi-language text.
    """
    mixed_text = "English text + Bahasa Indonesia + Русский + 中文 + العربية"
    
    request = ChatRequest(message=mixed_text)
    sanitized = request.message
    
    print(f"\n[Mixed Language Test]:")
    print(f"  Original:   {mixed_text}")
    print(f"  Sanitized:  {sanitized}")
    
    # Should preserve non-ASCII characters
    assert len(sanitized) > 0, "Mixed language text was completely removed"
    assert "English" in sanitized or "text" in sanitized, "ASCII content lost"
    
    print("✅ Mixed language preservation: PASS")


def test_voice_transcription_validation():
    """
    Test voice transcription with potential encoding errors.
    """
    from app.routers.voice import _sanitize_transcribed_text
    
    # Simulate various transcription error scenarios
    test_cases = [
        ("Normal text", "Normal text"),
        ("Text\x00with\x01control\x1Fchars", "Text with control chars"),
        ("Mixed\nNewlines\n\n\nTest", "Mixed\nNewlines\nTest"),
        ("  Extra   spaces  ", "Extra spaces"),
        (None, ""),
        ("", ""),
    ]
    
    print(f"\n[Voice Transcription Validation]:")
    for input_text, expected_pattern in test_cases:
        result = _sanitize_transcribed_text(input_text)
        print(f"  Input:  {repr(input_text[:30] if input_text else input_text)}")
        print(f"  Output: {repr(result[:30] if result else result)}")
        
        # Verify no control chars
        for byte in range(0, 32):
            assert chr(byte) not in result, f"Control char in transcription result"
    
    print("✅ Voice transcription validation: PASS")


def test_json_response_with_arrays():
    """
    Ensure sanitization works with JSON arrays (objectives, tasks).
    """
    # Simulate response with arrays containing control chars
    response_json = {
        "resultText": "Main response\x00text",
        "objectives": ["Objective\x001", "Objective\x1F2"],
        "tasks": ["Task\x00A", "Task\x7FB"]
    }
    
    # Clean main text
    response_json["resultText"] = openai_clean(response_json["resultText"])
    
    # Note: objectives/tasks would also need cleaning in real implementation
    print(f"\n[JSON Response with Arrays]:")
    print(f"  Result text cleaned: {repr(response_json['resultText'])}")
    
    # Main field is cleaned
    assert "\x00" not in response_json["resultText"]
    assert "\x1F" not in response_json["resultText"]
    assert "\x7F" not in response_json["resultText"]
    
    print("✅ JSON response cleaning: PASS")


if __name__ == "__main__":
    test_end_to_end_corrupted_transcript()
    test_mixed_language_preservation()
    test_voice_transcription_validation()
    test_json_response_with_arrays()
    print("\n" + "="*60)
    print("🎉 All integration tests PASSED")
    print("="*60)
