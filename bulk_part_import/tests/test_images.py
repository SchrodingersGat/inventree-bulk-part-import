"""Tests for part images."""

import io

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from part.models import Part
from PIL import Image

from .helpers import make_csv
from .test_plan import PlanTestCase


def make_image(image_format="PNG", size=(20, 10)) -> bytes:
    """Create a plain image."""
    output = io.BytesIO()
    Image.new("RGB", size, "red").save(output, image_format)
    return output.getvalue()


class ImageTests(PlanTestCase):
    """Tests for the 'image' endpoint, and the 'image' column."""

    def setUp(self):
        """Create a part which has no image."""
        super().setUp()
        self.image_url = reverse("plugin:bulk-part-import:image")
        self.part = Part.objects.create(name="Screw", description="A screw")

    def tearDown(self):
        """Remove any files which were saved."""
        for part in Part.objects.exclude(image="").exclude(image=None):
            part.image.delete(save=False)

        super().tearDown()

    def upload(self, data=None, name="screw.png", part=None, expected_code=200):
        """Upload an image."""
        return self.post(
            self.image_url,
            {
                "part": part or self.part.pk,
                "image": SimpleUploadedFile(name, data or make_image()),
            },
            format="multipart",
            expected_code=expected_code,
        ).data

    def test_upload(self):
        """An image is saved, and is not replaced by a later one."""
        self.assertEqual(self.upload(), {"status": "saved"})

        self.part.refresh_from_db()
        name = self.part.image.name
        self.assertTrue(name.startswith("part_images/screw"))

        with self.part.image.open() as file:
            self.assertEqual(file.read(), make_image())

        self.assertEqual(self.upload(name="other.png"), {"status": "exists"})
        self.part.refresh_from_db()
        self.assertEqual(self.part.image.name, name)

    def test_formats(self):
        """Other image types are accepted."""
        for image_format in ["JPEG", "GIF", "WEBP", "BMP"]:
            part = Part.objects.create(name=image_format, description="A part")
            data = self.upload(
                make_image(image_format), f"a.{image_format.lower()}", part.pk
            )
            self.assertEqual(data["status"], "saved")

    def test_invalid_files(self):
        """Files which are not a supported image are rejected."""
        for name, data in [
            ("a.png", b"not an image"),
            ("a.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>"),
            ("a.html", make_image()),
            ("a.tiff", make_image("TIFF")),
            ("a.png", make_image("TIFF")),
        ]:
            with self.subTest(name=name):
                self.assertIn("image", self.upload(data, name, expected_code=400))

        # The file is small, but a lot of memory is required to open it
        output = io.BytesIO()
        Image.new("1", (10000, 9001)).save(output, "PNG")
        data = self.upload(output.getvalue(), expected_code=400)
        self.assertIn("dimensions", str(data["image"]))

        self.set_upload_limit(1)
        data = self.upload(make_image() + b"0" * 1024 * 1024, expected_code=400)
        self.assertIn("upload limit", str(data["image"]))

        self.upload(part=99999, expected_code=404)
        self.part.refresh_from_db()
        self.assertFalse(self.part.image)

    def set_upload_limit(self, size):
        """Change the InvenTree upload limit (MB)."""
        from common.models import InvenTreeSetting

        InvenTreeSetting.set_setting("INVENTREE_UPLOAD_MAX_SIZE", size, None)

    def test_locked(self):
        """The image of a locked part is not changed."""
        self.part.locked = True
        self.part.save()
        self.assertEqual(self.upload(), {"status": "locked"})

    def test_permissions(self):
        """The user must be able to edit parts."""
        self.logout()
        response = self.client.post(self.image_url, {"part": self.part.pk})
        self.assertEqual(response.status_code, 401)

        self.login()
        self.clearRoles()
        self.assignRole("part.view")
        self.upload(expected_code=403)
        self.part.refresh_from_db()
        self.assertFalse(self.part.image)

    def test_plan(self):
        """The image name is returned, along with the status of an existing part."""
        self.set_upload_limit(7)
        row = {"name": "Screw", "image": "screw.png"}
        plan = self.plan(row)
        self.assertEqual(plan["max_upload_size"], 7)

        part = plan["parts"][0]
        self.assertEqual(part["data"]["image"], "screw.png")
        self.assertEqual(part["part"]["image_status"], "none")

        # The image is added separately, so this is not a change to the part
        self.assertEqual((part["status"], part["action"]), ("ready", "none"))

        self.part.image.save("screw.png", ContentFile(make_image()))
        self.assertEqual(self.plan_one(row)["part"]["image_status"], "exists")

        # Rows for the same part must agree
        result = self.plan_one(row, {**row, "image": "other.png"})
        self.assertEqual(self.codes(result, "error"), ["conflicting_values"])

    def test_column(self):
        """The image column is recognised."""
        url = reverse("plugin:bulk-part-import:parse")
        file = SimpleUploadedFile("a.csv", make_csv([["Name", "Image"], ["A", "a"]]))
        data = self.post(
            url, {"file": file}, format="multipart", expected_code=200
        ).data
        self.assertEqual([c["field"] for c in data["columns"]], ["name", "image"])
