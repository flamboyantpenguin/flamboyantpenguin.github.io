#!/usr/bin/env python3

import os
import re
import shutil
import tempfile
from argparse import ArgumentParser
from pathlib import Path

import minify_html
import rcssmin
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont

IGNORABLE_NAMES = {
    ".git",
    ".github",
    ".env",
    ".env.local",
    ".gitignore",
    ".DS_Store",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
}

IGNORABLE_EXTENSIONS = {
    ".md",
    ".bak",
    ".tmp",
}

FONT_EXTENSIONS = {".ttf", ".otf", ".woff", ".woff2"}
SCAN_EXTENSIONS = {".html", ".css", ".js"}

OUTPUT = "build"

# Matches Hiragana, Katakana, Kanji, CJK Punctuation, Fullwidth forms, and Emojis
JP_AND_EMOJI_PATTERN = re.compile(
    r"["
    r"\u3000-\u303F"  # CJK Symbols and Punctuation
    r"\u3040-\u309F"  # Hiragana
    r"\u30A0-\u30FF"  # Katakana
    r"\u31F0-\u31FF"  # Katakana Phonetic Extensions
    r"\u4E00-\u9FFF"  # CJK Unified Ideographs (Kanji)
    r"\u3400-\u4DBF"  # CJK Extension A
    r"\uFF00-\uFFEF"  # Halfwidth and Fullwidth Forms
    r"\U0001F300-\U0001F5FF"  # Misc Symbols and Pictographs
    r"\U0001F600-\U0001F64F"  # Emoticons
    r"\U0001F680-\U0001F6FF"  # Transport and Map Symbols
    r"\U0001F700-\U0001F77F"  # Alchemical Symbols
    r"\U0001F780-\U0001F7FF"  # Geometric Shapes Extended
    r"\U0001F800-\U0001F8FF"  # Supplemental Arrows-C
    r"\U0001F900-\U0001F9FF"  # Supplemental Symbols and Pictographs
    r"\U0001FA00-\U0001FA6F"  # Chess Symbols
    r"\U0001FA70-\U0001FAFF"  # Symbols and Pictographs Extended-A
    r"\u2600-\u26FF"  # Misc Symbols
    r"\u2700-\u27BF"  # Dingbats
    r"\uFE0F"  # Emoji Variation Selector
    r"\u200D"  # Zero Width Joiner (for compound emojis)
    r"]"
)


def should_ignore(path: Path, src_path: Path) -> bool:
    try:
        relative = path.relative_to(src_path)
        for part in relative.parts:
            if part in IGNORABLE_NAMES:
                return True
    except ValueError:
        pass

    return path.is_file() and path.suffix.lower() in IGNORABLE_EXTENSIONS


def collect_used_characters(src_path: Path) -> str:
    """
    Scans HTML, CSS, and JS files to extract all used Japanese characters and emojis,
    plus standard ASCII characters so Latin text doesn't break.
    """
    # Keep standard printable ASCII + whitespace
    used_chars = {chr(i) for i in range(32, 127)}
    jp_emoji_found = set()

    for root, dirs, files in os.walk(src_path):
        dirs[:] = [d for d in dirs if d not in IGNORABLE_NAMES]
        for file in files:
            file_path = Path(root) / file
            if should_ignore(file_path, src_path):
                continue

            if file_path.suffix.lower() in SCAN_EXTENSIONS:
                try:
                    content = file_path.read_text(encoding="utf-8", errors="ignore")
                    matches = JP_AND_EMOJI_PATTERN.findall(content)
                    jp_emoji_found.update(matches)
                except OSError as e:
                    print(f"Warning: Could not read {file_path} for glyph scan: {e}")

    print(f"Found {len(jp_emoji_found)} unique JP/Emoji characters in project.")
    used_chars.update(jp_emoji_found)
    return "".join(used_chars)


def subset_and_convert_font(src_font: Path, dest_woff2: Path, allowed_text: str):
    """
    Subsets a font to only include `allowed_text` and saves it as a WOFF2 file.
    """
    font = TTFont(str(src_font))

    options = Options()
    options.flavor = "woff2"
    options.layout_features = ["*"]  # Keep kerning, ligatures, and emoji ZWJ sequences
    options.desubroutinize = True

    subsetter = Subsetter(options=options)
    subsetter.populate(text=allowed_text)
    subsetter.subset(font)

    font.save(str(dest_woff2))
    font.close()


