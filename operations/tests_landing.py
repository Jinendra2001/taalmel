from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class LandingRoutesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="demo", password="example-password")

    def test_guest_home_is_the_public_landing_page(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "operations/landing.html")

    def test_workspace_sign_in_preserves_the_requested_destination(self):
        workspace = reverse("workspace")
        login = reverse("login")

        self.assertRedirects(self.client.get(workspace), f"{login}?next={workspace}")
        response = self.client.post(login, {
            "username": self.user.username, "password": "example-password", "next": workspace,
        }, follow=True)

        self.assertRedirects(response, workspace)
        self.assertTemplateUsed(response, "operations/app.html")
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_direct_sign_in_still_opens_the_workspace_at_home(self):
        response = self.client.post(reverse("login"), {
            "username": self.user.username, "password": "example-password",
        }, follow=True)

        self.assertRedirects(response, reverse("home"))
        self.assertTemplateUsed(response, "operations/app.html")
        self.assertIn("no-store", response.headers["Cache-Control"])
