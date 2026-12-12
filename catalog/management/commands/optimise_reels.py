"""Converts every product reel that isn't converted yet to a phone-friendly 1080p MP4 (originals are kept).

    python manage.py optimise_reels --dry-run   # list what would change
    python manage.py optimise_reels
"""
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand

from catalog.models import Product
from uploads import video


class Command(BaseCommand):
    help = "Convert product reels to 1080p MP4 that start playing at once; originals are kept."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Only list the reels that would be converted.")

    def handle(self, *args, dry_run=False, **opts):
        todo = [p for p in Product.objects.exclude(video_path="").order_by("sku")
                if not video.is_converted(p.video_path) and default_storage.exists(p.video_path)]
        if not todo:
            self.stdout.write("All reels are already converted.")
            return
        done = 0
        for p in todo:
            before = default_storage.size(p.video_path)
            if dry_run:
                self.stdout.write(f"{p.sku}: would convert {p.video_path} ({before / 1048576:.1f} MB)")
                continue
            try:
                new = video.convert_stored(p.video_path)
            except video.ConvertError as exc:
                self.stdout.write(self.style.WARNING(f"{p.sku}: kept as it is, conversion failed: {exc}"))
                continue
            Product.objects.filter(pk=p.pk).update(video_path=new)
            done += 1
            self.stdout.write(f"{p.sku}: {before / 1048576:.1f} MB -> {default_storage.size(new) / 1048576:.1f} MB")
        if not dry_run:
            self.stdout.write(self.style.SUCCESS(f"Converted {done} of {len(todo)} reels."))
