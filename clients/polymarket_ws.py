import asyncio
import json
import logging
import websockets

logger = logging.getLogger(__name__)

class PolymarketWSClient:
    def __init__(self, wss_url: str, token_ids: list, on_message_callback):
        self.wss_url = wss_url
        self.token_ids = token_ids
        self.on_message = on_message_callback
        self.ws = None

    async def _ping_loop(self):
        """Отправка текстового PING каждые 10 секунд (требование Polymarket)"""
        while True:
            await asyncio.sleep(10)
            if self.ws and not self.ws.closed:
                try:
                    await self.ws.send("PING")
                except Exception:
                    break

    async def start(self):
        try:
            async with websockets.connect(self.wss_url, ping_interval=None) as ws:
                self.ws = ws
                
                # Подписываемся с флагом custom_feature_enabled для получения best_bid_ask
                sub_msg = {
                    "assets_ids": self.token_ids,
                    "type": "market",
                    "custom_feature_enabled": True
                }
                await ws.send(json.dumps(sub_msg))
                
                ping_task = asyncio.create_task(self._ping_loop())
                
                try:
                    async for message in ws:
                        if message == "PONG": 
                            continue
                        await self.on_message(json.loads(message))
                finally:
                    ping_task.cancel()
                    
        except Exception as e:
            logger.error(f"⚠️ WS Disconnected: {e}")