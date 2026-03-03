import pytest
from decimal import Decimal
from core.orderbook import TokenOrderbook
from core.analyzer import SpreadAnalyzer

def test_orderbook_delta_removes_zero_size():
    ob = TokenOrderbook()
    # Добавляем уровень
    ob.apply_delta('ask', '0.50', '100')
    assert ob.best_ask == Decimal('0.50')
    
    # Обнуляем уровень (имитация отмены ордера)
    changed = ob.apply_delta('ask', '0.50', '0')
    
    assert Decimal('0.50') not in ob.asks
    assert ob.best_ask is None
    assert changed is True # Вершина стакана изменилась

def test_orderbook_top_of_book_detection():
    ob = TokenOrderbook()
    ob.apply_delta('ask', '0.60', '50')
    
    # Добавляем цену хуже (глубже в стакан)
    changed = ob.apply_delta('ask', '0.70', '100')
    assert changed is False # Вершина не изменилась, пересчет спреда не нужен!
    
    # Добавляем цену лучше
    changed = ob.apply_delta('ask', '0.55', '10')
    assert changed is True # Вершина изменилась (0.55 < 0.60)
    assert ob.best_ask == Decimal('0.55')

def test_spread_analyzer_profitable():
    # Комиссия 2%
    analyzer = SpreadAnalyzer(fee_rate='0.02')
    
    # Покупаем YES за 0.40, NO за 0.50. Сумма = 0.90
    # Профит = 1.0 - 0.90 - 0.02 = 0.08
    profit = analyzer.calculate_spread(Decimal('0.40'), Decimal('0.50'))
    
    assert profit == Decimal('0.08')
    assert profit > 0 # Это сигнал для Telegram!import pytest
from decimal import Decimal
from core.orderbook import TokenOrderbook
from core.analyzer import SpreadAnalyzer

def test_orderbook_delta_removes_zero_size():
    ob = TokenOrderbook()
    ob.apply_delta('ask', '0.50', '100')
    assert ob.best_ask == Decimal('0.50')
    changed = ob.apply_delta('ask', '0.50', '0')
    assert Decimal('0.50') not in ob.asks
    assert ob.best_ask is None
    assert changed is True

def test_orderbook_top_of_book_detection():
    ob = TokenOrderbook()
    ob.apply_delta('ask', '0.60', '50')
    changed = ob.apply_delta('ask', '0.70', '100')
    assert changed is False
    changed = ob.apply_delta('ask', '0.55', '10')
    assert changed is True
    assert ob.best_ask == Decimal('0.55')

def test_spread_analyzer_profitable():
    analyzer = SpreadAnalyzer(fee_rate='0.02')
    profit = analyzer.calculate_spread(Decimal('0.40'), Decimal('0.50'))
    assert profit == Decimal('0.08')
    assert profit > 0