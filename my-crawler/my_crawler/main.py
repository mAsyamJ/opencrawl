from crawlee.crawlers import PlaywrightCrawler
from crawlee.http_clients import CurlImpersonateHttpClient
from .routes import router

async def main() -> None:
    """The crawler entry point."""
    crawler = PlaywrightCrawler(
        request_handler=router,
        headless=True,
        max_requests_per_crawl=10,
        http_client=CurlImpersonateHttpClient(),
    )


    await crawler.run(
        [
            'https://www.drips.network/wave/stellar/issues',
        ]
    )
