import re
import secrets
import uuid

from django.core.validators import MaxValueValidator, RegexValidator
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver

# Unambiguous characters only (no 0/O, 1/I/L) so codes are easy to type by hand.
KEY_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"

hex_color = RegexValidator(r"^#[0-9a-fA-F]{6}$", "Use a colour like #ec4899.")


def generate_access_key():
    """12 random characters (~59 bits), shown as XXXX-XXXX-XXXX."""
    raw = "".join(secrets.choice(KEY_ALPHABET) for _ in range(12))
    return f"{raw[0:4]}-{raw[4:8]}-{raw[8:12]}"


def normalize_key(value):
    """Case, spaces and dashes don't matter when a guest types the code."""
    return re.sub(r"[^A-Za-z0-9]", "", value or "").upper()


class SiteSettings(models.Model):
    """Single-row table holding everything the administrator can change."""

    BACKGROUND_DEFAULT = "default"
    BACKGROUND_IMAGE = "image"
    BACKGROUND_COLOR = "color"
    BACKGROUND_CHOICES = [
        (BACKGROUND_DEFAULT, "Built-in floral wallpaper"),
        (BACKGROUND_IMAGE, "My uploaded image"),
        (BACKGROUND_COLOR, "Solid colour"),
    ]

    # Text
    heading = models.CharField(max_length=120, default="Alexander & Madeleine")
    subheading = models.CharField(
        max_length=200, blank=True, default="Share your photos from our special day"
    )

    # Fonts (values come from gallery.fonts.font_choices)
    heading_font = models.CharField(max_length=60, default="bundled:Brooklyn")
    body_font = models.CharField(max_length=60, default="system:sans")

    # Colours
    primary_color = models.CharField(max_length=7, default="#db2777", validators=[hex_color])
    primary_hover_color = models.CharField(max_length=7, default="#be185d", validators=[hex_color])
    button_text_color = models.CharField(max_length=7, default="#ffffff", validators=[hex_color])
    text_color = models.CharField(max_length=7, default="#4a2c3a", validators=[hex_color])
    panel_color = models.CharField(max_length=7, default="#ffffff", validators=[hex_color])
    panel_opacity = models.PositiveSmallIntegerField(default=75, validators=[MaxValueValidator(100)])

    # Background
    background_mode = models.CharField(
        max_length=10, choices=BACKGROUND_CHOICES, default=BACKGROUND_DEFAULT
    )
    background_image = models.ImageField(upload_to="backgrounds/", blank=True)
    background_color = models.CharField(max_length=7, default="#f6efe9", validators=[hex_color])
    overlay_opacity = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(90)])

    # Guest behaviour
    allow_uploads = models.BooleanField(default=True)
    allow_downloads = models.BooleanField(default=True)
    guest_session_days = models.PositiveSmallIntegerField(
        default=14, validators=[MaxValueValidator(365)]
    )

    # Access
    access_key = models.CharField(max_length=64, default=generate_access_key)
    # Bumped whenever the key changes, which signs every guest out.
    key_version = models.PositiveIntegerField(default=1)
    public_url = models.URLField(blank=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "site settings"
        verbose_name_plural = "site settings"

    def __str__(self):
        return "Site settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def rotate_key(self, new_key=None):
        self.access_key = new_key or generate_access_key()
        self.key_version += 1
        self.save()

    @property
    def theme_version(self):
        return int(self.updated_at.timestamp()) if self.updated_at else 0


class CustomFont(models.Model):
    name = models.CharField(max_length=60, unique=True)
    file = models.FileField(upload_to="fonts/")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Photo(models.Model):
    # Random IDs so photo URLs can't be guessed or enumerated.
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    image = models.ImageField(upload_to="photos/", width_field="width", height_field="height")
    thumbnail = models.ImageField(upload_to="thumbs/")
    # The untouched file as uploaded (keeps EXIF). Only the administrator can download it.
    original = models.FileField(upload_to="originals/")
    original_name = models.CharField(max_length=255, blank=True)
    uploader_name = models.CharField(max_length=60, blank=True)
    width = models.PositiveIntegerField(default=0)
    height = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    is_hidden = models.BooleanField(default=False, db_index=True)
    report_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.original_name or str(self.id)

    @property
    def download_name(self):
        stamp = self.created_at.strftime("%Y-%m-%d_%H%M%S") if self.created_at else "photo"
        return f"{stamp}_{str(self.id)[:8]}.jpg"


@receiver(post_delete, sender=Photo)
def _delete_photo_files(sender, instance, **kwargs):
    for field in (instance.image, instance.thumbnail, instance.original):
        if field:
            field.delete(save=False)


@receiver(post_delete, sender=CustomFont)
def _delete_font_file(sender, instance, **kwargs):
    if instance.file:
        instance.file.delete(save=False)
