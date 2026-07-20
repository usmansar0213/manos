import os
import webbrowser
from pathlib import Path
from typing import Any

from ..base import Skill, SkillExecutionError, SkillMetadata

_ALLOWED_MEDIA_EXTENSIONS = {
    ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg",
    ".mp4", ".mkv", ".webm", ".avi", ".mov", ".wmv",
}
_ALLOWED_URL_HOST_HINTS = (
    "youtube.com",
    "youtu.be",
    "spotify.com",
)


class MediaSkill(Skill):
    metadata = SkillMetadata(
        id="media",
        name="Media Skill",
        capability="Automation",
        department="platform",
        description="Membuka musik/video lokal atau layanan media web setelah approval.",
        actions=("open_media",),
    )

    def status(self) -> dict[str, Any]:
        return {
            **self.metadata.__dict__,
            "configured": True,
            "connected": True,
            "details": {
                "supportsLocalFiles": True,
                "supportsWebMedia": True,
                "allowedExtensions": sorted(_ALLOWED_MEDIA_EXTENSIONS),
                "allowedUrlHosts": list(_ALLOWED_URL_HOST_HINTS),
            },
        }

    def execute_approved(self, action_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        if action_type != "open_media":
            raise SkillExecutionError(f"Media Skill does not support action {action_type}.")

        media_type = str(payload.get("mediaType") or "media").strip() or "media"
        url = str(payload.get("url") or "").strip()
        file_path = str(payload.get("path") or "").strip()

        if url:
            self._open_url(url)
            return {
                "ok": True,
                "skillId": self.metadata.id,
                "actionType": action_type,
                "resultText": f"I opened {media_type} in browser: {url}",
                "url": url,
            }

        if file_path:
            path = self._validate_local_file(file_path)
            os.startfile(str(path))  # noqa: S606 - explicit user-approved local media open on Windows
            return {
                "ok": True,
                "skillId": self.metadata.id,
                "actionType": action_type,
                "resultText": f"I opened {media_type} file: {path}",
                "path": str(path),
            }

        raise SkillExecutionError("Media target is not specified yet.")

    def _open_url(self, url: str) -> None:
        lower_url = url.lower()
        if not lower_url.startswith(("https://", "http://")):
            raise SkillExecutionError("Media URL must use http/https.")
        if not any(host in lower_url for host in _ALLOWED_URL_HOST_HINTS):
            raise SkillExecutionError("For security, Media Skill only opens YouTube or Spotify.")
        if not webbrowser.open(url):
            raise SkillExecutionError("Browser failed to open media URL.")

    def _validate_local_file(self, file_path: str) -> Path:
        path = Path(file_path).expanduser().resolve()
        if not path.exists() or not path.is_file():
            raise SkillExecutionError(f"Media file not found: {path}")
        if path.suffix.lower() not in _ALLOWED_MEDIA_EXTENSIONS:
            raise SkillExecutionError(f"File extension is not supported for media: {path.suffix}")
        return path
