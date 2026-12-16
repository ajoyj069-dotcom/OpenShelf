import unittest

from app.main import (
    MAX_CONCURRENT, MAX_FILE_SIZE_MB, MAX_ITEMS_PER_JOB, MAX_QUEUED_JOBS,
    MEDIA_TYPES, QUALITY_PRESETS, build_ytdlp_args,
)


class CapsTests(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(MAX_CONCURRENT, 1)
        self.assertEqual(MAX_ITEMS_PER_JOB, 25)
        self.assertGreaterEqual(MAX_QUEUED_JOBS, 1)
        self.assertGreaterEqual(MAX_FILE_SIZE_MB, 1)

    def test_quality_presets_are_fixed(self):
        self.assertEqual(set(QUALITY_PRESETS), {"best", "1080p", "720p"})

    def test_media_types(self):
        self.assertEqual(MEDIA_TYPES, {"photos", "videos"})


class CommandSafetyTests(unittest.TestCase):
    def test_no_user_supplied_cli_options(self):
        args = build_ytdlp_args("https://www.instagram.com/x/", "/tmp/out", "720p", ["photos"])
        self.assertEqual(args[0], "yt-dlp")
        self.assertIn("--match-filter", args)
        self.assertIn("duration <= 3600", args)
        self.assertNotIn("--exec", args)
        self.assertNotIn("--cookies", args)
        self.assertNotIn("--cookies-from-browser", args)

    def test_photos_filter(self):
        args = build_ytdlp_args("https://www.instagram.com/x/", "/tmp/out", "best", ["photos"])
        filt = args[args.index("--match-filter") + 1]
        self.assertIn("vcodec = 'none'", filt)

    def test_videos_filter(self):
        args = build_ytdlp_args("https://www.instagram.com/x/", "/tmp/out", "best", ["videos"])
        filt = args[args.index("--match-filter") + 1]
        self.assertIn("vcodec != 'none'", filt)

    def test_quality_format_preset(self):
        args = build_ytdlp_args("https://www.instagram.com/x/", "/tmp/out", "1080p", ["videos"])
        self.assertIn("height<=1080", args[args.index("-f") + 1])

    def test_bounded_playlist_items(self):
        args = build_ytdlp_args("https://www.instagram.com/x/", "/tmp/out", "best", ["photos"])
        i = args.index("--playlist-items")
        self.assertEqual(args[i + 1], f"1:{MAX_ITEMS_PER_JOB}")

    def test_best_has_no_format_restriction(self):
        args = build_ytdlp_args("https://www.instagram.com/x/", "/tmp/out", "best", ["videos"])
        self.assertNotIn("-f", args)


if __name__ == "__main__":
    unittest.main()
