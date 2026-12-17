import json
import os
import re
import sys
import shutil
import threading
import types
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests
from pathlib import Path
from unittest.mock import Mock, patch, MagicMock

import substack_scraper as ss


class DummyScraper(ss.BaseSubstackScraper):
    def get_url_soup(self, url: str):
        return None


def image_response(content=b"image-bytes", content_type="image/jpeg", status=200):
    response = Mock()
    response.status_code = status
    response.headers = {"content-type": content_type}
    response.iter_content.return_value = [content]
    return response


def image_links(md):
    return re.findall(r"!\[[^\]]*\]\(([^)]+)\)", md)


# ---------------------------------------------------------------------------
# Existing tests (preserved)
# ---------------------------------------------------------------------------


def test_resolve_image_url_extracts_original_url():
    cdn_url = (
        "https://substackcdn.com/image/fetch/w_1456,c_limit,f_webp,q_auto:good,"
        "fl_progressive:steep/https%3A%2F%2Fbucket.s3.us-west-2.amazonaws.com%2Fimage.jpg"
    )

    assert ss.resolve_image_url(cdn_url) == "https://bucket.s3.us-west-2.amazonaws.com/image.jpg"


def test_asset_filename_uses_resolved_url_name():
    cdn_url = (
        "https://substackcdn.com/image/fetch/w_1456,c_limit,f_webp,q_auto:good,"
        "fl_progressive:steep/https%3A%2F%2Fbucket.s3.us-west-2.amazonaws.com%2Fimage.jpg%3Fv%3D1"
    )

    assert ss.asset_filename(cdn_url).endswith("-image.jpg")


def test_count_images_in_markdown_counts_cleaned_linked_images():
    markdown = "[![alt](https://cdn/a.png)](https://example.com)\n\n![plain](https://cdn/b.png)"

    assert ss.count_images_in_markdown(markdown) == 2


def test_single_post_url_initializes_without_fetching_all_posts(tmp_path):
    scraper = DummyScraper(
        "https://example.substack.com/p/my-post",
        str(tmp_path / "md"),
        str(tmp_path / "html"),
        download_images=True,
    )

    assert scraper.is_single_post is True
    assert scraper.post_slug == "my-post"
    assert scraper.base_substack_url == "https://example.substack.com/"
    assert scraper.post_urls == ["https://example.substack.com/p/my-post"]
    assert scraper.download_images is True


def test_parse_args_supports_images_flag(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        ["substack_scraper.py", "--url", "https://example.substack.com/p/post", "--images"],
    )

    args = ss.parse_args()

    assert args.url == "https://example.substack.com/p/post"
    assert args.images is True


# ---------------------------------------------------------------------------
# New tests
# ---------------------------------------------------------------------------


# 1. Parametrized test_clean_linked_images
@pytest.mark.parametrize(
    "input_md, expected",
    [
        pytest.param(
            "[![Image 1](/img/test/image1.png)](/img/test/image1.png)",
            "![Image 1](/img/test/image1.png)",
            id="basic_cleaning",
        ),
        pytest.param(
            "Check [this link](https://example.com) and [![photo](img.png)](img.png) and ![plain](other.png)",
            "Check [this link](https://example.com) and ![photo](img.png) and ![plain](other.png)",
            id="mixed_content",
        ),
        pytest.param(
            "[![CDN](https://substackcdn.com/image/fetch/w_1456/https%3A%2F%2Fexample.com%2Fphoto.jpg)](https://substackcdn.com/image/fetch/w_1456/https%3A%2F%2Fexample.com%2Fphoto.jpg)",
            "![CDN](https://substackcdn.com/image/fetch/w_1456/https%3A%2F%2Fexample.com%2Fphoto.jpg)",
            id="substack_cdn_urls",
        ),
        pytest.param(
            "![Already clean](https://example.com/img.png)",
            "![Already clean](https://example.com/img.png)",
            id="no_changes_needed",
        ),
        pytest.param(
            "",
            "",
            id="empty_content",
        ),
        pytest.param(
            "Line one\n\n[![img](a.png)](a.png)\n\nLine three",
            "Line one\n\n![img](a.png)\n\nLine three",
            id="preserve_newlines",
        ),
        pytest.param(
            '[![Image with "quotes" & special](https://example.com/img%20file.png)](https://example.com/img%20file.png)',
            '![Image with "quotes" & special](https://example.com/img%20file.png)',
            id="special_characters",
        ),
    ],
)
def test_clean_linked_images(input_md, expected):
    assert ss.clean_linked_images(input_md) == expected


