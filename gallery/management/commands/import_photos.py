from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand, CommandError

from gallery.images import ALLOWED_EXTENSIONS, InvalidImage, process_photo
from gallery.models import Photo


class Command(BaseCommand):
    help = "Import every image in a folder (e.g. the old Flask app's uploads/) into the gallery."

    def add_arguments(self, parser):
        parser.add_argument("folder")
        parser.add_argument("--name", default="", help="Uploader name to record on the imported photos.")

    def handle(self, folder, name, **options):
        root = Path(folder)
        if not root.is_dir():
            raise CommandError(f"{root} is not a folder.")
        already = set(Photo.objects.values_list("original_name", flat=True))
        imported = skipped = failed = 0
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            if path.suffix.lower() not in ALLOWED_EXTENSIONS:
                continue
            if path.name in already:
                skipped += 1
                continue
            try:
                with path.open("rb") as fh:
                    processed = process_photo(File(fh, name=path.name))
            except InvalidImage as exc:
                self.stderr.write(f"  skipped {path.name}: {exc}")
                failed += 1
                continue
            photo = Photo(original_name=processed["original_name"], uploader_name=name[:60])
            photo.image.save(processed["image"].name, processed["image"], save=False)
            photo.thumbnail.save(processed["thumbnail"].name, processed["thumbnail"], save=False)
            photo.original.save(processed["original"].name, processed["original"], save=False)
            photo.save()
            imported += 1
            self.stdout.write(f"  imported {path.name}")
        self.stdout.write(self.style.SUCCESS(f"Done: {imported} imported, {skipped} already present, {failed} failed."))
