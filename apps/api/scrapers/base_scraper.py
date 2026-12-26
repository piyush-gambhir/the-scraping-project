from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Optional, Dict, Any, List, Tuple
from pydantic import BaseModel
from enum import Enum
import asyncio
import structlog

if TYPE_CHECKING:
    from bs4 import BeautifulSoup

logger = structlog.get_logger()


class ScrapingMode(Enum):
    STATIC = "static"
    DYNAMIC = "dynamic"
    INTERACTIVE = "interactive"


class BrowserConfig(BaseModel):
    headless: bool = True
    timeout: int = 30
    wait_for_selector: Optional[str] = None
    wait_for_timeout: int = 5000
    viewport_width: int = 1920
    viewport_height: int = 1080
    user_agent: Optional[str] = None
    extra_headers: Dict[str, str] = {}
    cookies: List[Dict[str, Any]] = []
    proxy_url: Optional[str] = None
    device: Optional[str] = None


class ScrapingResult(BaseModel):
    url: str
    content: str
    metadata: Dict[str, Any]
    success: bool
    error_message: Optional[str] = None
    load_time: float
    content_length: int
    status_code: Optional[int] = None


class BaseScraper(ABC):
    def __init__(self, config: BrowserConfig):
        self.config = config
        self.session_cookies: List[Dict[str, Any]] = []

    @abstractmethod
    async def scrape(self, url: str, **kwargs) -> ScrapingResult:
        """Scrape content from URL"""
        pass

    @abstractmethod
    async def cleanup(self):
        """Clean up resources"""
        pass

    def _process_content(self, content: str, url: str) -> Tuple[Dict[str, Any], str]:
        """
        Return the metadata and the cleaned text of a page, parsing it once for both.

        CPU-bound and synchronous: call it in a worker thread.
        """
        from bs4 import BeautifulSoup

        try:
            soup = BeautifulSoup(content, "html.parser")
        except Exception:
            # Each step then parses for itself and reports the error its own way.
            soup = None

        # Order matters: metadata only reads the tree, cleaning removes parts of it.
        metadata = self._extract_metadata(content, url, soup)
        return metadata, self._clean_content(content, soup)

    def _extract_metadata(
        self, content: str, url: str, soup: Optional["BeautifulSoup"] = None
    ) -> Dict[str, Any]:
        """Extract basic metadata from content. Does not modify `soup`."""
        from bs4 import BeautifulSoup

        try:
            if soup is None:
                soup = BeautifulSoup(content, "html.parser")

            metadata = {
                "title": "",
                "description": "",
                "canonical_url": url,
                "language": "",
                "author": "",
                "published_date": "",
                "modified_date": "",
                "keywords": [],
                "images": [],
                "links": [],
                "schema_org": [],
            }

            title_tag = soup.find("title")
            if title_tag:
                metadata["title"] = title_tag.get_text().strip()

            desc_tag = soup.find("meta", attrs={"name": "description"})
            if desc_tag:
                metadata["description"] = desc_tag.get("content", "").strip()

            canonical_tag = soup.find("link", attrs={"rel": "canonical"})
            if canonical_tag:
                metadata["canonical_url"] = canonical_tag.get("href", url)

            html_tag = soup.find("html")
            if html_tag:
                metadata["language"] = html_tag.get("lang", "")

            author_tag = soup.find("meta", attrs={"name": "author"})
            if author_tag:
                metadata["author"] = author_tag.get("content", "").strip()

            keywords_tag = soup.find("meta", attrs={"name": "keywords"})
            if keywords_tag:
                keywords = keywords_tag.get("content", "").strip()
                metadata["keywords"] = [
                    k.strip() for k in keywords.split(",") if k.strip()
                ]

            images = soup.find_all("img")
            metadata["images"] = [
                {
                    "src": img.get("src", ""),
                    "alt": img.get("alt", ""),
                    "title": img.get("title", ""),
                }
                for img in images[:10]
            ]

            links = soup.find_all("a", href=True)
            metadata["links"] = [
                {
                    "href": link.get("href", ""),
                    "text": link.get_text().strip()[:100],
                    "rel": link.get("rel", []),
                }
                for link in links[:20]
            ]

            schema_scripts = soup.find_all("script", type="application/ld+json")
            for script in schema_scripts:
                try:
                    import json

                    schema_data = json.loads(script.string)
                    metadata["schema_org"].append(schema_data)
                except:
                    continue

            return metadata

        except Exception as e:
            logger.error("Failed to extract metadata", error=str(e), url=url)
            return {
                "title": "",
                "description": "",
                "canonical_url": url,
                "error": str(e),
            }

    def _clean_content(
        self, content: str, soup: Optional["BeautifulSoup"] = None
    ) -> str:
        """Clean and optimize HTML content for LLM processing. Modifies `soup`."""
        from bs4 import BeautifulSoup

        try:
            if soup is None:
                soup = BeautifulSoup(content, "html.parser")

            unwanted_tags = [
                "script",
                "style",
                "nav",
                "header",
                "footer",
                "aside",
                "advertisement",
                "ads",
                "sidebar",
            ]

            for tag_name in unwanted_tags:
                for tag in soup.find_all(tag_name):
                    tag.decompose()

            main_content = None
            for selector in [
                "main",
                "article",
                '[role="main"]',
                ".content",
                "#content",
            ]:
                main_content = soup.select_one(selector)
                if main_content:
                    break

            if main_content:
                content = str(main_content)
            else:
                content = str(soup.body) if soup.body else str(soup)

            soup = BeautifulSoup(content, "html.parser")

            for tag in soup.find_all():
                if not tag.get_text(strip=True) and not tag.find_all(
                    ["img", "video", "iframe"]
                ):
                    tag.decompose()

            text_content = soup.get_text(separator="\n", strip=True)

            lines = [line.strip() for line in text_content.split("\n")]
            lines = [line for line in lines if line]

            return "\n".join(lines)

        except Exception as e:
            logger.error("Failed to clean content", error=str(e))
            return content
