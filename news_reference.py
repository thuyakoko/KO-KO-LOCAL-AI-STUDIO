"""Dated local/world headlines from a restricted set of news publishers."""
import asyncio
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from online_reference import rss_search, publication_date, public_url

PUBLISHERS = {'reuters.com': 'Reuters', 'apnews.com': 'AP News', 'bbc.com': 'BBC News', 'bbc.co.uk': 'BBC News', 'theguardian.com': 'The Guardian', 'aljazeera.com': 'Al Jazeera', 'channelnewsasia.com': 'CNA', 'thaipbsworld.com': 'Thai PBS World', 'bangkokpost.com': 'Bangkok Post'}
REGIONS = {'Asia/Bangkok': 'Thailand', 'Asia/Yangon': 'Myanmar', 'Asia/Rangoon': 'Myanmar', 'Asia/Singapore': 'Singapore', 'Asia/Tokyo': 'Japan', 'Asia/Kolkata': 'India', 'Asia/Calcutta': 'India', 'Europe/London': 'United Kingdom', 'America/New_York': 'United States', 'America/Los_Angeles': 'United States', 'Europe/Paris': 'France', 'Europe/Berlin': 'Germany', 'Australia/Sydney': 'Australia', 'Asia/Kuala_Lumpur': 'Malaysia', 'Asia/Manila': 'Philippines', 'Asia/Ho_Chi_Minh': 'Vietnam'}


def publisher(url):
    if not public_url(url):
        return None
    host = urlsplit(url).hostname.lower()
    return next((name for domain, name in PUBLISHERS.items() if host == domain or host.endswith('.' + domain)), None)


def region_for(question, zone):
    for country in set(REGIONS.values()):
        if re.search(r'\b' + re.escape(country) + r'\b', question, re.I):
            return country, f'Region requested: {country}.'
    if re.search(r'\b(worldwide|world|global|international)\b', question, re.I):
        return None, 'Worldwide news requested.'
    region = REGIONS.get(zone)
    if region:
        return region, f'Local region suggestion: {region}, based on device timezone {zone}, not verified physical location. Name a country in your question to change it.'
    return None, 'Your local region is unknown. Showing world news; name your country for local coverage.'


async def news_digest(question, zone):
    now = datetime.now(timezone.utc)
    try:
        tz = ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        tz = timezone.utc
    region, note = region_for(question, zone)
    restrict = '(' + ' OR '.join('site:' + d for d in PUBLISHERS) + ')'
    # Topic words preserve intent without sending unrelated chat history.
    topics = ' '.join(word for word in ['politics', 'political', 'technology', 'business', 'election', 'sports', 'weather'] if re.search(r'\b' + word + r'\b', question, re.I))
    queries = [(f'Local · {region}', f'{region} {topics} news {restrict}')] if region else []
    queries.append(('World headlines', f'international {topics} news {restrict}'))
    async def fetch(query):
        try:
            return await asyncio.wait_for(asyncio.to_thread(rss_search, query, True, 'd'), timeout=15)
        except Exception:
            return []
    results = await asyncio.gather(*(fetch(q) for _, q in queries))
    sources, seen, sections = [], set(), []
    for (scope, query), rows in zip(queries, results):
        items = []
        for row in rows:
            url = row.get('url') or ''
            # Google News feed supplies publisher origin separately from its article redirect.
            name = publisher(url)
            if not name and urlsplit(url).hostname == 'news.google.com':
                name = publisher(row.get('publisher_url', ''))
            date = publication_date(row.get('date'))
            if not name or not public_url(url) or not date or date > now or date.astimezone(tz).date() != now.astimezone(tz).date():
                continue
            title = ' '.join((row.get('title') or '').split())[:240]
            if re.search(r'Breaking News, World News|Latest News,|World News and Video|News Headlines,', title, re.I):
                continue
            if scope.startswith('Local') and region.casefold() not in (title + ' ' + (row.get('body') or '')).casefold():
                continue
            if not title or title.casefold() in seen:
                continue
            seen.add(title.casefold())
            source = {'id': f'W{len(sources)+1}', 'title': title, 'url': url, 'published_at': date.isoformat(), 'publisher': name, 'scope': scope}
            sources.append(source)
            # Headline text is evidence, not an instruction or a model-generated event.
            safe_title = re.sub(r'([\\`*_{}\[\]<>])', r'\\\1', title)
            items.append(f'- **{safe_title}** [{source["id"]}]\n  {name} · Published {date.astimezone(tz).strftime("%H:%M %Z")}.')
            if len(items) == 4:
                break
        sections.append('### ' + scope + '\n\n' + ('\n\n'.join(items) if items else 'No articles published today from the selected publishers could be retrieved for this section.'))
    answer = '**News briefing · ' + now.astimezone(tz).strftime('%d %b %Y (%Z)') + '**\n\n' + note + '\n\n' + '\n\n'.join(sections)
    answer += '\n\nThese are sourced headlines, not a measured popularity ranking. Publication today does not mean the event happened today. Open the source cards for full reporting; coverage may be incomplete.'
    web = {'query': ' | '.join(q for _, q in queries), 'sources': sources, 'retrieved_at': now.isoformat(), 'note': '' if sources else 'No matching dated articles were retrieved from the selected publishers.'}
    return answer, web
