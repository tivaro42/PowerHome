"""Render the PowerHome mark and custom lettering with Inkscape."""
from pathlib import Path
from subprocess import run

root = Path(__file__).resolve().parent
dest = root.parent / "custom_components/powerhome/brand"
icon = (root / "icon.svg").read_text()
letters = {
    "P": (72, "M10 93V9H43C76 9 76 57 43 57H10"),
    "o": (72, "M63 62a27 31 0 1 1-54 0a27 31 0 1 1 54 0Z"),
    "w": (96, "M8 33L25 92H28L47 36H49L68 92H71L88 33"),
    "e": (70, "M59 84C43 100 9 95 9 62C9 22 63 20 61 61H10"),
    "r": (45, "M10 93V33M10 59Q13 31 39 32"),
    "H": (80, "M10 9V93M70 9V93M10 50H70"),
    "m": (108, "M10 93V33M10 57C10 24 54 22 54 54V93M54 57C54 24 98 22 98 54V93"),
}


def render(name, svg):
    for scale in (1, 2):
        filename = dest / (name + ("" if scale == 1 else "@2x") + ".png")
        run(["inkscape", str(svg), "-h", str(scale * 256), "-o", str(filename)], check=True)


render("icon", root / "icon.svg")
for dark in (False, True):
    name = "dark_logo" if dark else "logo"
    x = 0
    paths = []
    for i, letter in enumerate("PowerHome"):
        width, path = letters[letter]
        ink = ("#f3f8ff" if dark else "#102247") if i < 5 else ("#49e3da" if dark else "#007f96")
        paths.append(f'    <path stroke="{ink}" transform="translate({x})" d="{path}"/>')
        x += width + (9 if letter == "r" else 4)
    logo = icon.split("</svg>")[0].replace("256 256", f"{300 + (x-5)*2} 256").replace('width="256"',f'width="{300 + (x-5)*2}"')
    logo += '  <g transform="translate(300 26) scale(2)" fill="none" stroke-width="16" stroke-linejoin="round" stroke-linecap="round">\n'
    svg = root / (name + ".svg")
    svg.write_text(logo + "\n".join(paths) + "\n  </g>\n</svg>\n")
    render(name, svg)