# 2. test_resolve_image_url_passthrough
def test_resolve_image_url_passthrough():
    """Non-CDN URLs should pass through unchanged."""
    urls = [
        "https://example.com/photo.jpg",
        "https://bucket.s3.amazonaws.com/image.png",
        "https://i.imgur.com/abc123.gif",
        "/relative/path/image.png",
    ]
    for url in urls:
        assert ss.resolve_image_url(url) == url


# 3. test_is_post_url
@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://example.substack.com/p/my-post", True),
        ("https://example.substack.com/p/another-post-slug", True),
        ("https://example.substack.com/", False),
        ("https://example.substack.com/archive", False),
        ("https://example.substack.com/about", False),
    ],
)
def test_is_post_url(url, expected):
    assert ss.is_post_url(url) == expected


# 4. test_get_publication_url
@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://example.substack.com/p/my-post", "https://example.substack.com/"),
        ("https://blog.example.com/p/slug", "https://blog.example.com/"),
        ("http://test.substack.com/p/post-name", "http://test.substack.com/"),
    ],
)
def test_get_publication_url(url, expected):
    assert ss.get_publication_url(url) == expected


# 5. test_get_post_slug
@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://example.substack.com/p/my-post", "my-post"),
        ("https://example.substack.com/p/another-slug", "another-slug"),
        ("https://example.substack.com/p/slug-with-123", "slug-with-123"),
        ("https://example.substack.com/archive", "unknown_post"),
    ],
)
def test_get_post_slug(url, expected):
    assert ss.get_post_slug(url) == expected


# 6. test_process_markdown_images
@patch("substack_scraper.requests.Session.get")
def test_process_markdown_images(mock_get, tmp_path):
    """Images are saved beside the markdown and the link resolves from there."""
    mock_get.return_value = image_response()
    md_content = (
        "Some text\n"
        "![alt](https://substackcdn.com/image/fetch/w_1456,c_limit/https%3A%2F%2Fexample.com%2Fphoto.jpg)\n"
        "More text"
    )

    result = ss.process_markdown_images(md_content, tmp_path, "test-post")

    mock_get.assert_called_once()
    assert mock_get.call_args.args[0] == "https://example.com/photo.jpg"
    link = image_links(result)[0]
    assert link.startswith("assets/test-post/")
    assert (tmp_path / link).read_bytes() == b"image-bytes"
    assert "Some text" in result and "More text" in result


# 7. test_download_asset_error_handling
@patch("substack_scraper.requests.Session.get")
def test_download_asset_error_handling(mock_get, tmp_path):
    """Mock network error, verify graceful handling (returns None)."""
    mock_get.side_effect = ConnectionError("Network unreachable")

    result = ss.download_asset(
        "https://example.com/image.jpg",
        tmp_path / "image.jpg",
        "image",
    )

    assert result is None


# 8. test_scraper_initialization
def test_scraper_initialization(tmp_path):
    """Verify writer_name and directories are created."""
    md_dir = str(tmp_path / "md")
    html_dir = str(tmp_path / "html")

    scraper = DummyScraper(
        "https://example.substack.com/p/test-post",
        md_dir,
        html_dir,
    )

    assert scraper.writer_name == "example"
    assert os.path.isdir(os.path.join(md_dir, "example"))
    assert os.path.isdir(os.path.join(html_dir, "example"))

# 9. test_mdx_frontmatter_includes_source_url
def test_mdx_frontmatter_includes_source_url():
    """Verify the post URL is emitted as source_url in mdx frontmatter."""
    result = ss.BaseSubstackScraper.combine_metadata_and_content(
        "Title",
        "Subtitle",
        "2024-01-01",
        "Author",
        "",
        "5",
        "Body",
        frontmatter_format="mdx",
        source_url="https://example.substack.com/p/test-post",
    )

    assert 'source_url: "https://example.substack.com/p/test-post"' in result
    assert result.index('author: "Author"') < result.index("source_url:")

    # Legacy format is unchanged and never includes source_url
    legacy = ss.BaseSubstackScraper.combine_metadata_and_content(
        "Title",
        "Subtitle",
        "2024-01-01",
        "Author",
        "",
        "5",
        "Body",
        frontmatter_format="legacy",
        source_url="https://example.substack.com/p/test-post",
    )
    assert "source_url" not in legacy


