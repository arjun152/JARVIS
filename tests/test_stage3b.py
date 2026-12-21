import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

from automation import actions, files, screen
from core import config


class FileTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp()).resolve()
        for name in ("Documents", "Desktop"):
            (self.home / name).mkdir()
        self.fs = files.FileSpace(self.home)

    def test_known_folder_and_absolute_paths(self):
        self.assertEqual(self.fs.resolve("documents/a.txt"), self.home / "Documents" / "a.txt")
        self.assertEqual(self.fs.resolve("Desktop\\x\\y"), self.home / "Desktop" / "x" / "y")
        self.assertEqual(self.fs.resolve(str(self.home / "Documents")), self.home / "Documents")

    def test_rejects_escapes_and_ambiguity(self):
        for bad in ["documents/../../etc", "/etc/passwd", "notes.txt", "", "~", str(self.home),
                    "documents/../.."]:
            with self.assertRaises(files.FileError, msg=bad):
                self.fs.resolve(bad)

    def test_appdata_blocked(self):
        with self.assertRaises(files.FileError):
            self.fs.resolve(str(self.home / "AppData" / "Roaming" / "Jarvis" / "config.json"))

    def test_name_validation(self):
        for bad in ["a<b", "con", "nul.txt", "x?", "", "..", "trail.", 'q"q']:
            with self.assertRaises(files.FileError, msg=bad):
                files.check_name(bad)
        self.assertEqual(files.check_name(" report 1.txt "), "report 1.txt")

    def test_newfolder_and_newfile(self):
        self.assertIn("Created folder", self.fs.newfolder("documents/Notes/2026"))
        self.assertIn("5 byte", self.fs.newfile("documents/Notes/a.txt", "hello"))
        self.assertEqual((self.home / "Documents/Notes/a.txt").read_text(), "hello")
        with self.assertRaises(files.FileError):       # never overwrite
            self.fs.newfile("documents/Notes/a.txt", "again")
        with self.assertRaises(files.FileError):       # missing parent is not auto-created
            self.fs.newfile("documents/nope/b.txt", "x")
        with self.assertRaises(files.FileError):
            self.fs.newfolder("documents/Notes")
        with self.assertRaises(files.FileError):
            self.fs.newfolder("documents/bad|name")

    def test_list_find_read(self):
        self.fs.newfolder("documents/Notes")
        self.fs.newfile("documents/Notes/Plan.txt", "line1\nline2")
        self.assertIn("Plan.txt", self.fs.listfiles("documents/Notes"))
        self.assertIn("[folder] Notes", self.fs.listfiles("documents"))
        self.assertIn("Plan.txt", self.fs.findfile("plan", "documents"))
        self.assertIn("Plan.txt", self.fs.findfile("*.txt", "~"))
        self.assertIn("Nothing matching", self.fs.findfile("zzz", "documents"))
        self.assertIn("line2", self.fs.readfile("documents/Notes/Plan.txt"))
        (self.home / "Documents" / "bin.dat").write_bytes(b"ab\x00cd")
        with self.assertRaises(files.FileError):
            self.fs.readfile("documents/bin.dat")

    def test_rename_move_copy(self):
        self.fs.newfile("documents/a.txt", "data")
        self.fs.renamefile("documents/a.txt", "b.txt")
        self.assertTrue((self.home / "Documents/b.txt").exists())
        self.assertFalse((self.home / "Documents/a.txt").exists())
        with self.assertRaises(files.FileError):
            self.fs.renamefile("documents/b.txt", "folder/evil.txt")
        self.fs.movefile("documents/b.txt", "desktop")           # into a folder
        self.assertTrue((self.home / "Desktop/b.txt").exists())
        self.fs.copyfile("desktop/b.txt", "documents/copy.txt")  # to a new name
        self.assertEqual((self.home / "Documents/copy.txt").read_text(), "data")
        self.assertTrue((self.home / "Desktop/b.txt").exists())
        with self.assertRaises(files.FileError):                 # destination exists
            self.fs.copyfile("desktop/b.txt", "documents/copy.txt")

    def test_main_folders_protected_and_no_self_move(self):
        for call in (lambda: self.fs.renamefile("documents", "Docs"),
                     lambda: self.fs.movefile("desktop", "documents")):
            with self.assertRaises(files.FileError):
                call()
        self.fs.newfolder("documents/A")
        with self.assertRaises(files.FileError):
            self.fs.movefile("documents/A", "documents/A/inner")


