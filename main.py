import asyncio
import aiohttp
import logging
import time
import os
import json
import csv
from web3 import Web3
from dotenv import load_dotenv

from py_clob_client.client import ClobClient
from py_clob_client.clob_types import OrderArgs, OrderType

load_dotenv()
logging.basicConfig(level=logging.INFO, format='%(asctime)s | %(message)s', datefmt='%H:%M:%S')
logger = logging.getLogger("BTC-HFT")

# ================= КОНФИГУРАЦИЯ MAKER-СТРАТЕГИИ =================
TRADE_ENABLED = False          # True = реальная торговля
INITIAL_SPLIT_USDC = 25.0      # Наш сплит
MAX_SPEND_PER_MARKET = 50.0    # Резервный бюджет
BASE_RISK_USDC = 2.0           # Базовый размер лимитки
TREND_WINDOW = 100             # Память (базовая цена)
SPREAD = 0.02                  # Чувствительность к пробитию
COOLDOWN_SEC = 0.5             # ЗАДЕРЖКА СНИЖЕНА ДО 0.5 СЕКУНД!
INTERVAL_SEC = 300
TARGET_PREFIX = "btc-updown-5m"

MIN_TRADE_PRICE = 0.03
MAX_TRADE_PRICE = 0.97

POLYGON_RPC_URL = os.getenv("POLYGON_RPC_URL")
TG_BOT_TOKEN = os.getenv("TG_BOT_TOKEN")
TG_CHAT_ID = os.getenv("TG_CHAT_ID")
# ================================================================

USDC_ADDRESS = "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174"
CTF_EXCHANGE_ADDRESS = "0x4D97DCd97eC945f40CF65F87097ACe5EA0476045"
CTF_ABI = json.loads('[{"inputs":[{"internalType":"contract IERC20","name":"collateralToken","type":"address"},{"internalType":"bytes32","name":"parentCollectionId","type":"bytes32"},{"internalType":"bytes32","name":"conditionId","type":"bytes32"},{"internalType":"uint256[]","name":"partition","type":"uint256[]"},{"internalType":"uint256","name":"amount","type":"uint256"}],"name":"splitPosition","outputs":[],"stateMutability":"nonpayable","type":"function"}]')

MINTED_MARKETS_CACHE = set()

# === СИСТЕМА ОТЧЕТНОСТИ ===
async def send_tg_message(text: str):
    if not TG_BOT_TOKEN or not TG_CHAT_ID: return
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    try:
        async with aiohttp.ClientSession() as session:
            await session.post(url, json={"chat_id": TG_CHAT_ID, "text": text})
    except Exception: pass

def log_trade_to_csv(market: str, action: str, token: str, price: float, size: float, amount_usdc: float):
    filename = 'my_trades_log.csv'
    file_exists = os.path.isfile(filename)
    try:
        with open(filename, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f, delimiter=';')
            if not file_exists:
                writer.writerow(['Дата', 'Рынок', 'Действие', 'Токен', 'Цена', 'Сумма'])
            writer.writerow([int(time.time()), market, action, token, price, round(amount_usdc, 4)])
    except Exception: pass

# === КЛИЕНТЫ API ===
class PolymarketRESTClient:
    def __init__(self, session: aiohttp.ClientSession):
        self.session = session
        self.gamma_url = "https://gamma-api.polymarket.com"

    async def get_market_by_start_time(self, start_ts: int):
        target_slug = f"{TARGET_PREFIX}-{start_ts}"
        url = f"{self.gamma_url}/events?slug={target_slug}"
        try:
            async with self.session.get(url, timeout=5) as resp:
                if resp.status == 200:
                    events = await resp.json()
                    if events and events[0].get("slug") == target_slug:
                        market = events[0].get("markets", [])[0]
                        clob_ids = json.loads(market.get("clobTokenIds", "[]"))
                        return market.get("conditionId"), clob_ids[0], clob_ids[1], market.get("question"), start_ts
        except Exception: pass
        return None

