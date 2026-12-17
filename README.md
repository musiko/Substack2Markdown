# Substack2Markdown

Substack2Markdown is a Python tool for downloading free and premium Substack posts and saving them as both Markdown and 
HTML files, and includes a simple HTML interface to browse and sort through the posts. It will save paid for content as 
long as you're subscribed to that substack. 

🆕 @Firevvork has built a web version of this tool at [Substack Reader](https://www.substacktools.com/reader) - no 
installation required! (Works for free Substacks only.)


![Substack2Markdown Interface](./assets/images/screenshot.png)

Once you run the script, it will create a folder named after the substack in `/substack_md_files` (or the folder given
with `--directory`), and then begin to scrape the substack URL, converting the blog posts into markdown and HTML files.
Once all the posts have been saved, it will generate an HTML page that allows you to browse the posts. Everything for a
substack stays in one folder, which you can move as a whole:

```
substack_md_files/
├── <writer>.html        # browse and sort the posts
├── assets/              # styles and script for the browse page
├── data/<writer>.json   # post metadata behind the browse page
└── <writer>/
    ├── <post>.md
    ├── <post>.html
    └── assets/<post>/   # images and videos, with --images and --videos
```

To put the HTML pages somewhere else, pass `--html-directory`.

You can either hardcode the substack URL and the number of posts you'd like to save into the top of the file, or 
specify them as command line arguments.

## Features

- Converts Substack posts into Markdown files.
- Generates an HTML file to browse Markdown files.
- Supports free and premium content (with subscription).
- Supports scraping a single post URL directly (for example, `/p/my-post`).
- Can download images locally with `--images`, and Substack-hosted videos with `--videos`.
- Can add local assets to posts you have already saved with `--update-existing`.
- The HTML interface allows sorting essays by date or likes.

## Installation

Clone the repo and install the dependencies:

```bash
git clone https://github.com/yourusername/substack_scraper.git
cd substack_scraper

# # Optinally create a virtual environment
# python -m venv venv
# # Activate the virtual environment
# .\venv\Scripts\activate  # Windows
# source venv/bin/activate  # Linux

pip install -r requirements.txt
```

For the premium scraper, set your Substack email and password with the `SUBSTACK_EMAIL` and `SUBSTACK_PASSWORD` environment variables:

```bash
export SUBSTACK_EMAIL="your-email@domain.com"
export SUBSTACK_PASSWORD="your-password"
```

Alternatively, create a file named `config.py` in the root of the project containing exactly these two lines (with your own details filled in):

```python
EMAIL = "your-email@domain.com"
PASSWORD = "your-password"
```

`config.py` is gitignored, so your credentials will never be committed. The environment variables take precedence over `config.py` if both are set.

You'll also need Microsoft Edge installed for the Selenium webdriver.

## Usage

Specify the Substack URL and the directory to save the posts to:

You can hardcode your desired Substack URL and the number of posts you'd like to save into the top of the file and run:
```bash
python substack_scraper.py
```

For free Substack sites:

```bash
python substack_scraper.py --url https://example.substack.com --directory /path/to/save/posts
```

For premium Substack sites:

```bash
python substack_scraper.py --url https://example.substack.com --directory /path/to/save/posts --premium
```

To scrape a single post directly:

```bash
python substack_scraper.py --url https://example.substack.com/p/my-post
```

To download images locally and rewrite markdown image links:

```bash
python substack_scraper.py --url https://example.substack.com --images
```

Images are saved next to the markdown, in `<directory>/<writer>/assets/<post>/`, so the output folder can be moved as a whole. An image that fails to download keeps its remote link. Eight images are downloaded at a time; change this with `--workers`, for example `--workers 4` if Substack starts refusing requests.

To also download Substack-hosted videos as MP4 files (these can be hundreds of MB each):

```bash
python substack_scraper.py --url https://example.substack.com --images --videos
```

Without `--videos`, each Substack-hosted video still appears in the markdown as a `[Video](...)` link. YouTube embeds stay as a thumbnail linking to YouTube; `--images` saves the thumbnail locally.

Posts that are already saved are skipped on later runs. To download the assets for them without scraping again, add `--update-existing` and use the same `--url` and `--directory` as before:

```bash
python substack_scraper.py --url https://example.substack.com --directory /path/to/save/posts --images --update-existing
```

This rewrites the links in the saved markdown, writes each post's HTML page next to it and rebuilds the browse page. Post metadata saved by older versions in the project's `data/<writer>.json` is copied into the folder. It cannot recover videos in posts saved before video links were added; delete those `.md` files and scrape them again.

To scrape a specific number of posts:

```bash
python substack_scraper.py --url https://example.substack.com --directory /path/to/save/posts --number 5
```

To emit YAML frontmatter (title/subtitle/date/author/image) suitable for MDX sites
instead of the default `# title` / `**Likes:** N` header:

```bash
python substack_scraper.py --url https://example.substack.com --frontmatter mdx
```

### Online Version

For a hassle-free experience without any local setup:

1. Visit [Substack Reader](https://www.substacktools.com/reader)
2. Enter the Substack URL you want to read or export
3. Click "Go" to instantly view the content or "Export" to download Markdown files

This online version provides a user-friendly web interface for reading and exporting free Substack articles, with no installation required. However, please note that the online version currently does not support exporting premium content. For full functionality, including premium content export, please use the local script as described above. Built by @Firevvork. 

## Viewing Markdown Files in Browser

To read the Markdown files in your browser, install the [Markdown Viewer](https://chromewebstore.google.com/detail/markdown-viewer/ckkdlimhmcjmikdlpkmbgfkaikojcbjk)
browser extension. But note, we also save the files as HTML for easy viewing, 
just set the toggle to HTML on the author homepage. 

Or you can use our [Substack Reader](https://www.substacktools.com/reader) online tool, which allows you to read and export free Substack articles directly in your browser. (Note: Premium content export is currently only available in the local script version)
