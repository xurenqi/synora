"""Offline tests for the candidate. Live navigation is not part of unit CI."""
import os
import unittest
from unittest.mock import patch
from rebuild import dynamic_reader as d

TARGET="https://example.org/public/news"

class ReaderTests(unittest.TestCase):
    def test_public_same_origin_get(self):
        self.assertTrue(d.eligible(TARGET,TARGET,"GET","document"))
        self.assertTrue(d.eligible(TARGET,"https://example.org/static/app.js","GET","script"))
        self.assertTrue(d.eligible(TARGET,"https://example.org/public/items","GET","fetch"))
    def test_blocked_routes(self):
        for url,method,kind in [
            ("https://localhost/a","GET","document"),
            ("https://example.net/a","GET","fetch"),
            (TARGET,"POST","fetch"),
            ("https://example.org/a?q=1","GET","fetch"),
            ("https://example.org/login","GET","document"),
            ("https://example.org/%61","GET","fetch"),
            ("https://example.org/a/../admin","GET","document"),
            (TARGET,"GET","image")]:
            self.assertFalse(d.eligible(TARGET,url,method,kind))
    def test_root_refusal(self):
        with patch.object(d.os,"geteuid",return_value=0):
            with self.assertRaises(PermissionError):d.render(TARGET,None)
    def test_invalid_target_and_deadline(self):
        with patch.object(d.os,"geteuid",return_value=1000):
            with self.assertRaises(ValueError):d.render("https://127.0.0.1/",None)
            with self.assertRaises(ValueError):d.render(TARGET,None,timeout=11)

if __name__=="__main__":unittest.main()
