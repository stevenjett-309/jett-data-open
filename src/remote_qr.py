"""Render pairing links entirely on the desktop, without sharing them with a QR service."""

from .qr_vendor.qrcodegen import QrCode


def svg(text: str) -> str:
    """Return a self-contained QR image with a four-module white quiet zone."""
    code = QrCode.encode_text(text, QrCode.Ecc.MEDIUM)
    size = code.get_size()
    border = 4
    side = size + border * 2
    # Merge adjacent black modules. Only integer coordinates enter the markup.
    runs = []
    for y in range(size):
        x = 0
        while x < size:
            if not code.get_module(x, y):
                x += 1
                continue
            start = x
            while x < size and code.get_module(x, y):
                x += 1
            runs.append(f"M{start + border} {y + border}h{x - start}v1H{start + border}z")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {side} {side}" '
        f'width="{side * 8}" height="{side * 8}" shape-rendering="crispEdges">'
        f'<rect width="{side}" height="{side}" fill="white"/>'
        f'<path fill="black" d="{"".join(runs)}"/></svg>'
    )
