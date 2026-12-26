"""Produce a portable, offline-only HTML handout, including fonts, artwork and KB."""
import base64
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
MIME = {".webp": "image/webp", ".svg": "image/svg+xml", ".woff2": "font/woff2"}


def render() -> str:
    def data_uri(match):
        asset = WEB / match.group()
        raw = asset.read_text(encoding="utf-8").encode("utf-8") if asset.suffix == ".svg" else asset.read_bytes()
        payload = base64.b64encode(raw).decode("ascii")
        return f"data:{MIME[asset.suffix]};base64,{payload}"

    html = (WEB / "index.html").read_text(encoding="utf-8")
    for name in ("styles.css", "sandbox.css"):
        css = (WEB / name).read_text(encoding="utf-8")
        html = html.replace(f'<link rel="stylesheet" href="{name}">', f"<style>\n{css}\n</style>")
    scripts = []
    for name in ("knowledge.js", "demo.js", "sandbox.js", "inspector.js", "app.js"):
        html = html.replace(f'  <script defer src="{name}"></script>\n', "")
        js = (WEB / name).read_text(encoding="utf-8")
        scripts.append("<script>\n" + re.sub(r"</script", r"<\\/script", js, flags=re.I) + "\n</script>")
    html = html.replace("</body>", "\n".join(scripts) + "\n</body>")
    html = html.replace('<html lang="ru">', '<html lang="ru" data-offline>')
    return re.sub(r"assets/[\w-]+\.(?:svg|webp|woff2)", data_uri, html)


if __name__ == "__main__":
    output = ROOT / "dist/apex-auto-ai.html"
    output.parent.mkdir(exist_ok=True)
    output.write_text(render(), encoding="utf-8", newline="\n")
    print(output)
