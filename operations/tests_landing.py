from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse


class LandingRoutesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="demo", password="example-password")

    def test_guest_home_is_the_public_landing_page(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "operations/landing.html")

    def test_public_pages_render_with_named_navigation(self):
        pages = {
            "product": "operations/landing.html",
            "idea": "operations/idea.html",
            "founder": "operations/founder.html",
            "contact": "operations/contact.html",
        }
        for name, template in pages.items():
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertTemplateUsed(response, template)
                self.assertEqual(response.context["page_key"], name)
                for destination in pages:
                    self.assertContains(response, f'href="{reverse(destination)}"')
                self.assertContains(response, f'href="{reverse("demo")}"')
                self.assertNotContains(response, f'href="{reverse("login")}"')

    def test_home_stays_public_for_signed_in_visitors(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("home"))

        self.assertTemplateUsed(response, "operations/landing.html")
        self.assertEqual(response.status_code, 200)

    @override_settings(TAALMEL_CONTACT_EMAIL="team+feedback@example.com")
    def test_contact_exposes_validated_mailto(self):
        response = self.client.get(reverse("contact"))

        self.assertEqual(response.context["contact_email"], "team+feedback@example.com")
        self.assertEqual(response.context["contact_href"], "mailto:team+feedback@example.com")

    @override_settings(TAALMEL_CONTACT_EMAIL="team@example.com?bcc=other")
    def test_invalid_contact_address_is_not_exposed(self):
        response = self.client.get(reverse("contact"))

        self.assertEqual(response.context["contact_email"], "")
        self.assertEqual(response.context["contact_href"], "")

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

    def test_direct_sign_in_opens_private_workspace(self):
        response = self.client.post(reverse("login"), {
            "username": self.user.username, "password": "example-password",
        }, follow=True)

        self.assertRedirects(response, reverse("workspace"))
        self.assertTemplateUsed(response, "operations/app.html")
        self.assertIn("no-store", response.headers["Cache-Control"])
