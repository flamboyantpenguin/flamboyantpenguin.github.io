#!/bin/python

import os
import shutil
import tempfile
from argparse import ArgumentParser
from pathlib import Path

import minify_html
import rcssmin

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
    ".txt",
    ".bak",
    ".tmp",
}

OUTPUT = "build"


def should_ignore(path: Path, src_path: Path) -> bool:
    """
    Checks if a path or any of its parent folders match the blacklist rules.
    """
    try:
        relative = path.relative_to(src_path)
        for part in relative.parts:
            if part in IGNORABLE_NAMES:
                return True
    except ValueError:
        pass

    return path.is_file() and path.suffix.lower() in IGNORABLE_EXTENSIONS


def minify_project_directory(source_dir, output_dir):
    """
    Recursively processes source_dir:
    - Skips blacklisted files and directories
    - Minifies .html files using minify-html
    - Minifies .css files using rcssmin
    - Copies all other safe assets to output_dir
    """
    src_path = Path(source_dir).resolve()
    out_path = Path(output_dir).resolve()

    if not src_path.exists():
        print(f"Error: Source directory '{src_path}' does not exist.")
        return

    html_count = 0
    css_count = 0
    asset_count = 0
    ignored_count = 0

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

            if file.endswith(".html"):
                try:
                    with open(current_file_path, "r", encoding="utf-8") as f:
                        original_html = f.read()

                    minified_html = minify_html.minify(
                        original_html,
                        minify_js=True,
                        minify_css=True,
                        remove_processing_instructions=True,
                    )

                    with open(destination_path, "w", encoding="utf-8") as f:
                        f.write(minified_html)

                    print(f"Minified HTML: {relative_path}")
                    html_count += 1
                except SyntaxError as e:
                    print(f"HTML Syntax error. Copying raw: {relative_path} ({e})")
                    try:
                        shutil.copy2(current_file_path, destination_path)
                        asset_count += 1
                    except OSError as err:
                        print(f"Failed to copy unminified HTML {relative_path}: {err}")
                except OSError as e:
                    print(f"I/O error processing HTML {relative_path}: {e}")

            elif file.endswith(".css"):
                try:
                    with open(current_file_path, "r", encoding="utf-8") as f:
                        original_css = f.read()

                    minified_css = rcssmin.cssmin(original_css)

                    with open(destination_path, "w", encoding="utf-8") as f:
                        f.write(minified_css)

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
        f" - {asset_count} Asset file(s) copied\n"
        f" - {ignored_count} Blacklisted item(s) skipped securely"
    )


if __name__ == "__main__":
    parser = ArgumentParser(
        description="An ultra-fast project builder that minifies HTML/CSS and filters out sensitive assets."
    )
    parser.add_argument("source", help="Path to raw source files")

    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp_dir:
        minify_project_directory(args.source, temp_dir)
        shutil.make_archive(OUTPUT, "gztar", temp_dir)
        print(f"Created {OUTPUT}.tar.gz")