# 10. get_credentials
def test_get_credentials_env_vars_take_precedence(monkeypatch):
    fake_config = types.ModuleType("config")
    fake_config.EMAIL = "file@example.com"
    fake_config.PASSWORD = "file-secret"
    monkeypatch.setitem(sys.modules, "config", fake_config)
    monkeypatch.setenv("SUBSTACK_EMAIL", "env@example.com")
    monkeypatch.setenv("SUBSTACK_PASSWORD", "env-secret")

    assert ss.get_credentials() == ("env@example.com", "env-secret")


def test_get_credentials_falls_back_to_config(monkeypatch):
    fake_config = types.ModuleType("config")
    fake_config.EMAIL = "file@example.com"
    fake_config.PASSWORD = "file-secret"
    monkeypatch.setitem(sys.modules, "config", fake_config)
    monkeypatch.delenv("SUBSTACK_EMAIL", raising=False)
    monkeypatch.delenv("SUBSTACK_PASSWORD", raising=False)

    assert ss.get_credentials() == ("file@example.com", "file-secret")


def test_get_credentials_empty_when_unconfigured(monkeypatch):
    # None in sys.modules makes `import config` raise ImportError,
    # simulating a missing config.py even if one exists locally
    monkeypatch.setitem(sys.modules, "config", None)
    monkeypatch.delenv("SUBSTACK_EMAIL", raising=False)
    monkeypatch.delenv("SUBSTACK_PASSWORD", raising=False)

    assert ss.get_credentials() == ("", "")


# 11. YouTube embeds (issue #25)
YOUTUBE_EMBED_HTML = (
    '<div class="available-content"><p>Intro</p>'
    '<div id="youtube2-9FDgRXPSv3U" data-attrs="{&quot;videoId&quot;:&quot;9FDgRXPSv3U&quot;,'
    '&quot;startTime&quot;:null,&quot;endTime&quot;:null}" data-component-name="Youtube2ToDOM" '
    'class="youtube-wrap"><div class="youtube-inner">'
    '<iframe src="https://www.youtube-nocookie.com/embed/9FDgRXPSv3U?rel=0" frameborder="0">'
    '</iframe></div></div><p>Outro</p></div>'
)


def test_youtube_embed_exported_as_linked_thumbnail():
    md = ss.BaseSubstackScraper.html_to_md(YOUTUBE_EMBED_HTML)

    assert (
        "[![YouTube video](https://img.youtube.com/vi/9FDgRXPSv3U/hqdefault.jpg)]"
        "(https://www.youtube.com/watch?v=9FDgRXPSv3U)" in md
    )
    assert "Intro" in md and "Outro" in md


def test_youtube_embed_with_malformed_attrs_is_skipped():
    html = (
        '<div class="youtube-wrap" data-attrs="not-json"><iframe src="x"></iframe></div>'
        "<p>Body</p>"
    )

    md = ss.BaseSubstackScraper.html_to_md(html)

    assert "Body" in md


def test_clean_linked_images_preserves_youtube_thumbnail_links():
    md = (
        "[![YouTube video](https://img.youtube.com/vi/abc/hqdefault.jpg)]"
        "(https://www.youtube.com/watch?v=abc)"
    )

    assert ss.clean_linked_images(md) == md


# ---------------------------------------------------------------------------
# Local assets
# ---------------------------------------------------------------------------


@patch("substack_scraper.requests.Session.get")
def test_youtube_thumbnails_with_same_name_do_not_collide(mock_get, tmp_path):
    mock_get.side_effect = lambda url, **kw: image_response(content=url.encode())
    md = (
        "[![YouTube video](https://img.youtube.com/vi/aaa/hqdefault.jpg)](https://www.youtube.com/watch?v=aaa)\n"
        "[![YouTube video](https://img.youtube.com/vi/bbb/hqdefault.jpg)](https://www.youtube.com/watch?v=bbb)\n"
    )

    result = ss.process_markdown_images(md, tmp_path, "post")

    first, second = image_links(result)
    assert first != second
    assert (tmp_path / first).read_bytes() == b"https://img.youtube.com/vi/aaa/hqdefault.jpg"
    assert (tmp_path / second).read_bytes() == b"https://img.youtube.com/vi/bbb/hqdefault.jpg"
    assert "(https://www.youtube.com/watch?v=aaa)" in result


@patch("substack_scraper.requests.Session.get")
def test_failed_image_download_keeps_remote_url(mock_get, tmp_path):
    mock_get.return_value = image_response(status=404)
    md = "![](https://substackcdn.com/image/fetch/w_1/https%3A%2F%2Fexample.com%2Fmissing.png)"

    assert ss.process_markdown_images(md, tmp_path, "post") == md


