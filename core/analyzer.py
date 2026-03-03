from decimal import Decimal

class SpreadAnalyzer:
    def __init__(self, fee_rate: str = '0.02'):
        self.fee_rate = Decimal(fee_rate)
        self.payout = Decimal('1.0')

    def calculate_spread(self, ask_yes: Decimal, ask_no: Decimal) -> Decimal:
        cost = ask_yes + ask_no
        profit = self.payout - cost - self.fee_rate
        return profit