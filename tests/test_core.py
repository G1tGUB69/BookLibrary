import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from blib import backup, duplicates, extract, isbn, library, names, online, server, tags  # noqa: E402


def setUpModule():
    # Tests never go online: every catalogue answers "nothing found".
    patcher = mock.patch.object(online, "fetch", return_value=None)
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


class Isbn(unittest.TestCase):
    def test_valid_and_convert(self):
        self.assertEqual(isbn.to13("0-7506-6077-5"), "9780750660778")
        self.assertEqual(isbn.to13("978-0-7506-6077-8"), "9780750660778")
        self.assertIsNone(isbn.to13("9780750660779"))

    def test_find(self):
        self.assertEqual(isbn.find("ISBN-13: 978-0\u2011750\u20116607\u20117-8 (pbk)"), ["9780750660778"])
        self.assertEqual(isbn.find("ISBN 0 7506 6077 5"), ["9780750660778"])
        self.assertEqual(isbn.find("phone 0750660775"), [])


class Names(unittest.TestCase):
    CASES = [
        ("Situational Game Design by Brian Upton (z-lib.org)", "Situational Game Design", ["Brian Upton"], None, ""),
        ("How Designers Think - The Design Process Demystified (Architecture) 4th ed - B. Lawson (Architectural Press, 2005) BBS", None, ["B. Lawson"], 2005, "4"),
        ("Adam Kramarzewski, Ennio De Nucci - Practical Game Design (2018, Packt Publishing) - libgen.li", "Practical Game Design", ["Adam Kramarzewski", "Ennio De Nucci"], 2018, ""),
        ("Que Sais-Je - L'art-therapie - Klein Jean-Pierre", "L'art-therapie", ["Jean-Pierre Klein"], None, ""),
        ("Game Design - Theory & Practice", "Game Design - Theory & Practice", [], None, ""),
        ("Level Design  Concept, Theory, and Practice by Kremers, Rudolf (z-lib.org)", None, ["Rudolf Kremers"], None, ""),
        ("The Game Narrative Toolbox [2e ed] - Tobias Heussner, Toiya Kristen Finley (2023)", "The Game Narrative Toolbox", ["Tobias Heussner", "Toiya Kristen Finley"], 2023, "2"),
        ("The.Nature.of.Design.eBook-EEn - D. Orr (Oxford, 2002)", "The Nature of Design", ["D. Orr"], 2002, ""),
        ("Artbook - Deus Ex Mankind - pdf", "Artbook - Deus Ex Mankind", [], None, ""),
        ("Disney Animation-The Illusion of Life[Team Nanban][TPB]", "Disney Animation-The Illusion of Life", [], None, ""),
        ("[eBookBB.com] 100 Deadly Skills", "100 Deadly Skills", [], None, ""),
        ("Embriologia Humana - A. Valdés et al. (Felix Varela, 2010)", "Embriologia Humana", ["A. Valdés"], 2010, ""),
        ("Game.Design.Workshop.2nd.Edition.Feb.2008", None, [], 2008, "2"),
    ]

    def test_parse(self):
        for stem, title, authors, year, edition in self.CASES:
            with self.subTest(stem):
                r = names.parse(stem)
                if title:
                    self.assertEqual(r["title"], title)
                self.assertEqual((r["authors"], r["year"], r["edition"]), (authors, year, edition))


class Tags(unittest.TestCase):
    def test_build(self):
        t = tags.build(["Computer games, design", "Jeux vidéo -- Conception", "General", "nyt:x=2010-01-01"], "Practical Game Design", "", ["Game design"])
        self.assertIn("video games", t)
        self.assertEqual(t.count("game design"), 1)
        self.assertFalse(any("nyt" in x or x == "general" for x in t))

    def test_categories(self):
        self.assertEqual(tags.categories(["#overall#\\x\\a.epub", "_culture\\x\\a.epub"]), ["Culture"])
        self.assertEqual(tags.categories(["a.epub"]), ["Unsorted"])


def info(stem, isbns=(), head="", lang="en"):
    return dict(stem=stem, name=names.parse(stem), title="", authors=[], isbns=list(isbns), head=head, language=lang)


