"""Daily USD reference rates, never guessed from model knowledge or location."""
import math
import re
from datetime import datetime, timezone, timedelta

CURRENCIES = {'mmk': 'MMK', 'kyat': 'MMK', 'ကျပ်': 'MMK', 'thb': 'THB', 'baht': 'THB', 'ဘတ်': 'THB', 'eur': 'EUR', 'euro': 'EUR', 'jpy': 'JPY', 'yen': 'JPY', 'sgd': 'SGD', 'gbp': 'GBP'}
# A timezone suggests a region; it is not proof of physical location.
ZONE_CURRENCIES = {
    'Asia/Bangkok': 'THB', 'Asia/Yangon': 'MMK', 'Asia/Rangoon': 'MMK',
    'Asia/Tokyo': 'JPY', 'Asia/Singapore': 'SGD', 'Europe/London': 'GBP',
    'Asia/Kolkata': 'INR', 'Asia/Calcutta': 'INR', 'Asia/Kuala_Lumpur': 'MYR',
    'Asia/Ho_Chi_Minh': 'VND', 'Asia/Saigon': 'VND', 'Asia/Manila': 'PHP',
    'Asia/Shanghai': 'CNY', 'Asia/Hong_Kong': 'HKD', 'Asia/Seoul': 'KRW',
    'Australia/Sydney': 'AUD', 'Australia/Perth': 'AUD', 'Australia/Melbourne': 'AUD',
    'Pacific/Auckland': 'NZD', 'America/Toronto': 'CAD', 'America/Vancouver': 'CAD',
    'Europe/Paris': 'EUR', 'Europe/Berlin': 'EUR', 'Europe/Rome': 'EUR',
    'Europe/Madrid': 'EUR', 'Europe/Amsterdam': 'EUR', 'Europe/Dublin': 'EUR',
    'Asia/Dubai': 'AED', 'Europe/Zurich': 'CHF',
}
SUPPORTED_LOCAL = set(ZONE_CURRENCIES.values())
CURRENCIES.update({code.lower(): code for code in SUPPORTED_LOCAL})


def local_currency(preference='auto', timezone_name=''):
    if preference in SUPPORTED_LOCAL:
        return preference, f'Using your selected local currency: **{preference}**.'
    code = ZONE_CURRENCIES.get(timezone_name) if preference == 'auto' else None
    if code:
        return code, f'Local currency suggestion: **{code}**, based on your device timezone ({timezone_name}). This may differ from your physical location; change Local currency if needed.'
    return None, ''

_cache = None


def answer_language(question, preference='auto'):
    if preference != 'auto':
        return preference
    if re.search(r'\b(in Burmese|in Myanmar|Burmese language)\b', question, re.I):
        return 'burmese'
    return 'burmese' if re.search(r'[\u1000-\u109f]', question) else 'english'


def currency_intent(question, previous=''):
    def is_rate(text):
        return bool(re.search(r'(?i)(doll[ao]r|\busd\b|ဒေါ်လာ).*(price|rate|today|to\b|mmk|thb|eur|jpy|sgd|gbp|စျေး|ဈေး|ကျပ်|ဘတ်)|exchange rate|ငွေလဲ', text))
    if not is_rate(question) and not (is_rate(previous) and len(question.split()) <= 8 and any(k in question.lower() for k in CURRENCIES)):
        return False, None
    if re.search(r'\b(CAD|AUD|NZD|Canadian|Australian)\b', question, re.I) and not re.search(r'\bUSD\b|US dollar', question, re.I):
        return False, None
    target = None
    for word, code in CURRENCIES.items():
        if (re.search(r'\b' + word + r'\b', question, re.I) if word.isascii() else word in question):
            target = code
            break
    return True, target


