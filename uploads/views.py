import re
import uuid

from django.core.files.storage import default_storage
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import HasPerm
from uploads import video
from uploads.processing import check_video, process_image
from uploads.refs import to_url

_FOLDER = r"(products|categories|collections|content)(/[A-Za-z0-9_-]+)*"
FOLDER_RE = re.compile(rf"^{_FOLDER}$")
PATH_RE = re.compile(rf"^{_FOLDER}/[A-Za-z0-9_-]+(\.[A-Za-z0-9]+)?$")


class UploadsView(APIView):
    permission_classes = [HasPerm("catalog:write", "content:write")]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        file = request.FILES.get("file")
        if file is None:
            raise ValidationError("Choose a file to upload.")
        folder = request.data.get("folder", "").rstrip("/")
        if not FOLDER_RE.match(folder):
            raise ValidationError("This upload folder is not allowed.")
        if request.data.get("kind", "image") == "video":
            path = video.store_upload(file, folder, check_video(file))
        else:
            path = default_storage.save(f"{folder}/{uuid.uuid4().hex}.webp", process_image(file)).replace("\\", "/")
        return Response({"url": to_url(path), "path": path}, status=status.HTTP_201_CREATED)

    def delete(self, request):
        path = request.query_params.get("path", "")
        if not PATH_RE.match(path):
            raise ValidationError("This file path is not allowed.")
        for each in [path, *video.originals_of(path)]:
            if default_storage.exists(each):
                default_storage.delete(each)
        return Response({"ok": True})
