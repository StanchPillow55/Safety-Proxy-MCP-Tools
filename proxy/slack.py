import os

import httpx


class SlackNotifier:
    def __init__(self, webhook: str | None = None):
        self.webhook = webhook or os.getenv("SLACK_WEBHOOK_URL")

    def notify(self, text: str) -> bool:
        if not self.webhook:
            return False
        try:
            with httpx.Client(timeout=3) as c:
                r = c.post(self.webhook, json={"text": text})
                r.raise_for_status()
            return True
        except Exception:
            return False