@patch("substack_scraper.requests.Session.get")
def test_html_page_served_with_200_is_not_saved_as_image(mock_get, tmp_path):
    mock_get.return_value = image_response(content=b"<html>login</html>", content_type="text/html")
    md = "![](https://substackcdn.com/image/fetch/w_1/https%3A%2F%2Fexample.com%2Fphoto.png)"

    assert ss.process_markdown_images(md, tmp_path, "post") == md
    assert not any(p.is_file() for p in tmp_path.rglob("*"))


@patch("substack_scraper.requests.Session.get")
def test_interrupted_download_leaves_no_file(mock_get, tmp_path):
    def broken_stream(chunk_size):
        yield b"partial"
        raise requests.exceptions.ChunkedEncodingError("connection reset")

    response = image_response()
    response.iter_content.side_effect = broken_stream
    mock_get.return_value = response
    md = "![](https://substackcdn.com/image/fetch/w_1/https%3A%2F%2Fexample.com%2Fphoto.png)"

    assert ss.process_markdown_images(md, tmp_path, "post") == md
    assert not any(p.is_file() for p in tmp_path.rglob("*"))


@patch("substack_scraper.requests.Session.get")
def test_cdn_copy_is_used_when_original_is_gone(mock_get, tmp_path, capsys):
    cdn_url = "https://substackcdn.com/image/fetch/w_1456/https%3A%2F%2Fbucket.s3.amazonaws.com%2Fgone.png"
    mock_get.side_effect = lambda url, **kw: (
        image_response(content=b"cdn") if url == cdn_url
        else image_response(content=b"<Error/>", content_type="application/xml", status=403)
    )

    link = image_links(ss.process_markdown_images(f"![]({cdn_url})", tmp_path, "post"))[0]

    assert [c.args[0] for c in mock_get.call_args_list] == ["https://bucket.s3.amazonaws.com/gone.png", cdn_url]
    assert (tmp_path / link).read_bytes() == b"cdn"
    assert "Error" not in capsys.readouterr().out


@patch("substack_scraper.requests.Session.get")
def test_error_is_reported_once_when_every_source_fails(mock_get, tmp_path, capsys):
    cdn_url = "https://substackcdn.com/image/fetch/w_1456/https%3A%2F%2Fbucket.s3.amazonaws.com%2Fgone.png"
    mock_get.return_value = image_response(status=404)

    ss.process_markdown_images(f"![]({cdn_url})", tmp_path, "post")

    assert capsys.readouterr().out.count("Error downloading") == 1


@patch("substack_scraper.requests.Session.get")
def test_plain_cdn_links_are_not_rewritten(mock_get, tmp_path):
    md = "[full report](https://substackcdn.com/image/fetch/w_1/https%3A%2F%2Fexample.com%2Freport.pdf)"

    assert ss.process_markdown_images(md, tmp_path, "post") == md
    mock_get.assert_not_called()


@patch("substack_scraper.requests.Session.get")
def test_second_run_is_idempotent(mock_get, tmp_path):
    mock_get.return_value = image_response()
    md = "![](https://example.com/photo.png)"

    once = ss.process_markdown_images(md, tmp_path, "post")
    mock_get.reset_mock()
    twice = ss.process_markdown_images(once, tmp_path, "post")

    assert twice == once
    mock_get.assert_not_called()


@patch("substack_scraper.requests.Session.get")
def test_existing_asset_is_reused_without_downloading(mock_get, tmp_path):
    mock_get.return_value = image_response()
    md = "![](https://example.com/photo.png)"
    ss.process_markdown_images(md, tmp_path, "post")
    mock_get.reset_mock()

    result = ss.process_markdown_images(md, tmp_path, "post")

    mock_get.assert_not_called()
    assert image_links(result)[0].startswith("assets/post/")


@patch("substack_scraper.requests.Session.get")
def test_extension_comes_from_content_type_when_url_has_none(mock_get, tmp_path):
    mock_get.return_value = image_response(content_type="image/png")
    md = "![](https://pbs.substack.com/media/abc)"

    link = image_links(ss.process_markdown_images(md, tmp_path, "post"))[0]

    assert link.endswith(".png") and (tmp_path / link).is_file()
    mock_get.reset_mock()
    assert image_links(ss.process_markdown_images(md, tmp_path, "post"))[0] == link
    mock_get.assert_not_called()


def test_count_images_ignores_local_images():
    md = "![](assets/post/a.png)\n![](https://example.com/b.png)"

    assert ss.count_images_in_markdown(md) == 1


