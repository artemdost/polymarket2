from curl_cffi import requests
import json
import urllib.parse

# Берем один из рынков, который не нашелся
market_title = "Bitcoin Up or Down - March 3, 9:00AM-9:05AM ET"
time_part = market_title.split(',')[-1].strip()
encoded_title = urllib.parse.quote(f"Bitcoin Up or Down {time_part}")

url_slug = "https://gamma-api.polymarket.com/events?slug=btc-updown-5m-1772546400"
url_search = f"https://gamma-api.polymarket.com/events?query={encoded_title}"

print("⏳ Тестируем API Полимаркета...")

try:
    print(f"1️⃣ Пробуем по прямому URL (slug): {url_slug}")
    resp1 = requests.get(url_slug, impersonate="chrome120", timeout=10)
    data1 = resp1.json() if resp1.status_code == 200 else {"error": resp1.status_code}
    
    print(f"2️⃣ Пробуем через поиск: {url_search}")
    resp2 = requests.get(url_search, impersonate="chrome120", timeout=10)
    data2 = resp2.json() if resp2.status_code == 200 else {"error": resp2.status_code}
    
    # Сохраняем всё в файл
    debug_data = {
        "slug_response": data1,
        "search_response": data2
    }
    
    with open("debug_api.json", "w", encoding="utf-8") as f:
        json.dump(debug_data, f, ensure_ascii=False, indent=4)
        
    print("✅ Готово! Ответы сохранены в файл debug_api.json")
    print("Открой его и скинь мне первые строк 30-50, или хотя бы посмотри: там внутри есть данные рынков или пустота [] ?")
    
except Exception as e:
    print(f"❌ Ошибка: {e}")