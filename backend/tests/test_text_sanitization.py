"""Test suite untuk text sanitization across input/output layers."""

import json
import pytest

from app.models.chat import ChatRequest
from app.core.text_utils import _strip_manos_command_frame
from app.openai_client import _clean_response_text as openai_clean_response_text
from app.gemini_client import _clean_response_text as gemini_clean_response_text


class TestChatRequestInputSanitization:
    """Test input sanitization via ChatRequest validators."""

    def test_sanitize_message_removes_control_chars(self):
        """Control chars (0x00-0x1F, 0x7F) should be removed."""
        # Message dengan null bytes dan control chars
        dirty_message = "Hello\x00World\x01Test\x1F\x7Fend"
        req = ChatRequest(message=dirty_message)
        # Seharusnya jadi "Hello World Test end"
        assert "\x00" not in req.message
        assert "\x01" not in req.message
        assert "\x1F" not in req.message
        assert "\x7F" not in req.message
        assert "Hello" in req.message and "World" in req.message

    def test_sanitize_message_normalizes_whitespace(self):
        """Multiple spaces should normalize to single space."""
        dirty_message = "Hello    \t\t  World"
        req = ChatRequest(message=dirty_message)
        assert "    " not in req.message
        assert "\t" not in req.message
        assert req.message == "Hello World"

    def test_sanitize_message_limits_length(self):
        """Message should be truncated at 10K chars."""
        long_message = "a" * 20000
        req = ChatRequest(message=long_message)
        assert len(req.message) <= 10000

    def test_validate_tone_enforces_valid_values(self):
        """Tone should default to 'formal' if invalid."""
        req_formal = ChatRequest(message="test", tone="formal")
        assert req_formal.tone == "formal"

        req_santai = ChatRequest(message="test", tone="santai")
        assert req_santai.tone == "santai"

        req_invalid = ChatRequest(message="test", tone="invalid")
        assert req_invalid.tone == "formal"  # Should default to formal

    def test_sanitize_session_id_removes_special_chars(self):
        """Session ID should only allow alphanumeric, hyphen, underscore."""
        dirty_id = "session-123_@#$%^&*()"
        req = ChatRequest(message="test", sessionId=dirty_id)
        # Should only have session-123_
        assert "@" not in req.sessionId
        assert "#" not in req.sessionId
        assert req.sessionId == "session-123_"

    def test_strip_manos_command_frame(self):
        assert _strip_manos_command_frame("Manos, buatkan saya form PPDB SD ya.") == "buatkan saya form PPDB SD"
        assert _strip_manos_command_frame("manus What is your name ya") == "What is your name"
        assert _strip_manos_command_frame("Manos open my schedule ok") == "open my schedule"
        assert _strip_manos_command_frame("Manos check Gmail go") == "check Gmail"
        assert _strip_manos_command_frame("Manos buat dashboard penjualan gass") == "buat dashboard penjualan"
        assert _strip_manos_command_frame("Manos what is your name yo") == "what is your name"
        assert _strip_manos_command_frame("buatkan saya form PPDB SD") == "buatkan saya form PPDB SD"


class TestOpenAIResponseCleaning:
    """Test response text cleaning for OpenAI."""

    def test_clean_response_text_removes_control_chars(self):
        """Ensure control chars are removed from response."""
        dirty_response = "Hello\x00World\x1F\x7FTest"
        cleaned = openai_clean_response_text(dirty_response)
        assert "\x00" not in cleaned
        assert "\x1F" not in cleaned
        assert "\x7F" not in cleaned
        assert "Hello" in cleaned and "World" in cleaned

    def test_clean_response_text_normalizes_whitespace(self):
        """Multiple spaces/newlines should normalize."""
        dirty_response = "Line1\n\n\n  Line2\n   Line3"
        cleaned = openai_clean_response_text(dirty_response)
        # Should have normalized newlines
        assert "\n\n" not in cleaned
        assert "Line1" in cleaned and "Line2" in cleaned and "Line3" in cleaned

    def test_clean_response_text_handles_empty_input(self):
        """Empty string should return empty."""
        assert openai_clean_response_text("") == ""
        assert openai_clean_response_text(None) == ""


class TestGeminiResponseCleaning:
    """Test response text cleaning for Gemini."""

    def test_clean_response_text_removes_control_chars(self):
        """Ensure control chars are removed from response."""
        dirty_response = "Hello\x00World\x1F\x7FTest"
        cleaned = gemini_clean_response_text(dirty_response)
        assert "\x00" not in cleaned
        assert "\x1F" not in cleaned
        assert "\x7F" not in cleaned
        assert "Hello" in cleaned and "World" in cleaned

    def test_clean_response_text_normalizes_whitespace(self):
        """Multiple spaces/newlines should normalize."""
        dirty_response = "Line1\n\n\n  Line2\n   Line3"
        cleaned = gemini_clean_response_text(dirty_response)
        # Should have normalized newlines
        assert "\n\n" not in cleaned
        assert "Line1" in cleaned and "Line2" in cleaned and "Line3" in cleaned

    def test_clean_response_text_handles_empty_input(self):
        """Empty string should return empty."""
        assert gemini_clean_response_text("") == ""
        assert gemini_clean_response_text(None) == ""


class TestMixedCharsetHandling:
    """Test handling of mixed charset (mojibake, multi-language)."""

    def test_input_with_mixed_languages(self):
        """Mixed language input should be accepted but control chars removed."""
        # Input dengan mixed languages (ID, EN, TR, RU, KR, Arab/Jawi)
        mixed_input = "Halo مرحبا привет こんにちは"
        req = ChatRequest(message=mixed_input)
        # Should accept mixed languages
        assert len(req.message) > 0
        # Should not have control chars
        for i in range(0, 9):
            assert chr(i) not in req.message

    def test_response_with_corrupted_encoding(self):
        """Corrupted response should be cleaned safely."""
        # Simulate garbled response with control chars mixed in
        corrupted = "IDปŞ\x00EN\x1FTUR\x7FRU한국Jawi"
        cleaned_openai = openai_clean_response_text(corrupted)
        cleaned_gemini = gemini_clean_response_text(corrupted)
        # Both should remove control chars
        assert "\x00" not in cleaned_openai
        assert "\x1F" not in cleaned_openai
        assert "\x7F" not in cleaned_openai
        assert "\x00" not in cleaned_gemini
        assert "\x1F" not in cleaned_gemini
        assert "\x7F" not in cleaned_gemini


class TestEdgeCases:
    """Test edge cases and boundary conditions."""

    def test_null_bytes_in_message(self):
        """Null bytes should be removed safely."""
        req = ChatRequest(message="Hello\x00\x00World")
        assert "\x00" not in req.message

    def test_only_control_chars(self):
        """Message with only control chars should become empty."""
        req = ChatRequest(message="\x00\x01\x02\x03\x04")
        # After sanitization, should be empty or whitespace only
        assert req.message.strip() == ""

    def test_unicode_normalization(self):
        """Unicode text should be preserved after sanitization."""
        unicode_text = "Привет мир 你好世界 مرحبا بالعالم"
        req = ChatRequest(message=unicode_text)
        # Should preserve non-control characters
        assert "Привет" in req.message or "мир" in req.message or len(req.message) > 0

    def test_very_long_input_truncated(self):
        """Very long input should be truncated at 10K."""
        long_text = "a" * 50000
        req = ChatRequest(message=long_text)
        assert len(req.message) == 10000


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