def test_rebase_asset_links_for_html_directory(tmp_path):
    md_dir = tmp_path / "out" / "writer"
    html_dir = tmp_path / "html" / "writer"
    md = "![](assets/post/a.png)\n[Video](assets/post/v.mp4)\n[x](https://example.com/assets/y)"

    result = ss.rebase_asset_links(md, md_dir, html_dir)

    assert "![](../../out/writer/assets/post/a.png)" in result
    assert "[Video](../../out/writer/assets/post/v.mp4)" in result
    assert "[x](https://example.com/assets/y)" in result


NATIVE_VIDEO_HTML = (
    '<div class="available-content"><p>Intro</p>'
    '<div class="videoScrollTarget-SzB20Y" data-component-name="VideoEmbedPlayer" '
    'data-media-upload-id="aacc0dc8-2d29-473f" id="media-aacc0dc8-2d29-473f">'
    '<div aria-hidden="true" class="placeholder-gOjnGD" style="width:100%;height:400px" tabindex="-1">'
    '</div></div><p>Outro</p></div>'
)


def test_native_video_embed_exported_as_link():
    md = ss.BaseSubstackScraper.html_to_md(NATIVE_VIDEO_HTML, "https://example.substack.com/")

    assert "[Video](https://example.substack.com/api/v1/video/upload/aacc0dc8-2d29-473f/src)" in md
    assert "Intro" in md and "Outro" in md


def test_native_video_embed_with_malformed_id_is_skipped():
    html = '<div data-component-name="VideoEmbedPlayer" data-media-upload-id="../../x"></div><p>Body</p>'

    md = ss.BaseSubstackScraper.html_to_md(html, "https://example.substack.com/")

    assert "Body" in md and "Video" not in md


@patch("substack_scraper.requests.Session.get")
def test_videos_download_through_given_session_only(mock_get, tmp_path):
    session = Mock()
    session.get.return_value = image_response(content=b"mp4", content_type="video/mp4")
    url = "https://example.substack.com/api/v1/video/upload/abc-123/src"
    md = f"Intro\n\n[Video]({url})\n"

    result = ss.process_markdown_videos(md, tmp_path, "post", session)

    session.get.assert_called_once()
    assert session.get.call_args.args[0] == url
    mock_get.assert_not_called()
    assert "[Video](assets/post/abc-123.mp4)" in result
    assert (tmp_path / "assets" / "post" / "abc-123.mp4").read_bytes() == b"mp4"


def test_premium_download_session_scopes_cookies_to_their_domain():
    scraper = object.__new__(ss.PremiumSubstackScraper)
    scraper.driver = Mock()
    scraper.driver.get_cookies.return_value = [
        {"name": "substack.sid", "value": "secret", "domain": ".substack.com", "path": "/"},
        {"name": "no_domain", "value": "x"},
    ]

    session = scraper.get_download_session()

    substack = requests.Request("GET", "https://example.substack.com/api/v1/video/upload/a/src")
    mux = requests.Request("GET", "https://stream.mux.com/a/high.mp4")
    assert "substack.sid=secret" in session.prepare_request(substack).headers.get("Cookie", "")
    assert "Cookie" not in session.prepare_request(mux).headers
    assert "no_domain" not in session.cookies.keys()


def write_post(md_dir, stem, body):
    md_dir.mkdir(parents=True, exist_ok=True)
    (md_dir / f"{stem}.md").write_text(body, encoding="utf-8")


@patch("substack_scraper.requests.Session.get")
def test_update_existing_posts_localises_images_and_regenerates_html(mock_get, tmp_path):
    mock_get.return_value = image_response()
    md_dir = tmp_path / "books" / "writer"
    html_dir = tmp_path / "html" / "writer"
    write_post(md_dir, "post", "# Title\n\n![](https://example.com/a.png)\n\n[link](https://example.com)\n")

    ss.update_existing_posts(str(md_dir), str(html_dir), download_images=True, download_videos=False)

    md = (md_dir / "post.md").read_text(encoding="utf-8")
    link = image_links(md)[0]
    assert link.startswith("assets/post/") and (md_dir / link).is_file()
    assert "[link](https://example.com)" in md and md.startswith("# Title")
    html = (html_dir / "post.html").read_text(encoding="utf-8")
    assert f'src="../../books/writer/{link}"' in html


