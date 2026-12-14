"""Font choices for the heading and body text."""
from django.templatetags.static import static

BUNDLED_FONTS = {
    "Brooklyn": "gallery/fonts/Brooklyn.otf",
    "Liana": "gallery/fonts/Liana.ttf",
    "Motterdam": "gallery/fonts/Motterdam.otf",
}

SYSTEM_FONTS = {
    "sans": ("Clean sans-serif", 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif'),
    "serif": ("Classic serif", 'Georgia, "Times New Roman", Times, serif'),
    "elegant": ("Elegant serif", '"Palatino Linotype", Palatino, "Book Antiqua", Georgia, serif'),
    "rounded": ("Rounded", '"Trebuchet MS", "Segoe UI", system-ui, sans-serif'),
    "script": ("Handwriting (system)", '"Segoe Script", "Brush Script MT", "Snell Roundhand", cursive'),
}

FONT_FORMATS = {".ttf": "truetype", ".otf": "opentype", ".woff": "woff", ".woff2": "woff2"}


def font_choices():
    from .models import CustomFont

    choices = [(f"bundled:{name}", f"{name} (script)") for name in BUNDLED_FONTS]
    choices += [(f"system:{key}", label) for key, (label, _) in SYSTEM_FONTS.items()]
    choices += [(f"custom:{font.pk}", f"{font.name} (uploaded)") for font in CustomFont.objects.all()]
    return choices


def resolve_font(value, css_name):
    """
    Return (font_face_css, font_family_css) for a stored font choice.

    `css_name` is the family name used in @font-face so heading and body never clash.
    """
    from django.urls import reverse

    from .models import CustomFont

    fallback = SYSTEM_FONTS["sans"][1]
    kind, _, key = (value or "").partition(":")

    if kind == "system" and key in SYSTEM_FONTS:
        return "", SYSTEM_FONTS[key][1]

    url = fmt = None
    if kind == "bundled" and key in BUNDLED_FONTS:
        path = BUNDLED_FONTS[key]
        url, fmt = static(path), FONT_FORMATS[path[path.rfind("."):]]
    elif kind == "custom" and key.isdigit():
        font = CustomFont.objects.filter(pk=int(key)).first()
        if font and font.file:
            filename = font.file.name.rsplit("/", 1)[-1]
            ext = filename[filename.rfind("."):].lower()
            url = reverse("gallery:asset", args=["fonts", filename])
            fmt = FONT_FORMATS.get(ext, "truetype")

    if not url:
        return "", fallback
    face = (
        f'@font-face {{ font-family: "{css_name}"; src: url("{url}") format("{fmt}"); '
        f"font-display: swap; }}\n"
    )
    return face, f'"{css_name}", {fallback}'
