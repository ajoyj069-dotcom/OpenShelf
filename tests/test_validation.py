import unittest
from app.main import validate_url

class URLValidationTests(unittest.TestCase):
    def test_supported_hosts(self):
        self.assertTrue(validate_url("https://www.instagram.com/example/").startswith("https://"))

    def test_rejects_unknown_hosts(self):
        with self.assertRaises(ValueError):
            validate_url("https://example.com/")

    def test_rejects_non_https(self):
        with self.assertRaises(ValueError):
            validate_url("http://x.com/example")

if __name__ == "__main__":
    unittest.main()