@patch("substack_scraper.requests.Session.get")
def test_update_existing_posts_second_run_changes_nothing(mock_get, tmp_path):
    mock_get.return_value = image_response()
    md_dir = tmp_path / "md" / "writer"
    html_dir = tmp_path / "html" / "writer"
    write_post(md_dir, "post", "![](https://example.com/a.png)\n")
    ss.update_existing_posts(str(md_dir), str(html_dir), download_images=True, download_videos=False)
    md_before = (md_dir / "post.md").read_text(encoding="utf-8")
    html_mtime = (html_dir / "post.html").stat().st_mtime_ns
    mock_get.reset_mock()

    ss.update_existing_posts(str(md_dir), str(html_dir), download_images=True, download_videos=False)

    mock_get.assert_not_called()
    assert (md_dir / "post.md").read_text(encoding="utf-8") == md_before
    assert (html_dir / "post.html").stat().st_mtime_ns == html_mtime


@patch("substack_scraper.requests.Session")
def test_update_existing_posts_downloads_preserved_video_links(mock_session_cls, tmp_path):
    session = mock_session_cls.return_value
    session.get.return_value = image_response(content=b"mp4", content_type="video/mp4")
    md_dir = tmp_path / "md" / "writer"
    html_dir = tmp_path / "html" / "writer"
    write_post(md_dir, "post", "[Video](https://example.substack.com/api/v1/video/upload/abc/src)\n")

    ss.update_existing_posts(str(md_dir), str(html_dir), download_images=False, download_videos=True)

    assert "[Video](assets/post/abc.mp4)" in (md_dir / "post.md").read_text(encoding="utf-8")


def test_parse_args_supports_videos_and_update_existing(monkeypatch):
    monkeypatch.setattr(
        sys, "argv",
        ["substack_scraper.py", "--url", "https://example.substack.com", "--videos", "--update-existing"],
    )

    args = ss.parse_args()

    assert args.videos is True
    assert args.update_existing is True


def test_main_update_existing_runs_without_building_a_scraper(monkeypatch, tmp_path):
    (tmp_path / "example").mkdir()
    monkeypatch.setattr(
        sys, "argv",
        ["substack_scraper.py", "--url", "https://example.substack.com", "--directory", str(tmp_path),
         "--html-directory", str(tmp_path / "html"), "--images", "--update-existing"],
    )
    with patch("substack_scraper.update_existing_posts") as update, \
            patch("substack_scraper.SubstackScraper") as free, \
            patch("substack_scraper.PremiumSubstackScraper") as premium:
        ss.main()

    update.assert_called_once_with(
        os.path.join(str(tmp_path), "example"), os.path.join(str(tmp_path / "html"), "example"), True, False, 8
    )
    free.assert_not_called()
    premium.assert_not_called()


@pytest.mark.parametrize("extra", [[], ["--premium", "--images"], ["--images", "--number", "3"]])
def test_main_update_existing_rejects_unusable_arguments(monkeypatch, tmp_path, extra):
    (tmp_path / "example").mkdir()
    monkeypatch.setattr(
        sys, "argv",
        ["substack_scraper.py", "--url", "https://example.substack.com", "--directory", str(tmp_path),
         "--update-existing", *extra],
    )

    with patch("substack_scraper.update_existing_posts") as update, pytest.raises(SystemExit):
        ss.main()
    update.assert_not_called()


def test_main_update_existing_requires_saved_posts(monkeypatch, tmp_path):
    monkeypatch.setattr(
        sys, "argv",
        ["substack_scraper.py", "--url", "https://example.substack.com", "--directory", str(tmp_path),
         "--images", "--update-existing"],
    )

    with patch("substack_scraper.update_existing_posts") as update, pytest.raises(SystemExit):
        ss.main()
    update.assert_not_called()


# ---------------------------------------------------------------------------
# Self-contained blog folder
# ---------------------------------------------------------------------------


def test_main_defaults_html_directory_to_markdown_directory(monkeypatch, tmp_path):
    monkeypatch.setattr(
        sys, "argv", ["substack_scraper.py", "--url", "https://example.substack.com", "--directory", str(tmp_path)]
    )
    with patch("substack_scraper.SubstackScraper") as free:
        ss.main()

    assert free.call_args.kwargs["html_save_dir"] == str(tmp_path)


def test_main_update_existing_writes_html_beside_markdown_by_default(monkeypatch, tmp_path):
    (tmp_path / "example").mkdir()
    monkeypatch.setattr(
        sys, "argv",
        ["substack_scraper.py", "--url", "https://example.substack.com", "--directory", str(tmp_path),
         "--images", "--update-existing"],
    )
    with patch("substack_scraper.update_existing_posts") as update:
        ss.main()

    md_dir = os.path.join(str(tmp_path), "example")
    update.assert_called_once_with(md_dir, md_dir, True, False, 8)