# === ЛОГИКА БОТА ===
class InventoryMarketMaker:
    def __init__(self, condition_id: str, token_yes: str, token_no: str, title: str, clob_client: ClobClient):
        self.condition_id = condition_id
        self.token_yes = token_yes
        self.token_no = token_no
        self.title = title
        self.clob = clob_client
        
        self.inventory_yes = 0.0
        self.inventory_no = 0.0
        self.usdc_spent_extra = 0.0
        
        self.price_history_yes = []
        self.ema_yes = 0.5
        
        self.pk = os.getenv("POLY_PRIVATE_KEY")
        if POLYGON_RPC_URL:
            self.w3 = Web3(Web3.HTTPProvider(POLYGON_RPC_URL))
        else:
            self.w3 = None
            
        self.lock = asyncio.Lock()
        self.last_trade_time = 0.0
        self.last_state_hash = None # Защита от спама на одной цене

    async def execute_onchain_split(self, amount_usdc: float):
        if not TRADE_ENABLED:
            logger.info(f"🛡️ [СИМУЛЯЦИЯ] SPLIT на {amount_usdc} USDC. Инвентарь готов.")
            self.inventory_yes += amount_usdc
            self.inventory_no += amount_usdc
            return True

        if not self.pk or not self.w3: return False
        try:
            account = self.w3.eth.account.from_key(self.pk)
            wallet_addr = account.address
            ctf_contract = self.w3.eth.contract(address=CTF_EXCHANGE_ADDRESS, abi=CTF_ABI)
            
            amount_wei = int(amount_usdc * 10**6) 
            tx = ctf_contract.functions.splitPosition(
                USDC_ADDRESS, b'\x00' * 32, Web3.toBytes(hexstr=self.condition_id), [1, 2], amount_wei
            ).build_transaction({
                'from': wallet_addr, 'nonce': self.w3.eth.get_transaction_count(wallet_addr),
                'gas': 300000, 'gasPrice': self.w3.eth.gas_price
            })
            
            signed_tx = self.w3.eth.account.sign_transaction(tx, private_key=self.pk)
            tx_hash = self.w3.eth.send_raw_transaction(signed_tx.rawTransaction)
            receipt = await asyncio.to_thread(self.w3.eth.wait_for_transaction_receipt, tx_hash)
            if receipt.status == 1:
                self.inventory_yes += amount_usdc
                self.inventory_no += amount_usdc
                return True
            return False
        except Exception as e:
            logger.error(f"❌ Ошибка Web3: {e}")
            return False

    def update_ema(self, yes_bid: float, yes_ask: float):
        if None in (yes_bid, yes_ask): return
        mid_yes = (yes_bid + yes_ask) / 2.0
        self.price_history_yes.append(mid_yes)
        if len(self.price_history_yes) > TREND_WINDOW:
            self.price_history_yes.pop(0)
        self.ema_yes = sum(self.price_history_yes) / len(self.price_history_yes)

    async def execute_virtual_limit(self, side: str, token_name: str, exec_price: float, diff_from_ema: float):
        async with self.lock:
            aggressiveness = 1.0 + (diff_from_ema * 10) 
            target_usdc = BASE_RISK_USDC * aggressiveness
            
            actual_usdc = round(target_usdc * (0.9 + (time.time() % 0.2)), 2)
            size_tokens = actual_usdc / exec_price

            if side == "BUY":
                if self.usdc_spent_extra + actual_usdc > MAX_SPEND_PER_MARKET:
                    return # Лимит бюджета
                self.usdc_spent_extra += actual_usdc
                if token_name == "YES": self.inventory_yes += size_tokens
                else: self.inventory_no += size_tokens
            
            elif side == "SELL":
                avail = self.inventory_yes if token_name == "YES" else self.inventory_no
                if avail < size_tokens: 
                    size_tokens = avail
                    actual_usdc = size_tokens * exec_price
                if size_tokens < 0.5: return 
                
                # РЕЦИРКУЛЯЦИЯ КАПИТАЛА
                self.usdc_spent_extra -= actual_usdc
                if token_name == "YES": self.inventory_yes -= size_tokens
                else: self.inventory_no -= size_tokens
                
            action_icon = "🟢" if side == "BUY" else "🔴"
            logger.warning(f"{action_icon} [DUAL-LEG] {side} {token_name} | Цена: {exec_price:.3f} | На сумму: ${actual_usdc:.2f}")
            logger.info(f"📦 Инвентарь: YES={self.inventory_yes:.2f} | NO={self.inventory_no:.2f} | Кэш: ${self.usdc_spent_extra:.2f}")
            log_trade_to_csv(self.title, side, token_name, exec_price, size_tokens, actual_usdc)

    async def process_market_tick(self, yes_bid, yes_ask, yes_b_size, yes_a_size, no_bid, no_ask, no_b_size, no_a_size):
        current_time = time.time()
        self.update_ema(yes_bid, yes_ask)
        if len(self.price_history_yes) < 10: return

        # Жесткий контроль скорости и защита от холостого спама
        current_state = (yes_bid, yes_ask, no_bid, no_ask)
        if current_time - self.last_trade_time < COOLDOWN_SEC or self.last_state_hash == current_state: 
            return

        # === РАСЧЕТ OBI (Order Book Imbalance) ===
        # Если OBI > 0.75 - в стакане гигантская плита покупателей, цена сейчас взлетит!
        obi_yes = yes_b_size / (yes_b_size + yes_a_size) if (yes_b_size + yes_a_size) > 0 else 0.5
        obi_no = no_b_size / (no_b_size + no_a_size) if (no_b_size + no_a_size) > 0 else 0.5

        trades = []

        # === ИСТИННЫЙ АРБИТРАЖ (MOMENTUM + DUAL-LEG) ===
        
        # 1. ТРЕНД ВВЕРХ (Биткоин растет, YES должен выиграть)
        # Признак: Цена YES пробила EMA вверх ИЛИ OBI кричит, что покупателей 75%+
        if (yes_ask >= self.ema_yes + SPREAD) or (obi_yes >= 0.75):
            diff = abs(yes_ask - self.ema_yes) + (obi_yes - 0.5)
            # Бьем с двух рук: Скупаем YES, сбрасываем NO
            if MIN_TRADE_PRICE <= yes_ask <= MAX_TRADE_PRICE:
                trades.append(("BUY", "YES", yes_ask, diff))
            if MIN_TRADE_PRICE <= no_bid <= MAX_TRADE_PRICE:
                trades.append(("SELL", "NO", no_bid, diff))
                
        # 2. ТРЕНД ВНИЗ (Биткоин падает, NO должен выиграть)
        # Признак: Цена YES провалилась вниз ИЛИ OBI NO кричит о пампе
        elif (yes_bid <= self.ema_yes - SPREAD) or (obi_no >= 0.75):
            diff = abs(self.ema_yes - yes_bid) + (obi_no - 0.5)
            # Бьем с двух рук: Сбрасываем YES, скупаем NO
            if MIN_TRADE_PRICE <= yes_bid <= MAX_TRADE_PRICE:
                trades.append(("SELL", "YES", yes_bid, diff))
            if MIN_TRADE_PRICE <= no_ask <= MAX_TRADE_PRICE:
                trades.append(("BUY", "NO", no_ask, diff))

        # === ИСПОЛНЕНИЕ В ОДИН ТАЙМСТЕП ===
        if trades:
            executed = False
            for side, token, price, diff in trades:
                # Маленький фильтр: не продаем воздух
                if side == "SELL":
                    inv = self.inventory_yes if token == "YES" else self.inventory_no
                    if inv < 0.5: continue 
                
                await self.execute_virtual_limit(side, token, price, diff)
                executed = True
            
            # Ставим кулдаун только если выстрелили
            if executed:
                self.last_trade_time = current_time
                self.last_state_hash = current_state

