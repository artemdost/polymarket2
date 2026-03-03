from decimal import Decimal
from typing import Dict, Optional, List, Any

class TokenOrderbook:
    def __init__(self, min_size: str = '2.0'):
        self.bids: Dict[Decimal, Decimal] = {}
        self.asks: Dict[Decimal, Decimal] = {}
        self.best_bid: Optional[Decimal] = None
        self.best_ask: Optional[Decimal] = None
        self.min_size = Decimal(min_size)

    def apply_snapshot(self, bids: List[Dict[str, Any]], asks: List[Dict[str, Any]]):
        self.bids.clear()
        self.asks.clear()
        for b in bids: self._set_price('bid', b['price'], b['size'])
        for a in asks: self._set_price('ask', a['price'], a['size'])
        self._update_best_prices()

    def apply_delta(self, side: str, price_str: str, size_str: str) -> bool:
        return self._set_price(side, price_str, size_str)

    def _set_price(self, side: str, price_str: str, size_str: str) -> bool:
        price = Decimal(str(price_str))
        size = Decimal(str(size_str))
        book = self.bids if side == 'bid' else self.asks

        if size < self.min_size:
            if price in book:
                del book[price]
        else:
            book[price] = size

        return self._update_best_prices()

    def remove_price(self, side: str, price: Decimal):
        """Принудительное удаление цены после выстрела (защита от призраков)"""
        book = self.bids if side == 'bid' else self.asks
        if price in book:
            del book[price]
        self._update_best_prices()

    def _update_best_prices(self) -> bool:
        old_best_bid = self.best_bid
        old_best_ask = self.best_ask
        self.best_bid = max(self.bids.keys()) if self.bids else None
        self.best_ask = min(self.asks.keys()) if self.asks else None
        return old_best_bid != self.best_bid or old_best_ask != self.best_ask