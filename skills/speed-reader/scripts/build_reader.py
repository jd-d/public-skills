#!/usr/bin/env python3
"""Build a standalone RSVP reader document or a directly embeddable widget."""
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--title", default="Speed reader")
    parser.add_argument("--source", default="")
    parser.add_argument("--wpm", type=int, default=300)
    parser.add_argument("--theme", choices=["auto", "paper", "sepia", "gray", "blue", "night", "amber", "black"], default="auto")
    parser.add_argument("--font", choices=["serif", "palatino", "baskerville", "sans", "arial", "mono"], default="serif")
    parser.add_argument("--size", type=int, default=44)
    parser.add_argument("--format", choices=["widget", "html"], default="widget")
    args = parser.parse_args()
    if not 100 <= args.wpm <= 1000:
        parser.error("--wpm must be between 100 and 1000")
    if not 25 <= args.size <= 72:
        parser.error("--size must be between 25 and 72")
    text = args.input.read_text(encoding="utf-8-sig").strip()
    if not text:
        parser.error("Input text is empty")
    if args.output.resolve() == args.input.resolve():
        parser.error("Input and output must be different files")
    payload = json.dumps(
        {"title": args.title, "source": args.source, "text": text,
         "wpm": args.wpm, "theme": args.theme, "font": args.font, "size": args.size},
        ensure_ascii=True, separators=(",", ":")
    ).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    template = (Path(__file__).resolve().parents[1] / "assets" / "reader.html").read_text(encoding="utf-8")
    marker = "__READER_PAYLOAD__"
    if template.count(marker) != 1:
        raise RuntimeError("Invalid reader template")
    fragment = template.replace(marker, payload)
    if args.format == "html":
        fragment = ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
                    '<meta name="viewport" content="width=device-width,initial-scale=1">'
                    '<meta name="color-scheme" content="light dark"><title>Speed reader</title>'
                    '<style>body{margin:0;padding:16px;background:#edf2f4}@media(prefers-color-scheme:dark){body{background:#121c22}}</style></head>'
                    '<body>' + fragment + '</body></html>')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(fragment, encoding="utf-8")
    print(f"Generated {args.output} ({len(text.split())} words, {args.format})")


if __name__ == "__main__":
    main()
