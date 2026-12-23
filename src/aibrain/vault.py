"""Keys and passwords live here, in the brain's memory. The agent never receives one, not even inside a reply."""
from __future__ import annotations

import base64
import os
import re
import urllib.parse


class Vault:
    def __init__(self, secrets: dict[str, str] | None = None) -> None:
        self._secrets = {k: v for k, v in (secrets or {}).items() if v}
        self._forms = self._all_forms()

    @classmethod
    def from_env(cls, names: list[str]) -> Vault:
        """Takes the values out of the environment, so that nothing the brain starts later can inherit them."""
        return cls({n: v for n in names if (v := os.environ.pop(n, ""))})

    def names(self) -> list[str]:
        return sorted(self._secrets)

    def use(self, name: str) -> str | None:
        return self._secrets.get(name)

    def _all_forms(self) -> list[str]:
        forms: set[str] = set()
        for v in self._secrets.values():
            raw = v.encode()
            forms |= {v, v[::-1], raw.hex(), raw.hex().upper(), urllib.parse.quote(v, safe=""), v.lower(), v.upper()}
            for pad in range(3):                    # base64 looks different at each of three offsets
                b = base64.b64encode(b"\0" * pad + raw).decode().rstrip("=")
                forms.add(b[{0: 0, 1: 2, 2: 3}[pad]:len(b) - (2 if (len(raw) + pad) % 3 else 0)])
                forms.add(forms_url(b)[{0: 0, 1: 2, 2: 3}[pad]:len(b) - (2 if (len(raw) + pad) % 3 else 0)])
        return sorted((f for f in forms if len(f) >= 6), key=len, reverse=True)

    def hide(self, text: str) -> str:
        """Removes every secret, also when it was reversed, or written as hex, base64 or a web address."""
        for f in self._forms:
            if f in text:
                text = text.replace(f, "[hidden by the AI Brain]")
        for v in self._secrets.values():            # the same letters with separators between them: a-b-c, a b c
            if len(v) >= 6:
                text = re.sub(r"[\s\-_.,:|/\\]{0,3}".join(re.escape(c) for c in v), "[hidden by the AI Brain]", text)
        return text


def forms_url(b64: str) -> str:
    return b64.replace("+", "-").replace("/", "_")
