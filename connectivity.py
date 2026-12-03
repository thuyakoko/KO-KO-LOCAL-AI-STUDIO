"""Bounded, content-free internet checks, independent of Ollama availability."""
import asyncio
import time

class Connectivity:
    def __init__(self):
        self.checked = 0
        self.online = False
        self.lock = asyncio.Lock()

    async def check(self, client, fresh=False):
        async with self.lock:
            if not fresh and self.checked and time.monotonic() - self.checked < 15:
                return self.online
            async def probe(url, expected):
                try:
                    response = await client.get(url, timeout=3, follow_redirects=False)
                    return (response.status_code == 204 if expected is None else
                            response.status_code == 200 and response.text.strip() == expected)
                except Exception:
                    return False
            checks = await asyncio.gather(
                probe('https://www.gstatic.com/generate_204', None),
                probe('https://www.msftconnecttest.com/connecttest.txt', 'Microsoft Connect Test'))
            self.online = any(checks)
            self.checked = time.monotonic()
            return self.online
