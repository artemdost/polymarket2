import aiohttp
import logging
import time
import json
import asyncio
from typing import Optional, Tuple, Dict, Any

logger = logging.getLogger(__name__)

class PolymarketRESTClient:
    def __init__(self, session: aiohttp.ClientSession):
        self.session = session
        self.clob_url = "https://clob.polymarket.com"
        self.gamma_url = "https://gamma-api.polymarket.com"
        self.timeout = aiohttp.ClientTimeout(total=5.0)

    async def _request_with_retry(self, url: str, max_retries: int = 3) -> Optional[Any]:
        for attempt in range(max_retries):
            try:
                async with self.session.get(url, timeout=self.timeout) as resp:
                    if resp.status == 429:
                        await asyncio.sleep(0.5 * (attempt + 1))
                        continue
                    if resp.status == 200:
                        return await resp.json()
            except Exception:
                if attempt == max_retries - 1:
                    return None
                await asyncio.sleep(0.5)
        return None

    async def get_orderbook_snapshot(self, token_id: str) -> Optional[Dict[str, Any]]:
        url = f"{self.clob_url}/book?token_id={token_id}"
        return await self._request_with_retry(url)

    async def find_active_market(self, prefix: str, interval_sec: int) -> Optional[Tuple[str, str, str, str, int]]:
        """Универсальный поиск рынков для любых таймфреймов и монет"""
        current_time = time.time()
        
        # МАГИЯ ВРЕМЕНИ: Если до конца интервала < 15 секунд, целимся в СЛЕДУЮЩИЙ рынок
        if (current_time % interval_sec) > (interval_sec - 15):
            start_ts = int(current_time // interval_sec) * interval_sec + interval_sec
        else:
            start_ts = int(current_time // interval_sec) * interval_sec
            
        target_slug = f"{prefix}-{start_ts}"
        
        url = f"{self.gamma_url}/events?slug={target_slug}"
        events = await self._request_with_retry(url)
        
        if not events: 
            return None
            
        try:
            event = events[0]
            
            if event.get("slug") != target_slug:
                return None 
                
            if event.get("closed", False) is True:
                return None

            market = event.get("markets", [])[0]
            
            if market.get("closed", False) is True or market.get("active", True) is False:
                return None
                
            title = market.get("question") or event.get("title") or target_slug
            
            raw_tokens = market.get("clobTokenIds", [])
            clob_ids = json.loads(raw_tokens) if isinstance(raw_tokens, str) else raw_tokens
            if len(clob_ids) >= 2:
                # Возвращаем 5 элементов, включая target_start_ts для точного таймера
                return market.get("conditionId"), clob_ids[0], clob_ids[1], title, start_ts
        except (IndexError, KeyError, json.JSONDecodeError):
            return None
        return None