# === ФОНОВЫЙ ПОТОК: АВАНСОВЫЙ СПЛИТ ===
async def pre_mint_worker(rest_client: PolymarketRESTClient, global_clob: ClobClient):
    while True:
        try:
            current_time = time.time()
            next_start_ts = int(current_time // INTERVAL_SEC) * INTERVAL_SEC + INTERVAL_SEC
            
            if (next_start_ts - current_time) < 60 and next_start_ts not in MINTED_MARKETS_CACHE:
                market_data = await rest_client.get_market_by_start_time(next_start_ts)
                if market_data:
                    cond_id, t_y, t_n, title, _ = market_data
                    bot = InventoryMarketMaker(cond_id, t_y, t_n, title, global_clob)
                    success = await bot.execute_onchain_split(INITIAL_SPLIT_USDC)
                    if success:
                        MINTED_MARKETS_CACHE.add(next_start_ts)
        except Exception: pass
        await asyncio.sleep(10)

# === ГЛАВНЫЙ ЦИКЛ ===
async def run_market_loop():
    logger.info(f"🚀 БОТ ЗАПУЩЕН (MOMENTUM V5 + OBI + DUAL-LEG)\nСплит: ${INITIAL_SPLIT_USDC} | Лимит риска: ${BASE_RISK_USDC}")
    
    global_clob = None
    connector = aiohttp.TCPConnector(limit=10, force_close=False)
    
    async with aiohttp.ClientSession(connector=connector) as session:
        rest = PolymarketRESTClient(session)
        asyncio.create_task(pre_mint_worker(rest, global_clob))
        
        while True:
            current_time = time.time()
            current_start_ts = int(current_time // INTERVAL_SEC) * INTERVAL_SEC
            
            market_data = await rest.get_market_by_start_time(current_start_ts)
            if not market_data:
                await asyncio.sleep(2)
                continue
                
            cond_id, t_y, t_n, title, end_ts = market_data
            bot = InventoryMarketMaker(cond_id, t_y, t_n, title, global_clob)
            
            if current_start_ts not in MINTED_MARKETS_CACHE:
                success = await bot.execute_onchain_split(INITIAL_SPLIT_USDC)
                if not success:
                    await asyncio.sleep(10)
                    continue
                MINTED_MARKETS_CACHE.add(current_start_ts)
            else:
                bot.inventory_yes += INITIAL_SPLIT_USDC
                bot.inventory_no += INITIAL_SPLIT_USDC

            logger.info(f"🎯 Торги начались: {title} | Баланс: {bot.inventory_yes:.2f} YES | {bot.inventory_no:.2f} NO")
            
            # ТЕЛЕГРАМ - Только старт
            asyncio.create_task(send_tg_message(f"🎯 Торги начались!\n{title}\nБаланс: {bot.inventory_yes:.0f} YES | {bot.inventory_no:.0f} NO"))
            
            market_state = {'y_b': None, 'y_a': None, 'n_b': None, 'n_a': None, 
                            'y_b_s': 0, 'y_a_s': 0, 'n_b_s': 0, 'n_a_s': 0}

            async def on_ws_message(msg):
                msgs = msg if isinstance(msg, list) else [msg]
                updated = False
                for m in msgs:
                    if isinstance(m, dict):
                        asset = m.get("asset_id")
                        if asset == t_y:
                            if m.get("best_bid"): 
                                market_state['y_b'] = float(m["best_bid"])
                                market_state['y_b_s'] = float(m.get("best_bid_size", 0))
                            if m.get("best_ask"): 
                                market_state['y_a'] = float(m["best_ask"])
                                market_state['y_a_s'] = float(m.get("best_ask_size", 0))
                            updated = True
                        elif asset == t_n:
                            if m.get("best_bid"): 
                                market_state['n_b'] = float(m["best_bid"])
                                market_state['n_b_s'] = float(m.get("best_bid_size", 0))
                            if m.get("best_ask"): 
                                market_state['n_a'] = float(m["best_ask"])
                                market_state['n_a_s'] = float(m.get("best_ask_size", 0))
                            updated = True
                            
                if updated and None not in (market_state['y_b'], market_state['y_a'], market_state['n_b'], market_state['n_a']):
                    await bot.process_market_tick(
                        market_state['y_b'], market_state['y_a'], market_state['y_b_s'], market_state['y_a_s'],
                        market_state['n_b'], market_state['n_a'], market_state['n_b_s'], market_state['n_a_s']
                    )

            import websockets
            wss_url = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
            try:
                async with websockets.connect(wss_url, ping_interval=None) as ws:
                    await ws.send(json.dumps({"assets_ids": [t_y, t_n], "type": "market", "custom_feature_enabled": True}))
                    async def ping_loop():
                        while True:
                            await asyncio.sleep(10)
                            try: await ws.send("PING")
                            except: break
                    ping_task = asyncio.create_task(ping_loop())
                    
                    while time.time() < (current_start_ts + INTERVAL_SEC - 5):
                        try:
                            message = await asyncio.wait_for(ws.recv(), timeout=2.0)
                            if message != "PONG": await on_ws_message(json.loads(message))
                        except asyncio.TimeoutError: continue 
                    ping_task.cancel()
            except Exception as e:
                logger.error(f"⚠️ Ошибка WebSocket: {e}")
                
            logger.info(f"🏁 Рынок завершен: {title}\n📦 Остаток: {bot.inventory_yes:.2f} YES | {bot.inventory_no:.2f} NO")
            
            # ТЕЛЕГРАМ - Итоги
            asyncio.create_task(send_tg_message(f"🏁 Рынок завершен!\n{title}\n📦 Остаток до экспирации:\nYES: {bot.inventory_yes:.2f}\nNO: {bot.inventory_no:.2f}"))
            
            while time.time() < (current_start_ts + INTERVAL_SEC + 1):
                await asyncio.sleep(1)

if __name__ == "__main__":
    import sys
    if sys.platform == 'win32': asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    try: asyncio.run(run_market_loop())
    except KeyboardInterrupt: 
        logger.info("Остановлено.")