class PngTests(unittest.TestCase):
    def decode(self, png):
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        pos, idat, header = 8, b"", None
        while pos < len(png):
            size, = struct.unpack(">I", png[pos:pos + 4])
            kind, body = png[pos + 4:pos + 8], png[pos + 8:pos + 8 + size]
            crc, = struct.unpack(">I", png[pos + 8 + size:pos + 12 + size])
            self.assertEqual(crc, zlib.crc32(kind + body) & 0xFFFFFFFF)
            if kind == b"IHDR":
                header = struct.unpack(">IIBBBBB", body)
            if kind == b"IDAT":
                idat += body
            pos += 12 + size
        return header, zlib.decompress(idat)

    def test_roundtrip_colours(self):
        w, h = 3, 2
        pixels = bytes([255, 0, 0, 255,   0, 255, 0, 255,   0, 0, 255, 255,     # B,G,R,A row 1
                        10, 20, 30, 255,  40, 50, 60, 255,  70, 80, 90, 255])    # row 2
        header, raw = self.decode(screen.encode_png(w, h, pixels))
        self.assertEqual(header, (3, 2, 8, 2, 0, 0, 0))
        self.assertEqual(raw[0], 0)
        self.assertEqual(raw[1:10], bytes([0, 0, 255,  0, 255, 0,  255, 0, 0]))   # RGB of row 1
        self.assertEqual(raw[11:20], bytes([30, 20, 10,  60, 50, 40,  90, 80, 70]))

    def test_size_mismatch_and_uniform(self):
        with self.assertRaises(screen.ScreenError):
            screen.encode_png(2, 2, b"\x00" * 5)
        self.assertTrue(screen.is_uniform(bytes([1, 2, 3, 255]) * 5000))
        varied = bytearray(bytes([1, 2, 3, 255]) * 5000)
        varied[4 * 997:4 * 997 + 4] = bytes([9, 9, 9, 255])
        self.assertFalse(screen.is_uniform(bytes(varied)))

    def test_bigger_image(self):
        w, h = 200, 100
        header, raw = self.decode(screen.encode_png(w, h, bytes([7, 8, 9, 255]) * (w * h)))
        self.assertEqual(len(raw), h * (w * 3 + 1))


class RegistryTests(unittest.TestCase):
    def setUp(self):
        cfg = config.load(Path(tempfile.mkdtemp()) / "c.json")
        self.reg = actions.build_registry(cfg)

    def test_new_tools_registered_without_name_clash(self):
        for name in ["newfolder", "newfile", "listfiles", "findfile", "readfile", "renamefile",
                     "movefile", "copyfile", "clipboard", "setclipboard", "screenshot", "move", "close"]:
            self.assertIn(name, self.reg)
        self.assertEqual(self.reg["move"].params[0].name, "x")       # mouse move is untouched
        self.assertEqual(self.reg["renamefile"].risk, "confirm")
        self.assertEqual(self.reg["movefile"].risk, "confirm")

    def test_cli_binding(self):
        kw = actions.bind_cli(self.reg["newfile"], ["documents/n.txt", "hello", "there"])
        self.assertEqual(kw, {"path": "documents/n.txt", "text": "hello there"})
        self.assertEqual(actions.bind_cli(self.reg["newfolder"], ["documents/My", "Notes"]), {"path": "documents/My Notes"})
        self.assertEqual(actions.bind_cli(self.reg["movefile"], ["a", "b"]), {"source": "a", "dest": "b"})
        self.assertEqual(actions.bind_cli(self.reg["findfile"], ["x"]), {"pattern": "x", "folder": ""})
        with self.assertRaises(actions.ToolArgError):
            actions.bind_cli(self.reg["movefile"], ["only-one"])

    def test_errors_become_results_not_crashes(self):
        res = actions.execute(self.reg["readfile"], path="notes.txt")
        self.assertFalse(res.ok)
        self.assertIn("ambiguous", res.message)

    @unittest.skipIf(sys.platform == "win32", "clipboard and screenshot only fail like this off Windows")
    def test_windows_only_tools_fail_cleanly_elsewhere(self):
        for name, kw in [("clipboard", {}), ("screenshot", {})]:
            res = actions.execute(self.reg[name], **kw)          # not Windows here
            self.assertFalse(res.ok)
            self.assertNotIn("Unexpected error", res.message)


if __name__ == "__main__":
    unittest.main()
