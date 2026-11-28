"""Check profile assets and portable Markdown using only the Python standard library."""

from pathlib import Path
import re
import struct
import sys
import zlib
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
text = (ROOT / "README.md").read_text(encoding="utf-8")
errors = []
if not text.strip():
    errors.append("README.md is empty")
if re.search(r"</?[A-Za-z][^>]*>", text):
    errors.append("Use portable Markdown instead of HTML layouts")

references = re.findall(r"\]\(([^\s)]+)\)", text)
images = re.findall(r"!\[([^\]]*)\]\(([^\s)]+)\)", text)
total_bytes = 0
for label, target in images:
    if not label.strip():
        errors.append(f"Missing image description: {target}")
    if urlsplit(target).scheme:
        errors.append(f"Store profile images in the repository: {target}")

for target in sorted(set(references)):
    url = urlsplit(target)
    if url.scheme:
        if url.scheme not in {"https", "mailto"}:
            errors.append(f"Unsupported link scheme: {target}")
        continue
    if not url.path:
        continue
    file = (ROOT / unquote(url.path)).resolve()
    if not file.is_relative_to(ROOT) or not file.is_file():
        errors.append(f"Missing or invalid local file: {target}")

for _, target in images:
    file = (ROOT / target).resolve()
    if not file.is_relative_to(ROOT) or not file.is_file():
        continue
    data = file.read_bytes()
    total_bytes += len(data)
    if file.suffix.lower() == ".png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            errors.append(f"Invalid PNG: {target}")
            continue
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
        except (ValueError, struct.error) as error:
            errors.append(f"Invalid PNG {target}: {error}")
    elif file.suffix.lower() in {".jpg", ".jpeg"}:
        if not (data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9")):
            errors.append(f"Invalid JPEG: {target}")
    elif file.suffix.lower() == ".gif":
        if (
            len(data) < 14
            or data[:6] not in {b"GIF87a", b"GIF89a"}
            or not all(struct.unpack_from("<HH", data, 6))
            or not data.endswith(b"\x3b")
        ):
            errors.append(f"Invalid GIF: {target}")
    else:
        errors.append(f"Use PNG, JPEG, or GIF for profile images: {target}")

if total_bytes > 1_500_000:
    errors.append(f"Profile images exceed the 1.5 MB loading budget: {total_bytes:,} bytes")
if errors:
    print("\n".join(f"ERROR: {error}" for error in errors), file=sys.stderr)
    sys.exit(1)
print(f"PASS: {len(images)} images, {len(set(references))} unique links; all local files exist")
print(f"PASS: portable Markdown; PNG/JPEG/GIF checks; {total_bytes:,} image bytes")
