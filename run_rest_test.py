import asyncio
import aiohttp
import logging
from clients.polymarket_rest import PolymarketRESTClient

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(message)s')

async def main():
    print("--- ЗАПУСК ТЕСТА REST API ---")
    
    # Открываем единую сессию для всех запросов
    async with aiohttp.ClientSession() as session:
        rest_client = PolymarketRESTClient(session)
        
        # 1. Тест синхронизации времени
        print("\n1. Проверяем время сервера...")
        server_time = await rest_client.get_server_time()
        print(f"Ответ: {server_time} ms")
        
        # 2. Тест Gamma API (Поиск рынка)
        print("\n2. Ищем активный рынок BTC 5m...")
        market_data = await rest_client.find_active_5m_btc_market()
        
        if market_data:
            condition_id, yes_token, no_token = market_data
            print(f"Найдено! YES: {yes_token}, NO: {no_token}")
            
            # 3. Тест получения стакана
            print(f"\n3. Запрашиваем снимок стакана для YES токена ({yes_token})...")
            snapshot = await rest_client.get_orderbook_snapshot(yes_token)
            
            # Выводим только лучшие цены для проверки (Top of book)
            bids = snapshot.get("bids", [])
            asks = snapshot.get("asks", [])
            best_bid = bids[0]['price'] if bids else "Пусто"
            best_ask = asks[0]['price'] if asks else "Пусто"
            print(f"Стакан получен! Best Bid: {best_bid}, Best Ask: {best_ask}")
            
        else:
            print("Рынок не найден (возможно, сейчас перерыв между 5-минутками).")
            
    print("\n--- ТЕСТ ЗАВЕРШЕН ---")

if __name__ == "__main__":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())