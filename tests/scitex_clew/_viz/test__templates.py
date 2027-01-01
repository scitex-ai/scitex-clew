"""Regression checks for offline HTML verification diagrams."""

import re
from base64 import b64decode
from urllib.parse import urlsplit

from scitex_clew._viz._templates import get_html_template


def test_html_page_loads_no_external_resources():
    # Arrange
    diagram = "flowchart TD\nA --> B"
    # Act
    page = get_html_template("Verification DAG", diagram)
    resource_urls = re.findall(
        r"<(?:script|link|img|iframe|source|video|audio)\b[^>]+"
        r"\b(?:src|href|poster)\s*=\s*[\"']([^\"']+)",
        page,
        re.IGNORECASE,
    )
    for url in resource_urls[:]:
        if url.startswith("data:text/css;base64,"):
            css = b64decode(url.split(",", 1)[1]).decode("utf-8")
            resource_urls.extend(re.findall(r"url\(\s*[\"']?([^\"')]+)", css))
    external = [
        urlsplit(url).netloc or url
        for url in resource_urls
        if not url.startswith("data:")
    ]
    # Assert
    assert external == []
