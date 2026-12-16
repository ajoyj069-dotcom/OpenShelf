import unittest

from app.main import ALLOWED, platform_of, validate_url


class URLValidationTests(unittest.TestCase):
    def test_supported_hosts(self):
        self.assertTrue(validate_url("https://www.instagram.com/example/").startswith("https://"))
        self.assertTrue(validate_url("https://www.facebook.com/somepage").startswith("https://"))

    def test_rejects_unknown_hosts(self):
        for bad in ("https://example.com/", "https://tiktok.com/@x", "https://instagram.com.evil.com/x"):
            with self.assertRaises(ValueError):
                validate_url(bad)

    def test_rejects_non_https(self):
        with self.assertRaises(ValueError):
            validate_url("http://www.instagram.com/example")

    def test_rejects_userinfo_and_blank_path(self):
        with self.assertRaises(ValueError):
            validate_url("https://user:pass@www.instagram.com/example")
        with self.assertRaises(ValueError):
            validate_url("https://www.instagram.com")

    def test_rejects_whitespace(self):
        with self.assertRaises(ValueError):
            validate_url("https://www.instagram.com/exa mple")

    def test_platform_detection(self):
        self.assertEqual(platform_of("https://www.instagram.com/a/"), "instagram")
        self.assertEqual(platform_of("https://m.facebook.com/page"), "facebook")
        self.assertEqual(platform_of("https://example.com/x"), "unknown")


class HostConfigurationTests(unittest.TestCase):
    def test_only_configured_public_hosts(self):
        self.assertEqual(ALLOWED, {
            "instagram.com", "www.instagram.com",
            "facebook.com", "www.facebook.com", "m.facebook.com",
        })


if __name__ == "__main__":
    unittest.main()