class Matching(unittest.TestCase):
    REC = online._record(title="How designers think", authors=["Bryan Lawson"], isbn="9780750660778", year=2006)

    def test_isbn_confirmed(self):
        with mock.patch.object(online, "ol_by_isbn", return_value=[self.REC]):
            s, r = online.identify(info("How Designers Think - B. Lawson", ["9780750660778"]))
        self.assertEqual((s, r["isbn"]), ("isbn", "9780750660778"))

    def test_isbn_of_another_book_is_not_trusted(self):
        with mock.patch.object(online, "ol_by_isbn", return_value=[self.REC]), mock.patch.object(online, "search", return_value=[]):
            s, r = online.identify(info("Cooking for beginners - Ann Smith", ["9780750660778"]))
        self.assertEqual(s, "check")
        self.assertEqual(r["title"], "")
        self.assertEqual(r["suggest"]["title"], "How designers think")

    def test_unknown_isbn_is_kept_with_a_title_match(self):
        with mock.patch.object(online, "ol_by_isbn", return_value=[]), mock.patch.object(online, "search", return_value=[self.REC]):
            s, r = online.identify(info("How Designers Think - B. Lawson", ["9781803245157"]))
        self.assertEqual((s, r["isbn"], r["title"]), ("title", "9781803245157", "How designers think"))

    def test_glued_file_name(self):
        rec = online._record(title="Medieval LEGO", authors=["Greyson Beights"], isbn="9780750660778")
        with mock.patch.object(online, "ol_by_isbn", return_value=[rec]):
            self.assertEqual(online.identify(info("medievallego", ["9780750660778"]))[0], "isbn")

    def test_c_sharp_is_not_c_plus_plus(self):
        self.assertLess(names.coverage("C# pour les nuls", "C++ pour les nuls"), 1)

    def test_title_needs_matching_author(self):
        wrong = online._record(title="Practical Game Design", authors=["Lee Sheldon"])
        with mock.patch.object(online, "search", return_value=[wrong]):
            self.assertEqual(online.identify(info("Practical Game Design by Adam Kramarzewski"))[0], "none")
        right = online._record(title="Practical Game Design", authors=["Adam Kramarzewski"])
        with mock.patch.object(online, "search", return_value=[wrong, right]):
            s, r = online.identify(info("Practical Game Design by Adam Kramarzewski"))
        self.assertEqual((s, r["authors"]), ("title", ["Adam Kramarzewski"]))


    def test_author_first_file_name(self):
        rec = online._record(title="Play Matters", authors=["Miguel Sicart"])
        with mock.patch.object(online, "search", return_value=[]), mock.patch.object(online, "ol_search", return_value=[rec]):
            self.assertEqual(online.identify(info("Sicart Miguel - Play Matters")), ("title", rec))


def make_epub(path, title="Le yoga", ident="9782130576105"):
    from PIL import Image
    pic = io.BytesIO()
    Image.new("RGB", (300, 450), (180, 40, 40)).save(pic, "PNG")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="O/c.opf"/></rootfiles></container>')
        z.writestr("O/c.opf", f'''<package xmlns="http://www.idpf.org/2007/opf"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
          <dc:title>{title}</dc:title><dc:creator>Pierre Feuga</dc:creator><dc:language>fr</dc:language><dc:identifier>urn:isbn:{ident}</dc:identifier>
          <meta name="cover" content="c"/></metadata><manifest><item id="c" href="i/c%20v.png" media-type="image/png"/>
          <item id="t" href="t.html" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="t"/></spine></package>''')
        z.writestr("O/i/c v.png", pic.getvalue())
        z.writestr("O/t.html", "<p>Texte</p>")