def clarification(language):
    if language == 'burmese':
        return 'အမေရိကန်ဒေါ်လာ (USD) ကို ဘယ်ငွေကြေးနဲ့ နှိုင်းယှဉ်ချင်ပါသလဲ — မြန်မာကျပ် (MMK) လား၊ ထိုင်းဘတ် (THB) လား။ ဥပမာ `USD to MMK today` လို့ မေးနိုင်ပါတယ်။'
    return 'Which currency do you want to compare the US dollar (USD) with—Myanmar kyat (MMK), Thai baht (THB), or another currency? For example: `USD to MMK today`. You can also set Local currency in the Online options.'


async def currency_answer(client, target, language):
    global _cache
    now = datetime.now(timezone.utc)
    try:
        cached = _cache and now - _cache[0] < timedelta(hours=1)
        if cached:
            data = _cache[1]
        else:
            response = await client.get('https://open.er-api.com/v6/latest/USD', timeout=15)
            response.raise_for_status()
            data = response.json()
        if data.get('result') != 'success' or data.get('base_code') != 'USD':
            raise ValueError('Invalid rates')
        rate = data['rates'][target]
        if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not math.isfinite(rate) or rate <= 0:
            raise ValueError('Invalid rate')
        updated = datetime.fromtimestamp(data['time_last_update_unix'], timezone.utc)
        if updated > now + timedelta(hours=24):
            raise ValueError('Invalid timestamp')
        if not cached:
            _cache = (now, data)
    except Exception:
        # No guesses or model-based fallback for a financial quote.
        message = ('လက်ရှိ ငွေလဲနှုန်းကို အတည်ပြု၍ မရသေးပါ။ အင်တာနက်ချိတ်ဆက်မှုကို စစ်ပြီး ပြန်စမ်းပါ။ ခန့်မှန်းထားသော နှုန်းကို မဖော်ပြပါ။' if language == 'burmese' else 'I could not verify the current exchange rate because the rate service is unavailable or returned invalid data. Please try again. I will not invent a dollar price.')
        return message, None
    stale = now - updated > timedelta(hours=48)
    stamp = updated.strftime('%Y-%m-%d %H:%M UTC')
    if language == 'burmese':
        message = f'**1 USD = {rate:,.4f} {target}**\n\nဝန်ဆောင်မှုပေးသူ၏ နှုန်းထားအချိန်: **{stamp}**။\n\nဤနှုန်းသည် နေ့စဉ် အကိုးအကားနှုန်းဖြစ်ပြီး လက်ရှိအချိန် ငွေလဲဆိုင် ဝယ်ဈေး/ရောင်းဈေး မဟုတ်ပါ။'
        if target == 'MMK':
            message += ' မြန်မာပြည်ရှိ ငွေလဲဆိုင် သို့မဟုတ် ပြင်ပဈေးကွက်နှုန်းနှင့် ကွာခြားနိုင်ပါသည်။'
        if stale:
            message += '\n\nသတိပြုရန်: ဤဒေတာသည် ၄၈ နာရီထက် ဟောင်းနေပါသည်။ ယနေ့နှုန်းဟု မယူဆပါနှင့်။'
    else:
        message = f'**1 USD = {rate:,.4f} {target}**\n\n**Provider rate timestamp:** {stamp}.\n\nThis is a daily reference rate, not a live bank or money-changer buy/sell quote. Fees and spreads are not included. **Buy/sell range: unavailable from this source.**'
        if target == 'MMK':
            message += ' Myanmar cash/market rates may differ substantially; this is not a Myanmar street-market quotation.'
        if stale:
            message += '\n\n**Stale data:** this rate is over 48 hours old. Do not treat it as today’s rate.'
    message += '\n\n[Rates By Exchange Rate API](https://www.exchangerate-api.com)'
    web = {'query': f'USD to {target} daily reference rate', 'retrieved_at': now.isoformat(), 'note': 'Data over 48 hours old.' if stale else '', 'sources': [{'id': 'FX1', 'title': 'ExchangeRate-API · USD daily reference rates', 'url': 'https://open.er-api.com/v6/latest/USD', 'published_at': updated.isoformat()}]}
    return message, web
