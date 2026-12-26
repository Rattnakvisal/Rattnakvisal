"""Check profile README, HTML safety, SVG hygiene, and local assets using Python stdlib."""

from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
import re
import struct
import sys
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET
import zlib

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
MAX_TOTAL_BYTES = 2_000_000

ALLOWED_HTML_TAGS = {
    "a", "br", "code", "details", "div", "em", "h1", "h2", "h3", "h4",
    "img", "kbd", "li", "ol", "p", "picture", "pre", "source", "strong",
    "sub", "summary", "sup", "table", "tbody", "td", "th", "thead", "tr", "ul",
}
FORBIDDEN_SVG_TAGS = {"script", "foreignobject", "iframe", "object", "embed", "audio", "video"}


class ReadmeHTMLChecker(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[str] = []
        self.anchors: set[str] = set()
        self.links: list[str] = []
        self.images: list[tuple[str, str]] = []
        self.errors: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        low = tag.lower()
        if low not in ALLOWED_HTML_TAGS:
            self.errors.append(f"Disallowed HTML tag: <{low}>")
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        for key in attr_map:
            if key.startswith("on"):
                self.errors.append(f"Disallowed event handler attribute '{key}' on <{low}>")
        if attr_map.get("id"):
            self.anchors.add(attr_map["id"])
        if low == "a" and "href" in attr_map:
            self.links.append(attr_map["href"])
        if low == "img":
            self.images.append((attr_map.get("alt", ""), attr_map.get("src", "")))
        if low == "source" and "srcset" in attr_map:
            src = attr_map["srcset"].split(",")[0].strip().split(" ")[0]
            self.images.append(("source", src))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)


def check_svg(file: Path, rel: str, errors: list[str]) -> None:
    raw = file.read_text(encoding="utf-8")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        errors.append(f"Invalid SVG XML ({rel}): {exc}")
        return
    tag_name = root.tag.split("}")[-1].lower()
    if tag_name != "svg":
        errors.append(f"Root tag is not <svg>: {rel}")
        return
    if "viewBox" not in root.attrib:
        errors.append(f"Missing viewBox on SVG: {rel}")

    has_title = False
    is_decorative = root.attrib.get("aria-hidden") == "true" or root.attrib.get("role") == "presentation"
    for elem in root.iter():
        local = elem.tag.split("}")[-1].lower()
        if local in FORBIDDEN_SVG_TAGS:
            errors.append(f"Forbidden SVG element <{local}> in {rel}")
        if local == "title" and (elem.text or "").strip():
            has_title = True
        for attr_name, attr_val in elem.attrib.items():
            aname = attr_name.split("}")[-1].lower()
            if aname.startswith("on"):
                errors.append(f"Forbidden event attribute '{aname}' in {rel}")
            if aname in {"href", "src"} and re.match(r"^(https?:|javascript:|data:)", attr_val.strip(), re.I):
                errors.append(f"External/scripted ref '{attr_val}' in {rel}")
    if re.search(r"@import\s+url\(|javascript:", raw, re.I):
        errors.append(f"External @import or javascript: in {rel}")
    if not has_title and not is_decorative and not root.attrib.get("aria-label"):
        errors.append(f"SVG lacks <title> or aria-label for accessibility: {rel}")


def check_png(data: bytes, rel: str, errors: list[str]) -> None:
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        errors.append(f"Invalid PNG header: {rel}")
        return
    offset, ended = 8, False
    try:
        while offset < len(data):
            length = struct.unpack_from(">I", data, offset)[0]
            kind = data[offset + 4:offset + 8]
            chunk = data[offset + 8:offset + 8 + length]
            checksum = struct.unpack_from(">I", data, offset + 8 + length)[0]
            if zlib.crc32(kind + chunk) & 0xFFFFFFFF != checksum:
                raise ValueError("chunk checksum mismatch")
            offset += length + 12
            if kind == b"IEND":
                ended = True
                break
        if not ended or offset != len(data):
            raise ValueError("incomplete PNG")
    except (ValueError, struct.error) as exc:
        errors.append(f"Invalid PNG {rel}: {exc}")