def test_post_page_links_the_stylesheet_in_the_blog_folder(tmp_path):
    page = tmp_path / "writer" / "post.html"
    page.parent.mkdir()

    ss.BaseSubstackScraper.save_to_html_file(str(page), "<p>Hi</p>")

    assert 'href="../assets/css/essay-styles.css"' in page.read_text(encoding="utf-8")


def test_generate_html_file_writes_a_self_contained_index(tmp_path):
    (tmp_path / "data").mkdir()
    entry = {"title": "Post", "file_link": "blog/post.md", "html_link": "blog/post.html"}
    (tmp_path / "data" / "blog.json").write_text(json.dumps([entry]), encoding="utf-8")

    ss.generate_html_file("blog", str(tmp_path))

    index = (tmp_path / "blog.html").read_text(encoding="utf-8")
    assert '"html_link": "blog/post.html"' in index
    assert 'href="assets/css/style.css"' in index
    assert 'src="assets/js/populate-essays.js"' in index
    for viewer_file in ("assets/css/style.css", "assets/css/essay-styles.css", "assets/js/populate-essays.js"):
        assert (tmp_path / viewer_file).is_file()


def test_viewer_uses_links_relative_to_the_index_page():
    js = (Path(ss.__file__).parent / "assets" / "js" / "populate-essays.js").read_text(encoding="utf-8")

    assert 'href="${showHTML ? essay.html_link : essay.file_link}"' in js


