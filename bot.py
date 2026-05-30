import eth_account
import os
import time
import logging
from hyperliquid.info import Info
from hyperliquid.exchange import Exchange
from hyperliquid.utils import constants

# --- CONFIG ---
# Тепер адреса і ключ беруться із Variables у Railway
ACCOUNT_ADDRESS = os.getenv("ACCOUNT_ADDRESS")
PRIVATE_KEY = os.getenv("PRIVATE_KEY")
BASE_URL = constants.MAINNET_API_URL 

logging.basicConfig(
    level=logging.INFO, 
    format='%(asctime)s - %(message)s'
)

def run_cleanup():
    try:
        # Перевірка наявності налаштувань
        if not ACCOUNT_ADDRESS or not PRIVATE_KEY:
            logging.error("ПОМИЛКА: ACCOUNT_ADDRESS або PRIVATE_KEY не вказані у Variables!")
            return

        account = eth_account.Account.from_key(PRIVATE_KEY)
        info = Info(BASE_URL)
        exchange = Exchange(account, BASE_URL, account_address=ACCOUNT_ADDRESS)
        
        logging.info(f"--- [CLEANUP START] Гаманець: {ACCOUNT_ADDRESS} ---")

        # 1. Отримуємо активні позиції
        user_state = info.user_state(ACCOUNT_ADDRESS)
        active_positions = {} 
        for item in user_state.get('assetPositions', []):
            pos = item.get('position', {})
            szi = float(pos.get('szi', 0))
            if szi != 0:
                coin = pos.get('coin', '').upper()
                side = 'long' if szi > 0 else 'short'
                active_positions.setdefault(coin, {})[side] = True

        # 2. Отримуємо відкриті ордери
        open_orders = info.open_orders(ACCOUNT_ADDRESS)
        if not open_orders:
            logging.info("Ордерів не знайдено.")
            return

        # 3. Групуємо ордери з урахуванням side (A/B)
        coin_groups = {}
        for o in open_orders:
            data = o.get('order', o)
            coin = data.get('coin', '').upper()
            
            # Визначаємо Buy/Sell (B = Bid/Buy, A = Ask/Sell)
            is_buy = data.get('isBuy')
            if is_buy is None:
                side_val = data.get('side')
                is_buy = True if side_val == 'B' else False
            
            clean_order = {
                'coin': coin,
                'is_buy': is_buy,
                'reduce': data.get('reduceOnly', False),
                'oid': o.get('oid')
            }
            coin_groups.setdefault(coin, []).append(clean_order)

        total_cancelled = 0

        for coin, orders in coin_groups.items():
            # РОЗДІЛЕННЯ НА LONG ТА SHORT СЕТАПИ
            # LONG сетап: Entry (Buy Normal) + SL/TP (Sell Reduce)
            buy_normal = [o for o in orders if o['is_buy'] == True and o['reduce'] == False]
            sell_reduce = [o for o in orders if o['is_buy'] == False and o['reduce'] == True]
            
            # SHORT сетап: Entry (Sell Normal) + SL/TP (Buy Reduce)
            sell_normal = [o for o in orders if o['is_buy'] == False and o['reduce'] == False]
            buy_reduce = [o for o in orders if o['is_buy'] == True and o['reduce'] == True]

            # --- ПЕРЕВІРКА LONG СЕТАПУ ---
            long_setup = buy_normal + sell_reduce
            if long_setup:
                # Якщо позиції LONG немає
                if not active_positions.get(coin, {}).get('long'):
                    # Формула 1+2
                    if len(buy_normal) == 1 and len(sell_reduce) == 2:
                        logging.info(f"✅ {coin} LONG: Повний комплект. Окей.")
                    else:
                        logging.warning(f"❌ {coin} LONG: Сміття ({len(long_setup)} ордерів). Видаляємо.")
                        for o in long_setup:
                            exchange.cancel(o['coin'], o['oid'])
                            total_cancelled += 1

            # --- ПЕРЕВІРКА SHORT СЕТАПУ ---
            short_setup = sell_normal + buy_reduce
            if short_setup:
                # Якщо позиції SHORT немає
                if not active_positions.get(coin, {}).get('short'):
                    # Формула 1+2
                    if len(sell_normal) == 1 and len(buy_reduce) == 2:
                        logging.info(f"✅ {coin} SHORT: Повний комплект. Окей.")
                    else:
                        logging.warning(f"❌ {coin} SHORT: Сміття ({len(short_setup)} ордерів). Видаляємо.")
                        for o in short_setup:
                            exchange.cancel(o['coin'], o['oid'])
                            total_cancelled += 1

        if total_cancelled > 0:
            logging.info(f"Цикл завершено. Видалено ордерів: {total_cancelled}")
        else:
            logging.info("Сміття не знайдено, все чисто.")

    except Exception as e:
        logging.error(f"Помилка в роботі бота: {e}")

def main():
    logging.info("Бот запущений та готовий до роботи.")
    while True:
        run_cleanup()
        time.sleep(300) # Перевірка раз на 5 хвилин

if __name__ == "__main__":
    main()
