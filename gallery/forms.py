import os
import re
import uuid

from django import forms

from .fonts import FONT_FORMATS, font_choices
from .images import InvalidImage, process_background
from .models import CustomFont, SiteSettings, normalize_key


class JoinForm(forms.Form):
    code = forms.CharField(
        label="Access code",
        max_length=64,
        widget=forms.TextInput(
            attrs={
                "autocomplete": "off",
                "autocapitalize": "characters",
                "spellcheck": "false",
                "placeholder": "XXXX-XXXX-XXXX",
                "autofocus": True,
            }
        ),
    )


class ColorInput(forms.TextInput):
    input_type = "color"


class AppearanceForm(forms.ModelForm):
    heading_font = forms.ChoiceField(label="Heading font")
    body_font = forms.ChoiceField(label="Body text font")
    background_upload = forms.FileField(
        label="Upload a background image",
        required=False,
        help_text="JPEG, PNG, WebP or HEIC. Large images are resized automatically.",
    )

    class Meta:
        model = SiteSettings
        fields = [
            "heading",
            "subheading",
            "heading_font",
            "body_font",
            "primary_color",
            "primary_hover_color",
            "button_text_color",
            "text_color",
            "panel_color",
            "panel_opacity",
            "background_mode",
            "background_color",
            "overlay_opacity",
        ]
        labels = {
            "heading": "Heading",
            "subheading": "Sub-heading",
            "primary_color": "Button colour",
            "primary_hover_color": "Button colour (hover)",
            "button_text_color": "Button text colour",
            "text_color": "Text colour",
            "panel_color": "Card colour",
            "panel_opacity": "Card opacity (%)",
            "background_mode": "Background",
            "background_color": "Background colour",
            "overlay_opacity": "Darken background (%)",
        }
        widgets = {
            "primary_color": ColorInput(),
            "primary_hover_color": ColorInput(),
            "button_text_color": ColorInput(),
            "text_color": ColorInput(),
            "panel_color": ColorInput(),
            "background_color": ColorInput(),
            "panel_opacity": forms.NumberInput(attrs={"type": "range", "min": 0, "max": 100, "step": 5}),
            "overlay_opacity": forms.NumberInput(attrs={"type": "range", "min": 0, "max": 90, "step": 5}),
            "background_mode": forms.RadioSelect(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        choices = font_choices()
        self.fields["heading_font"].choices = choices
        self.fields["body_font"].choices = choices

    def clean(self):
        data = super().clean()
        upload = data.get("background_upload")
        if upload:
            try:
                data["processed_background"] = process_background(upload)
            except InvalidImage as exc:
                self.add_error("background_upload", str(exc))
        elif data.get("background_mode") == SiteSettings.BACKGROUND_IMAGE and not self.instance.background_image:
            self.add_error("background_upload", "Upload an image to use as the background.")
        return data

    def save(self, commit=True):
        site = super().save(commit=False)
        new_bg = self.cleaned_data.get("processed_background")
        if new_bg:
            if site.background_image:
                site.background_image.delete(save=False)
            site.background_image.save(new_bg.name, new_bg, save=False)
            site.background_mode = SiteSettings.BACKGROUND_IMAGE
        if commit:
            site.save()
        return site


class FontUploadForm(forms.ModelForm):
    class Meta:
        model = CustomFont
        fields = ["name", "file"]
        labels = {"name": "Font name", "file": "Font file"}
        help_texts = {"file": ".ttf, .otf, .woff or .woff2 (max 5 MB)"}

    def clean_name(self):
        name = re.sub(r"[^A-Za-z0-9 _-]", "", self.cleaned_data["name"]).strip()
        if not name:
            raise forms.ValidationError("Use letters, numbers, spaces or dashes.")
        return name

    def clean_file(self):
        f = self.cleaned_data["file"]
        ext = os.path.splitext(f.name)[1].lower()
        if ext not in FONT_FORMATS:
            raise forms.ValidationError("Upload a .ttf, .otf, .woff or .woff2 file.")
        if f.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Font files must be under 5 MB.")
        head = f.read(4)
        f.seek(0)
        signatures = (b"\x00\x01\x00\x00", b"OTTO", b"true", b"wOFF", b"wOF2")
        if head not in signatures:
            raise forms.ValidationError("That doesn't look like a font file.")
        f.name = f"{uuid.uuid4().hex}{ext}"  # safe, predictable file name on disk
        return f


class AccessForm(forms.ModelForm):
    class Meta:
        model = SiteSettings
        fields = ["public_url", "allow_uploads", "allow_downloads", "guest_session_days"]
        labels = {
            "public_url": "Public web address",
            "allow_uploads": "Guests can upload photos",
            "allow_downloads": "Guests can download photos",
            "guest_session_days": "Keep guests signed in for (days)",
        }
        help_texts = {
            "public_url": "The address guests use, e.g. https://photos.example.com. "
            "Used in the QR code. Leave blank to use the address you're on now.",
        }


class CustomKeyForm(forms.Form):
    new_key = forms.CharField(
        label="Set your own access code",
        max_length=40,
        help_text="At least 8 letters or numbers. Changing the code signs every guest out "
        "and old QR codes stop working.",
    )

    def clean_new_key(self):
        raw = self.cleaned_data["new_key"].strip()
        if len(normalize_key(raw)) < 8:
            raise forms.ValidationError("Use at least 8 letters or numbers.")
        if not re.fullmatch(r"[A-Za-z0-9 -]+", raw):
            raise forms.ValidationError("Use only letters, numbers, spaces and dashes.")
        return raw.upper()
