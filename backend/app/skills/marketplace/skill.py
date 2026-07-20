import webbrowser
from typing import Any
from urllib.parse import urlparse

from ..base import Skill, SkillExecutionError, SkillMetadata

_ALLOWED_MARKETPLACE_HOSTS = (
    "tokopedia.com",
    "www.tokopedia.com",
)


class MarketplaceSkill(Skill):
    metadata = SkillMetadata(
        id="marketplace",
        name="Marketplace Skill",
        capability="Automation",
        department="operations",
        description="Membuka halaman marketplace setelah approval, tanpa checkout atau pembayaran otomatis.",
        actions=("open_marketplace",),
    )

    def status(self) -> dict[str, Any]:
        return {
            **self.metadata.__dict__,
            "configured": True,
            "connected": True,
            "details": {
                "supportedMarketplaces": ["tokopedia"],
                "allowedHosts": list(_ALLOWED_MARKETPLACE_HOSTS),
                "canCheckout": False,
                "canPay": False,
            },
        }

    def execute_approved(self, action_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        if action_type != "open_marketplace":
            raise SkillExecutionError(f"Marketplace Skill does not support action {action_type}.")

        marketplace = str(payload.get("marketplace") or "tokopedia").strip().lower()
        url = str(payload.get("url") or "").strip()
        query = str(payload.get("query") or "product").strip() or "product"

        if marketplace != "tokopedia":
            raise SkillExecutionError("Marketplace Skill currently supports Tokopedia only.")
        self._validate_tokopedia_url(url)
        if not webbrowser.open(url):
            raise SkillExecutionError("Browser failed to open Tokopedia.")
        return {
            "ok": True,
            "skillId": self.metadata.id,
            "actionType": action_type,
            "resultText": f"I opened Tokopedia for search: {query}. Checkout and payment still need to be done manually by you.",
            "url": url,
            "query": query,
        }

    def _validate_tokopedia_url(self, url: str) -> None:
        parsed = urlparse(url)
        host = parsed.netloc.lower()
        if parsed.scheme != "https":
            raise SkillExecutionError("Tokopedia URL must use HTTPS.")
        if host not in _ALLOWED_MARKETPLACE_HOSTS:
            raise SkillExecutionError("For security, Marketplace Skill may only open Tokopedia.")
