"""Self-contained HTML report: one card per test step with its screenshot, keys and result."""
from __future__ import annotations
import html
from pathlib import Path
from typing import Any

_CSS = """
:root{--bg:#f6f7f9;--card:#fff;--text:#1b1f24;--muted:#5b6470;--line:#e2e5ea;--pass:#1a7f37;--fail:#cf222e;--skip:#6e7781}
@media (prefers-color-scheme:dark){:root{--bg:#0d1117;--card:#161b22;--text:#e6edf3;--muted:#8b949e;--line:#30363d;--pass:#3fb950;--fail:#f85149;--skip:#8b949e}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 -apple-system,Segoe UI,Roboto,sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px}h1{font-size:22px;margin:0 0 4px}.meta{color:var(--muted);margin-bottom:20px}
.badge{display:inline-block;padding:2px 10px;border-radius:999px;font-weight:600;font-size:13px;color:#fff}
.PASS{background:var(--pass)}.FAIL,.ERROR,.DRIFT{background:var(--fail)}.SKIP{background:var(--skip)}
.step{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.4fr);gap:16px;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;margin-bottom:12px}
.step img{width:100%;border-radius:6px;border:1px solid var(--line);display:block}
.kw{color:var(--muted);font-weight:600;margin-right:4px}.text{font-size:16px;font-weight:600}
.detail{color:var(--muted);font-size:13px;margin-top:6px}code{background:var(--bg);padding:1px 5px;border-radius:4px}
.imgs{display:grid;gap:8px}.imgs.two{grid-template-columns:1fr 1fr}.cap{font-size:12px;color:var(--muted);margin-top:2px}
@media (max-width:700px){.step{grid-template-columns:1fr}}
"""


def write_html_report(path: Path, title: str, status: str, steps: list[dict[str, Any]], meta: str = '') -> Path:
    """steps: dicts with keyword, text, status, and optional keys, detail, images [(relative_path, caption)]."""
    cards = []
    for s in steps:
        imgs = s.get('images') or []
        img_html = ''.join(
            f'<div><img src="{html.escape(src)}" alt="{html.escape(cap)}" loading="lazy"><div class="cap">{html.escape(cap)}</div></div>'
            for src, cap in imgs)
        keys = f'<div class="detail">Keys: <code>{html.escape(" ".join(s["keys"]))}</code></div>' if s.get('keys') else ''
        detail = f'<div class="detail">{html.escape(s["detail"])}</div>' if s.get('detail') else ''
        cards.append(
            f'<section class="step"><div><span class="badge {html.escape(s["status"])}">{html.escape(s["status"])}</span>'
            f'<p><span class="kw">{html.escape(s.get("keyword", ""))}</span><span class="text">{html.escape(s["text"])}</span></p>'
            f'{keys}{detail}</div><div class="imgs{" two" if len(imgs) > 1 else ""}">{img_html}</div></section>')
    page = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{html.escape(title)}</title><style>{_CSS}</style></head><body><main>'
            f'<h1>{html.escape(title)} <span class="badge {html.escape(status)}">{html.escape(status)}</span></h1>'
            f'<div class="meta">{html.escape(meta)}</div>{"".join(cards)}</main></body></html>')
    path.write_text(page, encoding='utf-8')
    return path
