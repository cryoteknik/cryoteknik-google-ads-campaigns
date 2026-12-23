"""Ağ ve kimlik bilgisi gerektirmeyen testler: python -m unittest"""
import json
import tempfile
import unittest
from pathlib import Path

from googleapiclient.discovery import build
from googleapiclient.http import HttpMockSequence

import drive


def service(*responses):
    http = HttpMockSequence([
        ({"status": "200", **h}, b if isinstance(b, bytes) else json.dumps(b)) for h, b in responses
    ])
    return build("drive", "v3", http=http, cache_discovery=False, static_discovery=True), http


class DriveTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_file_id(self):
        for v in ("aB-1_", "https://drive.google.com/file/d/aB-1_/view?usp=x",
                  "https://drive.google.com/drive/u/0/folders/aB-1_?x=1",
                  "https://drive.google.com/open?id=aB-1_"):
            self.assertEqual(drive.file_id(v), "aB-1_")
        with self.assertRaises(drive.DriveError):
            drive.file_id("x' or 1")

    def test_find_pages(self):
        s, _ = service(({}, {"files": [{"id": "1"}], "nextPageToken": "t"}), ({}, {"files": [{"id": "2"}]}))
        self.assertEqual([f["id"] for f in drive.find(s, "q")], ["1", "2"])

    def upload(self, existing):
        path = self.dir / "Müşteri's.csv"
        path.write_text("a,b")
        s, http = service(({}, {"files": existing}), ({"location": "http://up"}, {}),
                          ({}, {"id": "9", "name": path.name}))
        return drive.upload(s, path, "root"), http.request_sequence

    def test_upload_new(self):
        (r, updated), reqs = self.upload([])
        self.assertEqual((r["id"], updated, reqs[1][1]), ("9", False, "POST"))
        self.assertEqual(json.loads(reqs[1][2])["parents"], ["root"])

    def test_upload_existing_updates(self):
        (_, updated), reqs = self.upload([{"id": "7", "mimeType": "text/csv"}])
        self.assertTrue(updated)
        self.assertEqual(reqs[1][1], "PATCH")
        self.assertIn("/files/7", reqs[1][0])

    def test_upload_ambiguous(self):
        with self.assertRaises(drive.DriveError):
            self.upload([{"id": "7", "mimeType": "text/csv"}] * 2)

    def test_download_and_no_overwrite(self):
        meta = ({}, {"id": "1", "name": "../a.txt", "mimeType": "text/plain"})
        s, _ = service(meta, ({"content-range": "bytes 0-2/3"}, b"abc"))
        target = drive.download(s, "1", self.dir)
        self.assertEqual((target.parent, target.read_bytes()), (self.dir, b"abc"))
        self.assertEqual(len(list(self.dir.iterdir())), 1)
        s, _ = service(meta)
        with self.assertRaises(drive.DriveError):
            drive.download(s, "1", self.dir)

    def test_download_exports_sheet(self):
        s, http = service(({}, {"id": "1", "name": "Rapor", "mimeType": drive.GOOGLE_PREFIX + "spreadsheet"}),
                          ({"content-length": "3"}, b"xyz"))
        self.assertEqual(drive.download(s, "1", self.dir).name, "Rapor.xlsx")
        self.assertIn("/export", http.request_sequence[1][0])


if __name__ == "__main__":
    unittest.main()
