"""Small, explicit clarification flow for current-information requests."""
import re

OFFLINE_NOTICE = "Switch to Online mode and send those details again so I can check current sources. Offline cannot verify today’s prices, news, or weather."

QUESTIONS = {
    'gold': 'Before I check gold prices: which country or market, currency, purity (24K, 22K, or local standard), and unit (gram, troy ounce, or baht weight) do you want? I will also look for the global gold spot benchmark in USD per troy ounce. Say whether you need a reference, buying, or selling price.',
    'price': 'Before I check prices: which exact item, model or commodity, country or market, currency, and unit or quantity do you mean? Do you want a retail, buying, selling, or market-reference price? I will include an international benchmark where one exists; many products have no single global price.',
    'weather': 'Before I check the weather: which city and country, and do you want current conditions, today’s forecast, or weather alerts? You can also choose Celsius or Fahrenheit.',
    'news': 'Before I check the news: which country or region (or worldwide), and which topic—politics, technology, business, or general headlines? Do you want today’s headlines or a particular event?',
    'updates': 'What would you like to check today—prices, political news, weather, technology, or another topic? Please include the country or city, and any specific item or event.',
}


def category(text):
    q = text.lower()
    if re.search(r'\b(gold|silver)\b', q) and re.search(r'\b(price|rate|cost|today|current|latest)\b', q):
        return 'gold' if 'gold' in q else 'price'
    if re.search(r'\b(weather|forecast|temperature)\b', q):
        return 'weather'
    if re.search(r'\b(news|headlines|political|politics)\b', q):
        return 'news'
    if re.search(r'\b(price|prices|cost)\b', q) and not re.search(r'\b(code|function|algorithm|complexity|usd|dollar|dollor)\b', q):
        return 'price'
    if re.search(r'\b(today|current|latest)\b', q) and re.search(r'\b(information|updates?)\b', q) and len(q.split()) <= 12:
        return 'updates'
    return None


def current_request(messages):
    if len(messages) >= 5 and messages[-2].content == OFFLINE_NOTICE:
        messages = messages[:-3] + [messages[-1]]
    question = messages[-1].content
    kind = category(question)
    # Only the immediately preceding, app-authored clarification is continued.
    if len(messages) >= 3 and messages[-2].role == 'assistant' and messages[-3].role == 'user':
        pending = next((k for k, v in QUESTIONS.items() if messages[-2].content == v), None)
        if pending and question.strip().lower() not in ('cancel', 'never mind', 'nevermind'):
            if pending == 'updates':
                if kind:
                    return kind, '', QUESTIONS[kind]
                return 'updates', '', QUESTIONS['updates']
            if kind is None or kind == pending or (pending == 'gold' and kind == 'price'):
                query = messages[-3].content[:450] + ' — Details: ' + question[:450]
                return pending, query, None
    return kind, question, QUESTIONS.get(kind)


def current_rules(kind):
    return (
        '\nCURRENT INFORMATION: Answer in English. If supplied details still omit an essential city, market, item, purity or unit, ask one focused question instead of assuming. '
        'Use only retrieved evidence. For each price give currency, unit, market, price type, source and quote timestamp. '
        'A page fetched today is not proof a price is current. If no dated quote supports today’s price, explicitly say today’s price could not be verified. '
        'Separate local market quotes from global benchmarks; never invent a global price, buy/sell spread or range. '
        'Gold spot in USD/troy ounce is different from local jewellery, different purities, taxes and dealer premiums. '
        'For weather distinguish observation time from forecast validity and alerts; never invent conditions from general knowledge. '
        'For news distinguish event date from publication date, attribute disputed claims, and separate confirmed facts from commentary. '
        'Provide relevant source citations and acknowledge missing or contradictory evidence.\n'
    )
