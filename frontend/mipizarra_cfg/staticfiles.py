"""Keep the legacy on-disk play catalogue out of Django's development server."""
from pathlib import PurePosixPath
from django.contrib.staticfiles.finders import AppDirectoriesFinder


class PublicAppFiles(AppDirectoriesFinder):
    def find_in_app(self, app, path):
        if PurePosixPath(path.replace("\\", "/")).name.casefold() == "jugadas.json":
            return None
        return super().find_in_app(app, path)

    def list(self, ignore_patterns):
        yield from super().list([*ignore_patterns, "jugadas.json"])
