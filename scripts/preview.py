"""Build the local, self-contained, read-only sample dashboard."""

import base64
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "server" / "static"


def inline(name, mime):
    return "data:" + mime + ";base64," + base64.b64encode((ROOT / name).read_bytes()).decode()


html = (ROOT / "index.html").read_text()
css = (ROOT / "styles.css").read_text()
for font in sorted((ROOT / "vendor").glob("*.woff2")):
    name = font.relative_to(ROOT).as_posix()
    css = css.replace("/static/" + name, inline(name, "font/woff2"))
html = html.replace(
    '<link rel="stylesheet" href="/static/styles.css">', "<style>" + css + "</style>"
)
html = html.replace("<head>", "<head><script>window.STANDALONE=true</script>")


def script(match):
    js = (ROOT / match[1]).read_text().replace("</script>", r"<\/script>")
    return "<script>" + js + "</script>"


scripts = re.findall(r'<script defer src="/static/(.*?)"></script>', html)
html = re.sub(r'<script defer src="/static/.*?"></script>', "", html)
for src in scripts:
    content = script({1: src})
    html = html.replace("</body>", content + "\n</body>")
html = html.replace("/static/mark.svg", inline("mark.svg", "image/svg+xml"))
for path in sorted((ROOT / "vendor").glob("*LICENSE*")):
    html += "\n<!-- " + path.name + "\n" + path.read_text().replace("--", "- -") + " -->"
Path(sys.argv[1] if len(sys.argv) > 1 else "lossy-preview.html").write_text(html)
