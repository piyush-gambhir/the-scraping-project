from bs4 import BeautifulSoup, Tag, Comment
import re
from typing import List, Optional, Union
import aiofiles
import os

from pathlib import Path

from utils.logger import setup_logger

logger = setup_logger(__name__)


async def save_html_to_file(html: str, file_path: str) -> None:
    try:
        if not html:
            logger.error("HTML content is empty. Cannot save.")
            return

        base_dir = Path.cwd().resolve()
        candidate = file_path.lstrip("/")
        resolved = (base_dir / candidate).resolve()
        if not resolved.is_relative_to(base_dir) or resolved == base_dir:
            raise ValueError(f"Unsafe HTML output path outside working directory: {file_path!r}")

        directory = resolved.parent
        os.makedirs(directory, exist_ok=True)
        logger.info(f"Ensured directory exists: {directory}")

        async with aiofiles.open(resolved, "w", encoding="utf-8") as f:
            await f.write(html)
        logger.info(f"HTML content successfully saved to {resolved}")
    except Exception as e:
        logger.error(f"Failed to save HTML content to file: {e}")
        raise


def extract_image_urls_from_html(soup: Union[str, BeautifulSoup]) -> List[str]:
    """
    Extracts all image URLs from the provided HTML content using a comprehensive regex pattern.
    This method searches through the entire HTML content as plain text.
    """
    if isinstance(soup, str):
        soup = BeautifulSoup(soup, "html.parser")

    html = str(soup)
    image_url_pattern = re.compile(
        r"https?://[^\s\"'<>]+?\.(?:jpg|jpeg|webp)(?:\?[^\"'\s<>]*)?",
        re.IGNORECASE,
    )

    all_image_urls = re.findall(image_url_pattern, html)

    image_urls = list(set(all_image_urls))
    logger.info(f"Extracted {len(image_urls)} image URLs: {image_urls}")
    return image_urls


def remove_irrelevant_tags(
    soup: Union[str, BeautifulSoup],
    tags_to_remove: Optional[List[str]] = None,
    image_src_pattern: Optional[str] = r"^/static/.*|\.svg$|\.gif$|^data:image/.*|^$",
) -> BeautifulSoup:
    """
    Removes specified irrelevant tags from the HTML.

    Args:
        soup (Union[str, BeautifulSoup]): HTML content to process
        tags_to_remove (Optional[List[str]]): List of tag names to remove. Defaults to a predefined list if None.
        image_src_pattern (Optional[str]): Regex pattern to match image sources for removal.

    Returns:
        BeautifulSoup: The modified BeautifulSoup object with irrelevant tags removed.
    """
    if isinstance(soup, str):
        soup = BeautifulSoup(soup, "html.parser")

    if tags_to_remove is None:
        tags_to_remove = [
            "script",
            "style",
            "nav",
            "footer",
            "header",
            "aside",
            "form",
            "button",
            "input",
            "select",
            "textarea",
            "figure",
            "svg",
            "path",
            "g",
            "defs",
            "clipPath",
            "meta",
            "link",
            "title",
            "noscript",
            "font",
            "a",
            "hr",
            "param",
            "base",
            "ins",
            "del",
            "br",
            "img",
        ]

    if image_src_pattern:
        try:
            img_pattern = re.compile(image_src_pattern)
            for img in soup.find_all("img", src=img_pattern):
                img.decompose()
        except re.error as e:
            logger.error(
                f"Invalid image source regex pattern: {image_src_pattern}. Error: {e}"
            )

    logger.info("Starting to remove irrelevant tags")

    for tag in tags_to_remove:
        elements = soup.find_all(tag)
        for element in elements:
            element.decompose()

    logger.info("Successfully removed irrelevant tags")
    return soup


