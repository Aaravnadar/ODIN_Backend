""" The web scraper for the ODIN website's VR news list """
# Written with the help of an AI tool (Claude Code), from the class web scraping lesson:
# https://pages.opencodingsociety.com/web-scraping/
import time
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

# Says honestly who is asking, so the site's owner can tell what this is
USER_AGENT = "ClassNonprofitScraper/1.0 (Educational Web Project)"

# The most this reads from a page, and the longest it keeps reading, so a huge or very slow
# answer cannot hold the server up
MAX_BYTES = 2_000_000
MAX_SECONDS = 6


def _is_http_url(url):
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def parse_public_items(html, page_url, tag_name="h2", css_class=None):
    """The title and link of every matching element in the page's HTML, as a list of
    {"title": ..., "url": ...}. An element with no title or no web link is skipped, and a link
    that shows up twice on the page is kept once."""
    soup = BeautifulSoup(html, "html.parser")
    elements = soup.find_all(tag_name, class_=css_class) if css_class else soup.find_all(tag_name)

    items = []
    seen = []
    for el in elements:
        title = el.get_text(" ", strip=True)
        link_el = el.find("a")
        raw_href = link_el["href"].strip() if link_el and link_el.has_attr("href") else ""
        # A relative link such as /news/story becomes a full address
        full_url = urljoin(page_url, raw_href) if raw_href else ""

        if title and full_url and _is_http_url(full_url) and full_url not in seen:
            seen.append(full_url)
            items.append({"title": title, "url": full_url})
    return items


def scrape_public_items(page_url, tag_name="h2", css_class=None, delay_seconds=1):
    """Downloads one public page and returns its items. Raises a requests error when the page
    cannot be read. Pauses after the request so two syncs in a row do not hurry the site."""
    started = time.monotonic()
    # Waits at most 3 seconds to connect and 5 for each piece of the answer
    response = requests.get(page_url, headers={"User-Agent": USER_AGENT}, timeout=(3, 5), stream=True)
    try:
        response.raise_for_status()
        # A redirect may only lead to an https page on the same site
        landed, asked = urlparse(response.url), urlparse(page_url)
        if landed.scheme != "https" or landed.hostname != asked.hostname:
            raise requests.exceptions.RequestException("The page redirected to another site.")
        body = b""
        for chunk in response.iter_content(chunk_size=65536):
            body += chunk
            if len(body) > MAX_BYTES or time.monotonic() - started > MAX_SECONDS:
                raise requests.exceptions.RequestException("The page was too large or too slow.")
    finally:
        response.close()

    html = body.decode(response.encoding or "utf-8", errors="replace")
    items = parse_public_items(html, page_url, tag_name, css_class)

    if delay_seconds > 0:
        time.sleep(delay_seconds)
    return items
