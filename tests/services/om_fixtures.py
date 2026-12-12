"""A tiny hand-built OM PDF for the OM reader tests (no PDF library needed)."""

from __future__ import annotations


def make_pdf(pages: list[list[tuple[float, float, str]]]) -> bytes:
    """A letter-size PDF; each page is a list of (x, y, text) in points."""
    objs: list[bytes] = []
    n_pages = len(pages)
    # 1 catalog, 2 pages, 3 font, then per page: page obj, content obj
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(n_pages))
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>".encode())
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for i, lines in enumerate(pages):
        stream = "".join(
            f"BT /F1 12 Tf {x} {y} Td ({t.replace('(', r'\(').replace(')', r'\)')}) Tj ET\n"
            for x, y, t in lines
        ).encode()
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>".encode()
        )
        objs.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"endstream")
    out = b"%PDF-1.4\n"
    offsets = []
    for k, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{k} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


SAMPLE_OM = [
    [(72, 720, "Brittany Place Apartments"), (72, 700, "1234 SE Main St, Portland, OR 97214")],
    [
        (72, 720, "Offering Summary"),
        (72, 690, "Asking Price: $2,450,000"),
        (72, 670, "Units: 24"),
        (72, 650, "Year Built: 1978"),
        (300, 650, "Renovated: 2024"),
        (72, 630, "Cap Rate: 6.25%"),
    ],
    [(72, 720, "Rent Roll"), (72, 700, "Unit 1  2BR  $1,450")],
]
