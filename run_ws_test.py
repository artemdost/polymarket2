import asyncio
import logging
from clients.polymarket_ws import PolymarketWSClient

# Включаем логирование, чтобы видеть процесс подключения
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

async def on_message_mock(message):
    """Эта функция имитирует наше Ядро (Orderbook), которое принимает дельты."""
    # Выводим только первые 200 символов сообщения, чтобы не засорять терминал
    msg_str = str(message)
    print(f"[CORE RECEIVED] -> {msg_str[:200]}...")

async def main():
    # Боевой URL Polymarket CLOB для WebSocket
    WSS_URL = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
    
    # ID токена для теста (это реальный токен одного из рынков Polymarket)
    # Даже если рынок закрыт, биржа должна принять подписку и вернуть пустой стакан или подтверждение
    TEST_TOKEN_ID = "21742633143463906290569050155826241533067272736897614950488156847949938836021"

    print("--- ЗАПУСК ИНТЕГРАЦИОННОГО ТЕСТА WEBSOCKET ---")
    client = PolymarketWSClient(WSS_URL, TEST_TOKEN_ID, on_message_mock)
    
    # Запускаем клиента как асинхронную фоновую задачу
    ws_task = asyncio.create_task(client.start())
    
    # Даем скрипту поработать ровно 10 секунд
    print("Слушаем биржу 10 секунд...\n")
    await asyncio.sleep(10)
    
    # Мягко останавливаем
    print("\n--- ОСТАНОВКА КЛИЕНТА ---")
    client.stop()
    ws_task.cancel()
    print("Тест успешно завершен.")

if __name__ == "__main__":
    # Для Windows иногда нужна эта строчка во избежание ошибки EventLoopClosed
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())