"""Vyrobí css/ikony.css – jednotnou sadu ikon rozhraní (inline SVG jako CSS maska, bez CDN, funguje offline).

Ikona se kreslí barvou textu (currentColor) přes ::before:  <button class="btn" data-icon="camera">Vyfotit</button>
Protože ikona je pseudoprvek, přežije i změnu textContent z JS. Ikony bez textu potřebují aria-label.
Spuštění:  python nastroje/vyrob_ikony_ui.py
Styl: mřížka 24×24, tah 1,8 px, kulaté konce – jako technické kreslení tužkou.
"""
from pathlib import Path
from urllib.parse import quote

CLOUD = "M7.5 18.5h10a3.75 3.75 0 0 0 .4-7.48A5.5 5.5 0 0 0 7.3 9.6a4.5 4.5 0 0 0 .2 8.9z"

ICONS = {
    # skenování
    "camera": "<path d='M3 8.5A1.5 1.5 0 0 1 4.5 7h2.6l1.6-2.2h6.6L16.9 7h2.6A1.5 1.5 0 0 1 21 8.5v10a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5z'/><circle cx='12' cy='13.2' r='3.6'/>",
    "multi": "<rect x='3.5' y='3.5' width='7' height='7' rx='1.2'/><rect x='13.5' y='3.5' width='7' height='7' rx='1.2'/><rect x='3.5' y='13.5' width='7' height='7' rx='1.2'/><circle cx='16.6' cy='16.6' r='3'/><path d='m18.8 18.8 2 2'/>",
    "sweep": "<rect x='8' y='2.5' width='8' height='12.5' rx='1.8'/><path d='M11 12.3h2M3 19.5h18M5.5 17 3 19.5 5.5 22M18.5 17l2.5 2.5-2.5 2.5'/>",
    "image": "<rect x='3.5' y='4.5' width='17' height='15' rx='2'/><circle cx='9' cy='9.5' r='1.6'/><path d='m4 18 5-5 3.5 3.5L15 14l5 5'/>",
    "corners": "<path d='M4 9V5.5A1.5 1.5 0 0 1 5.5 4H9M15 4h3.5A1.5 1.5 0 0 1 20 5.5V9M20 15v3.5a1.5 1.5 0 0 1-1.5 1.5H15M9 20H5.5A1.5 1.5 0 0 1 4 18.5V15'/>",
    "torch": "<path d='M8 3h8v4l-2 3v10.5a1 1 0 0 1-1 1h-2a1 1 0 0 1-1-1V10L8 7z'/><path d='M12 13v2.5'/>",
    "arrow": "<path d='M2.5 9h10V4.2L21.5 12l-9 7.8V15h-10z' fill='black' stroke-width='1.2'/>",
    # navigace
    "folder": "<path d='M3.5 7A1.5 1.5 0 0 1 5 5.5h4.2l2 2.2H19a1.5 1.5 0 0 1 1.5 1.5v8.3A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5z'/>",
    "search": "<circle cx='10.5' cy='10.5' r='6'/><path d='m15 15 5.5 5.5'/>",
    "share": "<path d='M12 3.5v11M7.5 8 12 3.5 16.5 8M5 12.5v6A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5v-6'/>",
    "sliders": "<path d='M4 7h8.8M17.2 7H20M4 17h2.8M11.2 17H20'/><circle cx='15' cy='7' r='2.2'/><circle cx='9' cy='17' r='2.2'/>",
    "layers": "<path d='m12 3.8 8.5 4.4-8.5 4.4-8.5-4.4zM3.5 12.2l8.5 4.4 8.5-4.4M3.5 16.2l8.5 4.4 8.5-4.4'/>",
    # účet a cloud
    "user": "<circle cx='12' cy='8.5' r='3.8'/><path d='M4.5 20a7.5 7.5 0 0 1 15 0'/>",
    "cloud": f"<path d='{CLOUD}'/>",
    "cloud-check": f"<path d='{CLOUD}'/><path d='m9.6 14.2 1.7 1.7 3.3-3.5'/>",
    "cloud-up": f"<path d='{CLOUD}'/><path d='M12 16.4v-4.6M9.9 13.7 12 11.6l2.1 2.1'/>",
    "cloud-off": f"<path d='{CLOUD}'/><path d='M4 4l16 16'/>",
    "logout": "<path d='M14 4.5H6.5A1.5 1.5 0 0 0 5 6v12a1.5 1.5 0 0 0 1.5 1.5H14M10 12h10.5M17 8.5l3.5 3.5-3.5 3.5'/>",
    "clock": "<circle cx='12' cy='12' r='8.5'/><path d='M12 7.5V12l3 2'/>",
    # akce
    "refresh": "<path d='M20 12a8 8 0 1 1-2.34-5.66'/><path d='M20 4v4.5h-4.5'/>",
    "check": "<path d='m5 12.5 4.5 4.5L19 7.5'/>",
    "check-circle": "<circle cx='12' cy='12' r='8.5'/><path d='m8.3 12.3 2.6 2.6 4.9-5.2'/>",
    "x": "<path d='M6.5 6.5l11 11M17.5 6.5l-11 11'/>",
    "trash": "<path d='M4.5 7h15M9.5 7V5a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v2M6.5 7l.9 12a1.5 1.5 0 0 0 1.5 1.4h6.2a1.5 1.5 0 0 0 1.5-1.4l.9-12M10.2 11v5.5M13.8 11v5.5'/>",
    "target": "<circle cx='12' cy='12' r='6.5'/><circle cx='12' cy='12' r='1.8'/><path d='M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3'/>",
    "download": "<path d='M12 4v11M7.5 10.5 12 15l4.5-4.5M5 19.5h14'/>",
    "archive": "<rect x='3.5' y='4' width='17' height='4.5' rx='1'/><path d='M5 8.5v10A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5v-10M10 12.5h4'/>",
    "copy": "<rect x='8.5' y='8.5' width='11' height='11' rx='2'/><path d='M15.5 8.5V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5'/>",
    "play": "<path d='M7.5 5.2v13.6a.8.8 0 0 0 1.2.7l10.6-6.8a.8.8 0 0 0 0-1.4L8.7 4.5a.8.8 0 0 0-1.2.7z'/>",
    "pause": "<path d='M9 5.5v13M15 5.5v13'/>",
    "resume": "<path d='M5.5 5.6v12.8a.8.8 0 0 0 1.2.7l9.4-6.4a.8.8 0 0 0 0-1.4L6.7 4.9a.8.8 0 0 0-1.2.7zM19 5.5v13'/>",
    "skip": "<path d='M4.5 6.5 11 12l-6.5 5.5zM13 6.5l6.5 5.5-6.5 5.5'/>",
    "alert": "<path d='M10.3 4.6 3.2 17.2A2 2 0 0 0 4.9 20h14.2a2 2 0 0 0 1.7-2.8L13.7 4.6a2 2 0 0 0-3.4 0zM12 9.5v4.5M12 17h.01'/>",
    "info": "<circle cx='12' cy='12' r='8.5'/><path d='M12 11v5.5M12 7.8h.01'/>",
    "chevron": "<path d='m9 5.5 6.5 6.5L9 18.5'/>",
    "cpu": "<rect x='6' y='6' width='12' height='12' rx='2'/><path d='M9.5 2.5V6M14.5 2.5V6M9.5 18v3.5M14.5 18v3.5M2.5 9.5H6M2.5 14.5H6M18 9.5h3.5M18 14.5h3.5'/><rect x='9.5' y='9.5' width='5' height='5' rx='.8'/>",
}


def svg(body: str) -> str:
    s = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' "
         "stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round'>" + body + "</svg>")
    return quote(s, safe=" '=:/.,-")


def main() -> None:
    out = ["/* ikony.css – VYGENEROVÁNO nastroje/vyrob_ikony_ui.py, needitovat ručně.",
           "   Použití: data-icon=\"jméno\" na tlačítku nebo spanu; ikona má barvu textu. */",
           "[data-icon]::before { content: \"\"; display: inline-block; flex: none; width: var(--icon-size, 1.25em); height: var(--icon-size, 1.25em);"
           " background: currentColor; -webkit-mask: var(--i) center / contain no-repeat; mask: var(--i) center / contain no-repeat; }",
           "[data-icon=\"\"]::before { content: none; }"]
    for name, body in ICONS.items():
        out.append(f"[data-icon=\"{name}\"] {{ --i: url(\"data:image/svg+xml,{svg(body)}\"); }}")
    p = Path(__file__).resolve().parent.parent / "css" / "ikony.css"
    p.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print(f"{p}: {len(ICONS)} ikon")


if __name__ == "__main__":
    main()