def rewrite_font_extensions(content: str) -> str:
    """
    Updates .ttf, .otf, and .woff references in HTML/CSS to .woff2
    """
    return re.sub(
        r"\.(ttf|otf|woff)(?=[\"'\)\?\s#])", ".woff2", content, flags=re.IGNORECASE
    )


def minify_project_directory(source_dir, output_dir):
    src_path = Path(source_dir).resolve()
    out_path = Path(output_dir).resolve()

    if not src_path.exists():
        print(f"Error: Source directory '{src_path}' does not exist.")
        return

    # Pass 1: Scan project for all used Japanese characters and Emojis
    allowed_chars = collect_used_characters(src_path)

    html_count = 0
    css_count = 0
    font_count = 0
    asset_count = 0
    ignored_count = 0

    # Pass 2: Process, subset, minify, and copy
    for root, dirs, files in os.walk(src_path):
        dirs[:] = [d for d in dirs if d not in IGNORABLE_NAMES]

        for file in files:
            current_file_path = Path(root) / file
            relative_path = current_file_path.relative_to(src_path)
            destination_path = out_path / relative_path

            if should_ignore(current_file_path, src_path):
                ignored_count += 1
                continue

            destination_path.parent.mkdir(parents=True, exist_ok=True)
            ext = current_file_path.suffix.lower()

            if ext in FONT_EXTENSIONS:
                woff2_dest = destination_path.with_suffix(".woff2")
                try:
                    subset_and_convert_font(
                        current_file_path, woff2_dest, allowed_chars
                    )
                    orig_kb = current_file_path.stat().st_size / 1024
                    new_kb = woff2_dest.stat().st_size / 1024
                    print(
                        f"Subsetted Font: {relative_path} -> {woff2_dest.name} ({orig_kb:.1f}KB -> {new_kb:.1f}KB)"
                    )
                    font_count += 1
                except Exception as e:
                    print(f"Font subset failed for {relative_path}, copying raw: {e}")
                    shutil.copy2(current_file_path, destination_path)
                    asset_count += 1

            elif ext == ".html":
                try:
                    original_html = current_file_path.read_text(encoding="utf-8")
                    updated_html = rewrite_font_extensions(original_html)

                    minified_html = minify_html.minify(
                        updated_html,
                        minify_js=True,
                        minify_css=True,
                        remove_processing_instructions=True,
                    )

                    destination_path.write_text(minified_html, encoding="utf-8")
                    print(f"Minified HTML: {relative_path}")
                    html_count += 1
                except SyntaxError as e:
                    print(f"HTML Syntax error. Copying raw: {relative_path} ({e})")
                    shutil.copy2(current_file_path, destination_path)
                    asset_count += 1
                except OSError as e:
                    print(f"I/O error processing HTML {relative_path}: {e}")

            elif ext == ".css":
                try:
                    original_css = current_file_path.read_text(encoding="utf-8")
                    updated_css = rewrite_font_extensions(original_css)
                    minified_css = rcssmin.cssmin(updated_css)

                    destination_path.write_text(minified_css, encoding="utf-8")
                    print(f"Minified CSS:  {relative_path}")
                    css_count += 1
                except OSError as e:
                    print(f"I/O error processing CSS {relative_path}: {e}")

            else:
                try:
                    shutil.copy2(current_file_path, destination_path)
                    asset_count += 1
                except OSError as e:
                    print(f"Failed to copy asset {relative_path}: {e}")

    print(
        f"\nTask complete! Successfully processed into '{out_path}':\n"
        f" - {html_count} HTML file(s) minified\n"
        f" - {css_count} CSS file(s) minified\n"
        f" - {font_count} Font file(s) subsetted to WOFF2\n"
        f" - {asset_count} Asset file(s) copied\n"
        f" - {ignored_count} Blacklisted item(s) skipped securely"
    )


if __name__ == "__main__":
    parser = ArgumentParser(
        description="An ultra-fast project builder that subsets JP/Emoji fonts to WOFF2 and minifies HTML/CSS."
    )
    parser.add_argument("source", help="Path to raw source files")

    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp_dir:
        minify_project_directory(args.source, temp_dir)
        shutil.make_archive(OUTPUT, "gztar", temp_dir)
        print(f"Created {OUTPUT}.tar.gz")
