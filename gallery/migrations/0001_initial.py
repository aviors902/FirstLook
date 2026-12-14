import uuid

import django.core.validators
from django.db import migrations, models

import gallery.models


def hex_validator():
    return django.core.validators.RegexValidator("^#[0-9a-fA-F]{6}$", "Use a colour like #ec4899.")


def color(default):
    return models.CharField(default=default, max_length=7, validators=[hex_validator()])


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="CustomFont",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=60, unique=True)),
                ("file", models.FileField(upload_to="fonts/")),
                ("uploaded_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="Photo",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("image", models.ImageField(height_field="height", upload_to="photos/", width_field="width")),
                ("thumbnail", models.ImageField(upload_to="thumbs/")),
                ("original", models.FileField(upload_to="originals/")),
                ("original_name", models.CharField(blank=True, max_length=255)),
                ("uploader_name", models.CharField(blank=True, max_length=60)),
                ("width", models.PositiveIntegerField(default=0)),
                ("height", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("is_hidden", models.BooleanField(db_index=True, default=False)),
                ("report_count", models.PositiveIntegerField(default=0)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="SiteSettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("heading", models.CharField(default="Alexander & Madeleine", max_length=120)),
                ("subheading", models.CharField(blank=True, default="Share your photos from our special day", max_length=200)),
                ("heading_font", models.CharField(default="bundled:Brooklyn", max_length=60)),
                ("body_font", models.CharField(default="system:sans", max_length=60)),
                ("primary_color", color("#db2777")),
                ("primary_hover_color", color("#be185d")),
                ("button_text_color", color("#ffffff")),
                ("text_color", color("#4a2c3a")),
                ("panel_color", color("#ffffff")),
                ("panel_opacity", models.PositiveSmallIntegerField(default=75, validators=[django.core.validators.MaxValueValidator(100)])),
                ("background_mode", models.CharField(choices=[("default", "Built-in floral wallpaper"), ("image", "My uploaded image"), ("color", "Solid colour")], default="default", max_length=10)),
                ("background_image", models.ImageField(blank=True, upload_to="backgrounds/")),
                ("background_color", color("#f6efe9")),
                ("overlay_opacity", models.PositiveSmallIntegerField(default=0, validators=[django.core.validators.MaxValueValidator(90)])),
                ("allow_uploads", models.BooleanField(default=True)),
                ("allow_downloads", models.BooleanField(default=True)),
                ("guest_session_days", models.PositiveSmallIntegerField(default=14, validators=[django.core.validators.MaxValueValidator(365)])),
                ("access_key", models.CharField(default=gallery.models.generate_access_key, max_length=64)),
                ("key_version", models.PositiveIntegerField(default=1)),
                ("public_url", models.URLField(blank=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"verbose_name": "site settings", "verbose_name_plural": "site settings"},
        ),
    ]