class Duplicates(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def row(self, rel, data=b"x", book=1, title="Level Design", authors=("Rudolf Kremers",), isbn_="", fp=None):
        p = os.path.join(self.tmp, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
        return dict(book=book, path=p, root=self.tmp, ext=os.path.splitext(p)[1], size=len(data), mtime=0, title=title, authors=list(authors),
                    isbn=isbn_, status="isbn", year=None, edition="", fp=fp or library.fingerprint(p, len(data)))

    def test_grouping(self):
        g = duplicates.groups([self.row("a/x.pdf"), self.row("b/x.pdf"), self.row("c/y.epub", b"yy", 2),
                               self.row("d/other.pdf", b"zz", 3, "Something else", ("Ann Lee",))])
        self.assertEqual([len(x["files"]) for x in g], [3])
        self.assertEqual(g[0]["kind"], "formats")
        self.assertEqual(len({f["same"] for f in g[0]["files"]}), 2)

    def test_volumes_are_not_duplicates(self):
        self.assertEqual(duplicates.groups([self.row("Digest Vol. 1.pdf", b"a", 1), self.row("Digest Vol. 2.pdf", b"bb", 2)]), [])

    def test_delete_rules(self):
        g = duplicates.groups([self.row("a/x.pdf", b"same"), self.row("b/x.pdf", b"same"), self.row("c/x.pdf", b"diff", fp="4:x.pdf")])
        a, b, c = (f["path"] for f in g[0]["files"])
        self.assertRaises(ValueError, duplicates.delete, g, [a, b, c])          # one must stay
        self.assertRaises(ValueError, duplicates.delete, g, [a, r"C:\Windows\notepad.exe"])
        self.assertTrue(all(map(os.path.exists, (a, b, c))))
        with mock.patch.object(duplicates, "_remove", side_effect=lambda p: os.remove(p) or "gone"):
            r = duplicates.delete(g, [b, c])
        self.assertEqual([x["ok"] for x in r], [True, False])                   # same name and size, other contents
        self.assertEqual([os.path.exists(p) for p in (a, b, c)], [True, False, True])

    def test_kept_copy_must_exist(self):
        g = duplicates.groups([self.row("a/x.pdf"), self.row("b/x.pdf")])
        a, b = (f["path"] for f in g[0]["files"])
        os.remove(a)
        self.assertRaises(ValueError, duplicates.delete, g, [b])
        self.assertTrue(os.path.exists(b))


class Lib(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "books")
        for d in ("_culture", "#overall#"):
            os.makedirs(os.path.join(self.root, d))
        make_epub(os.path.join(self.root, "_culture", "Le yoga.epub"))
        shutil.copy(os.path.join(self.root, "_culture", "Le yoga.epub"), os.path.join(self.root, "#overall#", "Le yoga.epub"))
        self.lib = library.Library(os.path.join(self.tmp, "data"))
        self.lib.settings["folders"] = [self.root]

    def tearDown(self):
        self.lib.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_scan_read_edit_and_missing(self):
        lib = self.lib
        lib.scan(self.root)
        lib.read_files(1)
        books = lib.books()
        self.assertEqual(len(books), 1)
        b = books[0]
        self.assertEqual((b["copies"], b["isbn"], b["authors"], b["cats"]), (2, "9782130576105", ["Pierre Feuga"], ["Culture"]))
        self.assertTrue(b["cover"] and os.path.exists(lib._cover(b["id"])))
        # Edited fields survive a later lookup.
        lib.edit(b["id"], {"title": "Mon titre", "tags": ["yoga"]})
        with mock.patch.object(online, "identify", return_value=("isbn", online._record(title="Le yoga", publisher="PUF", isbn=b["isbn"]))), mock.patch.object(online, "prefetch"):
            lib.look_up()
        b = lib.books()[0]
        self.assertEqual((b["title"], b["publisher"], b["tags"], b["status"]), ("Mon titre", "PUF", ["yoga"], "isbn"))
        self.assertRaises(ValueError, lib.edit, b["id"], {"tags": "x"})
        # A removed copy goes; an unreachable root changes nothing.
        os.remove(os.path.join(self.root, "#overall#", "Le yoga.epub"))
        lib.scan(self.root)
        self.assertEqual(lib.books()[0]["copies"], 1)
        os.rename(self.root, self.root + "x")
        self.assertTrue(lib.scan(self.root))
        self.assertEqual(len(lib.books()), 1)

    def test_own_tags_and_subjects_stay(self):
        lib = self.lib
        lib.scan(self.root)
        book = lib.books()[0]["id"]
        lib.edit(book, {"cats": ["Game design", "My shelf"], "tags": ["boss fights"]})
        lib._categories()
        lib.update(book, stage=2)
        lib.retag()
        lib.apply(book, {"title": "Another record", "subjects": ["Cooking"]})
        lib.scan(self.root)
        b = lib.get(book)
        self.assertEqual((b["title"], b["cats"], b["tags"]), ("Another record", ["Game design", "My shelf"], ["boss fights"]))
        self.assertRaises(ValueError, lib.edit, book, {"cats": []})

    def test_delete_one_file(self):
        lib = self.lib
        lib.scan(self.root)
        book = lib.books()[0]["id"]
        a, b = (f["path"] for f in lib.files(book))
        self.assertRaises(ValueError, lib.delete_file, book, r"C:\Windows\notepad.exe")
        with mock.patch.object(duplicates, "_remove", side_effect=lambda p: os.remove(p) or "gone"):
            self.assertEqual(lib.delete_file(book, a), {"how": "gone", "left": 1})
            self.assertTrue(os.path.exists(b))
            with mock.patch.object(lib, "thread", mock.Mock(is_alive=lambda: True)):
                lib.progress["phase"] = "Listing files"
                self.assertRaises(ValueError, lib.delete_file, book, b)
                lib.progress["phase"] = "Looking books up online"
                self.assertEqual(lib.delete_file(book, b)["left"], 0)
        self.assertEqual(lib.books(), [])

    def test_offline_is_retried(self):
        self.lib.scan(self.root)
        self.lib.read_files(1)
        with mock.patch.object(online, "identify", side_effect=online.Offline("down")), mock.patch.object(online, "prefetch"):
            self.assertTrue(self.lib.look_up())
        self.assertEqual(self.lib.books()[0]["stage"], 1)

    def test_save_and_restore(self):
        lib = self.lib
        lib.scan(self.root)
        lib.read_files(1)
        book = lib.books()[0]["id"]
        lib.edit(book, {"title": 'Yoga: "un" / deux'})
        lib.settings["google_key"] = "SECRET"
        saved = os.path.join(self.tmp, "saved.zip")
        backup.save(lib, saved)
        with zipfile.ZipFile(saved) as z:
            self.assertIn(f"images/Yoga un deux [{book}].jpg", z.namelist())
            self.assertNotIn("SECRET", z.read("settings.json").decode())
        with open(lib._cover(book), "rb") as f:
            picture = f.read()
        lib.edit(book, {"title": "Changed"})
        os.remove(lib._cover(book))
        for bad in (b"not a zip", b""):                      # a wrong file changes nothing
            p = os.path.join(self.tmp, "bad.zip")
            with open(p, "wb") as f:
                f.write(bad)
            self.assertRaises(ValueError, backup.restore, lib, p)
        self.assertEqual(lib.books()[0]["title"], "Changed")
        before = backup.restore(lib, saved)
        self.assertEqual(lib.books()[0]["title"], 'Yoga: "un" / deux')
        with open(lib._cover(book), "rb") as f:
            self.assertEqual(f.read(), picture)
        backup.restore(lib, before)
        self.assertEqual(lib.books()[0]["title"], "Changed")
        self.assertEqual([f for f in os.listdir(lib.dir) if f.startswith("tmp")], [])

    def test_damaged_file(self):
        p = os.path.join(self.root, "bad.pdf")
        with open(p, "wb") as f:
            f.write(b"not a pdf")
        r = extract.extract(p, ".pdf", os.path.join(self.tmp, "c.jpg"))
        self.assertEqual(r["name"]["title"], "bad")

    def test_server_is_local_only(self):
        self.lib.scan(self.root)
        srv = server.serve(self.lib, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        def code(path, data=None, **h):
            try:
                with urllib.request.urlopen(urllib.request.Request(base + path, data, h)) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.read()
        try:
            self.assertEqual(len(json.loads(code("/api/books")[1])["books"]), 1)
            self.assertEqual(code("/api/books", Host="evil.example")[0], 403)
            self.assertEqual(code("/api/stop", b"{}")[0], 403)
            self.assertEqual(code("/../app.pyw")[0], 404)
            book = self.lib.books()[0]["id"]
            hdr = {"X-Book-Library": "1"}
            self.assertEqual(code(f"/api/book/{book}/open", json.dumps({"path": r"C:\Windows\notepad.exe"}).encode(), **hdr)[0], 400)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