def remove_empty_tags(
    soup: Union[str, BeautifulSoup],
    self_closing_tags: list = ["br", "hr", "img", "input", "meta", "link"],
    exempt_tags: list = ["iframe", "script", "style"],
) -> BeautifulSoup:
    """
    Recursively removes empty tags from the HTML.
    A tag is considered empty if it has no meaningful text and no child tags.
    Certain tags can be exempted from removal regardless of their content.

    One bottom-up pass: a tag is judged after everything inside it, so a parent
    that only held removed tags is itself seen as empty.
    """
    if isinstance(soup, str):
        soup = BeautifulSoup(soup, "html.parser")

    tags = soup.find_all(True)
    removed = set()

    # Reversed document order visits every child before its parent.
    for tag in reversed(tags):
        if tag.name == "img" and tag.get("src", "") == "":
            remove = True
        elif tag.name == "a" and not tag.has_attr("href"):
            remove = True
        elif tag.name in self_closing_tags or tag.name in exempt_tags:
            remove = False
        else:
            # The strings get_text() would use for this tag (no comments etc.).
            text_types = tag.interesting_string_types or tag.MAIN_CONTENT_STRING_TYPES
            remove = all(
                id(child) in removed
                if isinstance(child, Tag)
                else not child.get_text(strip=True, types=text_types)
                for child in tag.contents
            )
        if remove:
            removed.add(id(tag))

    # Document order again: removing a tag also destroys everything inside it.
    for tag in tags:
        if id(tag) in removed and not tag.decomposed:
            tag.decompose()

    logger.info(
        "Successfully removed empty tags and specified tags without required attributes"
    )
    return soup


def remove_html_comments(soup: Union[str, BeautifulSoup]) -> BeautifulSoup:
    """
    Removes HTML comments from the HTML.
    """
    if isinstance(soup, str):
        soup = BeautifulSoup(soup, "html.parser")

    logger.info("Removing HTML comments")
    comments = soup.find_all(string=lambda text: isinstance(text, Comment))
    for comment in comments:
        comment.extract()
    logger.info("Successfully removed HTML comments")
    return soup


def remove_hidden_elements(soup: Union[str, BeautifulSoup]) -> BeautifulSoup:
    """
    Removes elements that are hidden via inline styles.
    """
    if isinstance(soup, str):
        soup = BeautifulSoup(soup, "html.parser")

    logger.info("Removing hidden elements")
    hidden_elements = soup.find_all(
        style=lambda value: value and "display:none" in value.replace(" ", "").lower()
    )
    for element in hidden_elements:
        element.decompose()
    logger.info("Successfully removed hidden elements")
    return soup


def remove_inline_styles_and_scripts(soup: Union[str, BeautifulSoup]) -> BeautifulSoup:
    """
    Removes inline styles and script attributes from all tags.
    """
    if isinstance(soup, str):
        soup = BeautifulSoup(soup, "html.parser")

    logger.info("Removing inline styles and script attributes")
    for tag in soup.find_all(True):
        if tag.has_attr("style"):
            del tag["style"]
        for attr in list(tag.attrs):
            if attr.startswith("on"):
                del tag[attr]
    logger.info("Successfully removed inline styles and script attributes")
    return soup


def normalize_whitespace(soup: Union[str, BeautifulSoup]) -> BeautifulSoup:
    """
    Normalizes whitespace in the text nodes of the HTML.
    """
    if isinstance(soup, str):
        soup = BeautifulSoup(soup, "html.parser")

    logger.info("Normalizing whitespace")
    for element in soup.find_all(text=True):
        if isinstance(element, Comment):
            continue
        cleaned_text = re.sub(r"\s+", " ", element.string).strip()
        element.replace_with(cleaned_text)
    logger.info("Successfully normalized whitespace")
    return soup


def remove_duplicate_attributes(soup: Union[str, BeautifulSoup]) -> BeautifulSoup:
    """
    Removes duplicate attributes from all tags.
    """
    if isinstance(soup, str):
        soup = BeautifulSoup(soup, "html.parser")

    logger.info("Removing duplicate attributes")
    for tag in soup.find_all(True):
        seen = {}
        attrs = tag.attrs
        for attr, value in list(attrs.items()):
            if attr in seen:
                del tag.attrs[attr]
            else:
                seen[attr] = value
    logger.info("Successfully removed duplicate attributes")
    return soup


def remove_irrelevant_attributes(
    soup: Union[str, BeautifulSoup],
    relevant_attributes: list | None = ["src"],
) -> BeautifulSoup:
    """
    Removes all attributes from tags except those specified in relevant_attributes.

    Args:
        soup (Union[str, BeautifulSoup]): HTML content to process
        relevant_attributes (list): List of attribute names to keep

    Returns:
        BeautifulSoup: The processed BeautifulSoup object
    """
    if isinstance(soup, str):
        soup = BeautifulSoup(soup, "html.parser")

    logger.info("Removing irrelevant attributes from tags")

    for tag in soup.find_all(True):
        attrs = list(tag.attrs.keys())

        for attr in attrs:
            if attr not in relevant_attributes:
                del tag[attr]

    logger.info("Successfully removed irrelevant attributes")
    return soup
