import pandas as pd
import os
import urllib.parse
import json
from curl_cffi import requests

INITIAL_SPLIT = 25.0

def get_market_winner(timestamp, market_title):
    start_ts = int(timestamp // 300) * 300
    slug = f"btc-updown-5m-{start_ts}"
    url = f"https://gamma-api.polymarket.com/events?slug={slug}"
    
    try:
        # 1. Сначала пробуем по слагу
        resp = requests.get(url, impersonate="chrome120", timeout=10)
        data = []
        if resp.status_code == 200:
            data = resp.json()
            
        # 2. Если пусто, пробуем по куску названия (только время)
        if not data:
            time_part = market_title.split(',')[-1].strip() if ',' in market_title else market_title
            encoded_title = urllib.parse.quote(f"Bitcoin Up or Down {time_part}")
            search_url = f"https://gamma-api.polymarket.com/events?query={encoded_title}"
            
            resp_search = requests.get(search_url, impersonate="chrome120", timeout=10)
            if resp_search.status_code == 200:
                data = resp_search.json()

        # 3. Разбираем ответ
        if data and isinstance(data, list) and len(data) > 0:
            pure_time = market_title.split(',')[-1].replace(' ET', '').strip()
            
            for event in data:
                event_title = event.get('title', '')
                markets = event.get('markets', [])
                if not markets: continue
                
                market = markets[0]
                
                # УМНЫЙ ПОИСК: Если наше время есть в их названии
                if pure_time in event_title or market_title in event_title:
                    if market.get('closed'):
                        
                        # --- ФОРМАТ 1: Стандартный (через массив tokens) ---
                        for t in market.get('tokens', []):
                            if t.get('winner'):
                                return t.get('name')
                                
                        # --- ФОРМАТ 2: 5-минутные рынки (через outcomePrices) ---
                        try:
                            # Парсим строки вида '["1", "0"]' в нормальный список
                            prices_str = market.get('outcomePrices', '[]')
                            prices = json.loads(prices_str)
                            
                            if len(prices) >= 2:
                                if str(prices[0]) == "1":
                                    return "Yes"
                                elif str(prices[1]) == "1":
                                    return "No"
                        except Exception as e:
                            pass
                            
                        return "CLOSED_NO_WINNER"
                    else:
                        return "NOT_CLOSED"
            
            seen_titles = [e.get('title') for e in data[:2]]
            print(f"   [DEBUG] Искал '{pure_time}'. Биржа вернула: {seen_titles}")
            return "UNKNOWN"
            
        else:
            return "UNKNOWN"
            
    except Exception as e:
        print(f"   [DEBUG] Ошибка запроса: {e}")
        return "UNKNOWN"

def analyze_real_pnl(filename='my_trades_log.csv'):
    print("⏳ Анализирую логи и сверяюсь с Полимаркетом (Оба формата)...")
    if not os.path.exists(filename):
        print("Файл логов не найден!")
        return

    try:
        df = pd.read_csv(filename, sep=';')
    except Exception as e:
        print(f"Ошибка чтения CSV: {e}")
        return

    total_realized_pnl = 0.0
    
    for market in df['Рынок'].unique():
        market_df = df[df['Рынок'] == market]
        first_trade_ts = market_df['Дата'].iloc[0]
        
        buys = market_df[market_df['Действие'] == 'BUY']
        sells = market_df[market_df['Действие'] == 'SELL']
        
        yes_bought = (buys[buys['Токен'] == 'YES']['Сумма'] / buys[buys['Токен'] == 'YES']['Цена']).sum()
        yes_sold = (sells[sells['Токен'] == 'YES']['Сумма'] / sells[sells['Токен'] == 'YES']['Цена']).sum()
        yes_inv = INITIAL_SPLIT + yes_bought - yes_sold
        
        no_bought = (buys[buys['Токен'] == 'NO']['Сумма'] / buys[buys['Токен'] == 'NO']['Цена']).sum()
        no_sold = (sells[sells['Токен'] == 'NO']['Сумма'] / sells[sells['Токен'] == 'NO']['Цена']).sum()
        no_inv = INITIAL_SPLIT + no_bought - no_sold

        spent = buys['Сумма'].sum() + INITIAL_SPLIT
        earned = sells['Сумма'].sum()
        trading_pnl = earned - spent

        print(f"\n" + "="*55)
        print(f"📈 РЫНОК: {market}")
        print(f"💰 Вложено: ${spent:.2f} | Вернулось: ${earned:.2f}")
        print(f"📦 Остаток до экспирации: {yes_inv:.2f} YES | {no_inv:.2f} NO")
        
        winner = get_market_winner(first_trade_ts, market)
        
        final_payout = 0.0
        if winner == "Yes":
            final_payout = yes_inv * 1.00
            print(f"🏆 РЕЗУЛЬТАТ: Победил YES! Экспирация принесла: +${final_payout:.2f}")
        elif winner == "No":
            final_payout = no_inv * 1.00
            print(f"🏆 РЕЗУЛЬТАТ: Победил NO! Экспирация принесла: +${final_payout:.2f}")
        elif winner == "NOT_CLOSED":
            print("⏳ РЕЗУЛЬТАТ: Рынок еще торгуется или ждет решения оракула UMA.")
        else:
            print("⚠️ РЕЗУЛЬТАТ: Рынок не найден (ошибка парсинга).")
            
        final_market_pnl = trading_pnl + final_payout
        
        if winner in ["Yes", "No"]:
            total_realized_pnl += final_market_pnl
            if final_market_pnl > 0:
                print(f"🟢 ЧИСТАЯ ПРИБЫЛЬ С РЫНКА: +${final_market_pnl:.2f}")
            else:
                print(f"🔴 УБЫТОК С РЫНКА: ${final_market_pnl:.2f}")
                
    print("\n" + "🔥"*18)
    if total_realized_pnl >= 0:
        print(f"ГЛОБАЛЬНЫЙ PnL: +${total_realized_pnl:.2f} 🤑")
    else:
        print(f"ГЛОБАЛЬНЫЙ PnL: ${total_realized_pnl:.2f} 😢")
    print("🔥"*18 + "\n")

if __name__ == "__main__":
    analyze_real_pnl()