def main() -> int:
    text = README.read_text(encoding="utf-8")
    errors: list[str] = []
    if not text.strip():
        errors.append("README.md is empty")

    # Parse HTML inside README (skip fenced code blocks to avoid false positives).
    stripped_fences = re.sub(r"```.*?```", "", text, flags=re.S)
    parser = ReadmeHTMLChecker()
    parser.feed(stripped_fences)
    errors.extend(parser.errors)

    md_links = re.findall(r"(?<!!)\[[^\]]*\]\(([^\s)]+)\)", stripped_fences)
    md_images = re.findall(r"!\[([^\]]*)\]\(([^\s)]+)\)", stripped_fences)

    all_links = set(parser.links) | set(md_links)
    all_images = list(parser.images) + list(md_images)

    referenced_files: set[Path] = set()

    # Validate unique references, including internal Quick-Jump anchors.
    for target in sorted(all_links):
        if target.startswith("#"):
            anchor_id = target[1:]
            if anchor_id and anchor_id not in parser.anchors:
                errors.append(f"Missing anchor target for internal link: {target}")
            continue
        url = urlsplit(target)
        if url.scheme:
            if url.scheme not in {"https", "mailto"}:
                errors.append(f"Unsupported link scheme: {target}")
            continue
        if not url.path:
            continue
        file = (ROOT / unquote(url.path)).resolve()
        if not file.is_relative_to(ROOT) or not file.is_file():
            errors.append(f"Missing or invalid local link target: {target}")
        else:
            referenced_files.add(file)

    seen_files: set[Path] = set()
    total_bytes = 0
    for alt, target in all_images:
        if not alt.strip():
            errors.append(f"Missing image alt text: {target}")
        if urlsplit(target).scheme:
            errors.append(f"Store profile images locally instead of external URL: {target}")
            continue
        file = (ROOT / unquote(target)).resolve()
        if not file.is_relative_to(ROOT) or not file.is_file():
            errors.append(f"Missing local image file: {target}")
            continue
        referenced_files.add(file)
        if file in seen_files:
            continue
        seen_files.add(file)
        data = file.read_bytes()
        total_bytes += len(data)
        suffix = file.suffix.lower()
        if suffix == ".svg":
            check_svg(file, target, errors)
        elif suffix == ".png":
            check_png(data, target, errors)
        elif suffix in {".jpg", ".jpeg"}:
            if not (data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9")):
                errors.append(f"Invalid JPEG: {target}")
        elif suffix == ".gif":
            if (
                len(data) < 14
                or data[:6] not in {b"GIF87a", b"GIF89a"}
                or not all(struct.unpack_from("<HH", data, 6))
                or not data.endswith(b"\x3b")
            ):
                errors.append(f"Invalid GIF: {target}")
        else:
            errors.append(f"Unsupported image format: {target}")

    # Guard against leftover legacy files bloating the profile repository.
    assets_dir = ROOT / "assets"
    if assets_dir.is_dir():
        for asset in sorted(assets_dir.rglob("*")):
            if asset.is_file() and asset.resolve() not in referenced_files:
                rel_asset = asset.relative_to(ROOT).as_posix()
                errors.append(f"Unused orphan asset in assets/: {rel_asset}")

    if total_bytes > MAX_TOTAL_BYTES:
        errors.append(f"Profile images exceed {MAX_TOTAL_BYTES:,} byte budget: {total_bytes:,} bytes")

    if errors:
        print("\n".join(f"ERROR: {err}" for err in errors), file=sys.stderr)
        return 1

    print(f"PASS: {len(all_images)} image refs ({len(seen_files)} unique files), {len(all_links)} unique links, 0 orphan assets")
    print(f"PASS: HTML safety + anchor targets + SVG hygiene + PNG/JPEG/GIF checks; {total_bytes:,} unique image bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
