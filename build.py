"""Package the add-on/ folder into dist/<name>-<version>.nvda-addon (a plain zip).

readme.txt is first converted to addon/doc/en/readme.html, which NVDA opens as the add-on's help.
Edit readme.txt, not the HTML: the HTML is overwritten on every build.
"""

import configparser
import html
import pathlib
import re
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent
SRC = ROOT / "addon"
README = ROOT / "readme.txt"
DOC_PATH = "doc/en/readme.html"


def readManifest() -> dict[str, str]:
	parser = configparser.ConfigParser()
	parser.read_string("[m]\n" + (SRC / "manifest.ini").read_text(encoding="utf-8"))
	return {k: v.strip('"') for k, v in parser["m"].items()}


def readmeToHtml(text: str) -> str:
	"""Turn readme.txt into simple HTML.

	A line followed by a line of "=" is the title, followed by "-" a section heading.
	"- " lines are a list. Lines with a column gap (two or more spaces) are a command table;
	indented lines continue the previous row or list item. Anything else is a paragraph.
	"""
	lines = text.splitlines()
	out: list[str] = []
	block: str | None = None  # "p", "ul" or "table"
	title = ""

	def close() -> None:
		nonlocal block
		if block == "p":
			out.append("</p>")
		elif block == "ul":
			out.append("</li></ul>")
		elif block == "table":
			out.append("</td></tr></table>")
		block = None

	i = 0
	while i < len(lines):
		line = lines[i].rstrip()
		nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
		esc = html.escape(line.strip())
		if line and nxt and set(nxt) <= {"="}:
			close()
			title = line.strip()
			out.append(f"<h1>{esc}</h1>")
			i += 2
			continue
		if line and nxt and set(nxt) <= {"-"} and len(nxt) > 2:
			close()
			out.append(f"<h2>{esc}</h2>")
			i += 2
			continue
		i += 1
		if not line:
			close()
		elif line.startswith("- "):
			if block == "ul":
				out.append(f"</li><li>{html.escape(line[2:])}")
			else:
				close()
				block = "ul"
				out.append(f"<ul><li>{html.escape(line[2:])}")
		elif line.startswith(" ") and block in ("ul", "table"):
			out.append(" " + esc)
		elif re.search(r"\S {2,}\S", line):
			keys, action = re.split(r" {2,}", line.strip(), maxsplit=1)
			if block != "table":
				close()
				block = "table"
				out.append("<table><tr><th>Keys</th><th>Action</th></tr><tr>")
			else:
				out.append("</td></tr><tr>")
			out.append(f"<td>{html.escape(keys)}</td><td>{html.escape(action)}")
		elif block == "p":
			out.append(" " + esc)
		else:
			close()
			block = "p"
			out.append(f"<p>{esc}")
	close()
	body = "\n".join(out)
	return (
		'<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
		f"<title>{html.escape(title)}</title>\n"
		"<style>body{font-family:sans-serif;max-width:50em;margin:1em auto;padding:0 1em;line-height:1.5}"
		"table{border-collapse:collapse}th,td{text-align:left;padding:.2em 1em .2em 0;vertical-align:top}</style>\n"
		f"</head>\n<body>\n{body}\n</body>\n</html>\n"
	)


def main() -> None:
	manifest = readManifest()
	doc = SRC / DOC_PATH
	doc.parent.mkdir(parents=True, exist_ok=True)
	doc.write_text(readmeToHtml(README.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
	out = ROOT / "dist" / f"{manifest['name']}-{manifest['version']}.nvda-addon"
	out.parent.mkdir(exist_ok=True)
	with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
		for path in sorted(SRC.rglob("*")):
			if path.is_file() and "__pycache__" not in path.parts:
				z.write(path, path.relative_to(SRC).as_posix())
	print(doc)
	print(out)


if __name__ == "__main__":
	main()