def test_legacy_metadata_is_migrated_for_posts_in_this_folder(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    legacy = [
        {"title": "Kept", "file_link": "/old/place/blog/kept.md", "html_link": "substack_html_pages/blog/kept.html"},
        {"title": "Other publication", "file_link": "/elsewhere/blog/other.md", "html_link": "x/other.html"},
        {"title": "Kept again", "file_link": "/old/place/blog/kept.md", "html_link": "x/kept.html"},
    ]
    (tmp_path / "data" / "blog.json").write_text(json.dumps(legacy), encoding="utf-8")
    root = tmp_path / "books"
    (root / "blog").mkdir(parents=True)
    (root / "blog" / "kept.md").write_text("# Kept", encoding="utf-8")

    entries = ss.load_essays_data(str(root), "blog", str(root / "blog"))

    assert entries == [{"title": "Kept", "file_link": "blog/kept.md", "html_link": "blog/kept.html"}]


def test_metadata_in_the_blog_folder_wins_over_legacy_file(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "blog.json").write_text(json.dumps([{"title": "Legacy"}]), encoding="utf-8")
    root = tmp_path / "books"
    (root / "data").mkdir(parents=True)
    (root / "data" / "blog.json").write_text(json.dumps([{"title": "Current"}]), encoding="utf-8")

    assert ss.load_essays_data(str(root), "blog", str(root / "blog")) == [{"title": "Current"}]


@patch("substack_scraper.requests.Session.get")
def test_update_existing_posts_builds_the_index_from_legacy_metadata(mock_get, monkeypatch, tmp_path):
    mock_get.return_value = image_response()
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    legacy = [{"title": "Post", "file_link": "/old/blog/post.md", "html_link": "substack_html_pages/blog/post.html"}]
    (tmp_path / "data" / "blog.json").write_text(json.dumps(legacy), encoding="utf-8")
    md_dir = tmp_path / "books" / "blog"
    write_post(md_dir, "post", "![](https://example.com/a.png)\n")

    ss.update_existing_posts(str(md_dir), str(md_dir), download_images=True, download_videos=False)

    root = tmp_path / "books"
    assert (md_dir / "post.html").is_file()
    assert json.loads((root / "data" / "blog.json").read_text(encoding="utf-8"))[0]["html_link"] == "blog/post.html"
    assert '"html_link": "blog/post.html"' in (root / "blog.html").read_text(encoding="utf-8")
    assert (root / "assets" / "css" / "essay-styles.css").is_file()


# ---------------------------------------------------------------------------
# Parallel downloads
# ---------------------------------------------------------------------------


@patch("substack_scraper.requests.Session.get")
def test_images_in_a_post_download_in_parallel(mock_get, tmp_path):
    both_in_flight = threading.Barrier(2, timeout=5)

    def get(url, **kw):
        both_in_flight.wait()
        return image_response(content=url.encode())

    mock_get.side_effect = get
    md = "![](https://example.com/a.png)\n![](https://example.com/b.png)"

    with ThreadPoolExecutor(2) as pool:
        result = ss.process_markdown_images(md, tmp_path, "post", executor=pool)

    links = image_links(result)
    assert len(links) == 2 and all(link.startswith("assets/post/") for link in links)


@patch("substack_scraper.requests.Session.get")
def test_repeated_image_is_downloaded_once(mock_get, tmp_path):
    mock_get.return_value = image_response()
    cdn = "https://substackcdn.com/image/fetch/w_{}/https%3A%2F%2Fexample.com%2Fsame.png"
    md = f"![]({cdn.format(1456)})\n![]({cdn.format(728)})\n![]({cdn.format(1456)})"

    with ThreadPoolExecutor(4) as pool:
        result = ss.process_markdown_images(md, tmp_path, "post", executor=pool)

    assert mock_get.call_count == 1
    links = image_links(result)
    assert len(links) == 3 and len(set(links)) == 1 and links[0].startswith("assets/post/")


def test_count_images_counts_each_image_once():
    assert ss.count_images_in_markdown("![](https://example.com/a.png)\n![](https://example.com/a.png)") == 1


def test_image_downloads_reuse_one_cookieless_session_per_thread(tmp_path):
    with patch.object(requests.Session, "get", autospec=True) as mock_get:
        mock_get.return_value = image_response()
        ss.process_markdown_images("![](https://example.com/a.png)", tmp_path, "one")
        ss.process_markdown_images("![](https://example.com/b.png)", tmp_path, "two")

    sessions = {id(call.args[0]) for call in mock_get.call_args_list}
    assert mock_get.call_count == 2 and len(sessions) == 1
    assert len(mock_get.call_args.args[0].cookies) == 0


@patch("substack_scraper.requests.Session.get")
def test_update_existing_posts_processes_posts_in_parallel(mock_get, tmp_path):
    both_in_flight = threading.Barrier(2, timeout=5)

    def get(url, **kw):
        both_in_flight.wait()
        return image_response()

    mock_get.side_effect = get
    md_dir = tmp_path / "md" / "writer"
    write_post(md_dir, "one", "![](https://example.com/1.png)\n")
    write_post(md_dir, "two", "![](https://example.com/2.png)\n")

    ss.update_existing_posts(str(md_dir), str(md_dir), True, False, workers=2)

    for stem in ("one", "two"):
        assert "](assets/" in (md_dir / f"{stem}.md").read_text(encoding="utf-8")


def test_parse_args_workers_defaults_to_eight(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["substack_scraper.py", "--url", "https://example.substack.com"])

    assert ss.parse_args().workers == 8


def test_main_passes_workers_to_the_scraper(monkeypatch, tmp_path):
    monkeypatch.setattr(
        sys, "argv",
        ["substack_scraper.py", "--url", "https://example.substack.com", "--directory", str(tmp_path),
         "--images", "--workers", "3"],
    )
    with patch("substack_scraper.SubstackScraper") as free:
        ss.main()

    assert free.call_args.kwargs["download_workers"] == 3


def test_main_rejects_fewer_than_one_worker(monkeypatch, tmp_path):
    monkeypatch.setattr(
        sys, "argv",
        ["substack_scraper.py", "--url", "https://example.substack.com", "--directory", str(tmp_path),
         "--images", "--workers", "0"],
    )

    with patch("substack_scraper.SubstackScraper") as free, pytest.raises(SystemExit):
        ss.main()
    free.assert_not_called()


# ---------------------------------------------------------------------------
# Retries
# ---------------------------------------------------------------------------


def assert_retries_transient_failures(session):
    retry = session.get_adapter("https://substackcdn.com/image/fetch/x").max_retries
    assert retry.connect >= 3 and retry.read >= 3
    assert {429, 500, 502, 503, 504} <= set(retry.status_forcelist)
    assert 403 not in retry.status_forcelist and 404 not in retry.status_forcelist
    assert retry.backoff_factor > 0


def test_image_session_retries_dropped_connections_and_rate_limits():
    sessions = []
    worker = threading.Thread(target=lambda: sessions.append(ss.thread_session()))
    worker.start()
    worker.join()

    assert_retries_transient_failures(sessions[0])


def test_video_download_sessions_retry_transient_failures():
    scraper = object.__new__(ss.PremiumSubstackScraper)
    scraper.driver = Mock()
    scraper.driver.get_cookies.return_value = []

    assert_retries_transient_failures(scraper.get_download_session())
    assert_retries_transient_failures(ss.BaseSubstackScraper.get_download_session(scraper))
