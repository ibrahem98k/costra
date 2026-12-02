from io import BytesIO
from uuid import uuid4

from django import forms
from django.core.files.base import ContentFile
from django.http import FileResponse, Http404
from PIL import Image, ImageOps, UnidentifiedImageError


class StoredImage:
    def __init__(self, stored, url):
        self.url = url
        self.name = stored.name

    def __str__(self):
        return self.name


def raster_field():
    return forms.FileField(required=False, widget=forms.ClearableFileInput(attrs={
        "accept": "image/jpeg,image/png,image/webp", "data-product-image": "",
    }))


def clean_raster(upload, current):
    if isinstance(upload, StoredImage):
        return current
    if not upload:
        return upload
    if upload.size > 5 * 1024 * 1024:
        raise forms.ValidationError("Choose an image no larger than 5 MB.")
    try:
        with Image.open(upload, formats=("PNG", "JPEG", "WEBP")) as original:
            if original.width * original.height > 24_000_000:
                raise forms.ValidationError("Choose an image with at most 24 million pixels.")
            image = ImageOps.exif_transpose(original).convert("RGBA")
            image.thumbnail((1600, 1600))
            output = BytesIO()
            image.save(output, format="PNG")
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise forms.ValidationError("Choose a valid PNG, JPEG, or WebP image.") from exc
    return ContentFile(output.getvalue(), name=f"{uuid4().hex}.png")


def raster_response(field):
    if not field:
        raise Http404
    try:
        stream = field.open("rb")
    except FileNotFoundError as exc:
        raise Http404 from exc
    response = FileResponse(stream, content_type="image/png")
    response.headers["Cache-Control"] = "private, no-cache"
    return response
