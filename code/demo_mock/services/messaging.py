from __future__ import annotations


class MessagingService:
    def send_message(self, target: str | None = None, content: str = "", user_id: str | None = None) -> dict:
        recipient = target or user_id or "u_001"
        return {
            "success": True,
            "message_id": f"MSG_{recipient}",
            "target": recipient,
            "preview": content[:80],
        }
