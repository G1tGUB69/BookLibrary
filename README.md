# Book Library

A Windows app that turns folders full of ebooks into a searchable library, with covers, authors,
publishers, editions, tags, mindmaps and a duplicate finder. It runs on your PC and opens in your browser.

![Cover grid](docs/screenshots/covers.jpg)

## Features

- **Reads your folders or drives**, network drives included. It lists PDF, EPUB, MOBI, AZW, DjVu, CHM,
  CBR/CBZ, DOC/DOCX and RTF files, plus folders of scanned pages (20 pictures or more) and
  audiobook folders. New files are picked up at each start.
- **Finds the ISBN** inside the file (EPUB and MOBI details, the first and last pages of a PDF) or in its name,
  then looks it up online. Without an ISBN, it searches by title and author.
- **Fills in the details**: title, author, publisher, publishing date, edition, language, description.
- **Small flags** show each book's language on the covers, in the list, on the book page and in the language filter
  (the British flag stands for English). No flag means the language is unknown.
- **Covers** come from the book itself; if there is none, or it is only a plain title page, from Open Library.
- **Tags** come from library catalogues, the title, the file's keywords and your folder names. French and English
  subjects are merged ("jeux vidéo" and "computer games" become `video games`).
- **Search and filters**: free text, tags, subject, author, publisher, years, language, format, edition,
  identification status, missing cover or ISBN, duplicates.
- **Mindmaps** from any subject, author or publisher.
- **Duplicates**: find copies of the same book and delete the ones you choose.
- **Corrections**: pick the right book from online results, or edit any detail. Your edits are kept.
- **Save and restore**: keep the whole library and its covers in one ZIP file, or save a single cover.
- **Export** the list to CSV (opens in Excel).

### Covers

![Small covers](docs/screenshots/small-covers.jpg)

The **Size** slider makes the covers smaller, to see more books at once, or bigger. The smallest sizes show only the
pictures; point at one to see its title and author. The size is remembered.

### List

![List with column filters](docs/screenshots/list.jpg)

Each column has its own filter: title, author, publisher, year, edition, ISBN, format (PDF, EPUB, MOBI…) and status. They
work together, ignore accents and capitals, and accept several words in any order. For the year, type `2010`, a range such
as `2005-2010`, `2005-` (from 2005) or `-1990` (up to 1990).

**Author**, **publisher**, **year** and **edition** also open a drop-down list, with the number of books for each choice.
Click to choose one, or type to shorten the list. It only offers what your other filters leave.

The filters stay on when you switch to covers or the mindmap; click a filter's ✕ above the books to remove it.

### Sort and letters

![Books by first letter, some folded](docs/screenshots/letters.jpg)

**Sort** orders the covers and the list by title, author, publisher, date, size or date added. By title, author or publisher,
the books are separated by first letter: `#`, `A`, `B`, `C`… with the number of books in each. `#` is for names starting
with a digit or a symbol. Authors go by surname, and titles skip a leading "The", "A", "Le", "La" and so on.

Click a letter to fold or unfold it. **Fold all** leaves only the letters: open the one you want.

### Search by tags

Type `#` in the search box to pick a tag. Pick several to narrow down, or tick **Match any selected tag** to widen.
Tags also work with ordinary words: `#programming python`.

![Tag search](docs/screenshots/tag-search.jpg)

### Mindmap

Click a branch to open it: each level narrows down the books of the one before, down to the books themselves.
Right-click a branch to put it in the centre, or type a subject in **Centre on**. The map follows the current
filters and can be saved as an SVG picture.

![Mindmap](docs/screenshots/mindmap.jpg)

### Book page

Open a file, show it in its folder, delete it, or jump to other books by the same author, publisher or tag.

![Book page](docs/screenshots/book.jpg)

Go to the **previous or next book** with the arrows beside the page or the left and right arrow keys. They follow the list
as you filtered and sorted it, and go round from the last book to the first.

**Subjects and tags** can be added and removed right there: type one and press Enter (use `;` between several), or click ×
to remove one. Names already in your library are suggested. Your changes stay after a new scan, and after choosing another
record with **Find the right book**.

**Delete…** next to a file removes that file after you confirm. If it is the book's only copy, the question says so.
Folders of pictures or audio cannot be deleted from here.

### Duplicates

Four kinds are listed separately: identical copies, different files of the same book, possible different editions,
and the same book in other formats.

![Duplicates](docs/screenshots/duplicates.jpg)

- Nothing is ticked for you. **Tick identical copies in** ticks a whole folder's copies when the same file
  also exists in another folder.
- **Format** shows only the books that have a PDF, EPUB, MOBI and so on. **Tick by format** ticks the files for you:
  *Keep EPUB* ticks the other formats of every listed book that has an EPUB, and *Remove MOBI* ticks the MOBI files of
  books that also exist in another format. Only the books currently listed are affected, and possible different editions are skipped.
- One copy of each book always stays, and the exact list of files is shown before anything is deleted.
- An "identical" copy is recognised by its name and size; samples of its contents are compared with the copy
  you keep just before deleting. If they differ, the file is left alone.
- On the PC's own disks, files go to the Recycle Bin. On a NAS, they go to its `#recycle` folder only if the
  NAS has that turned on. The result tells you which happened.

Deleting, here or on a book's page, is the only thing that changes your book folders. Everything else only reads them.

### Save and restore

![Save and restore menu](docs/screenshots/menu.jpg)

**Menu > Save library & images (ZIP)** downloads one file with:

- `images/`: every cover, named after its book;
- `books.csv`: the list, which opens in Excel;
- `library.db` and `settings.json`: what the app needs to restore the library (your Google key is left out).

**Menu > Restore a saved library** puts the list, your edits and the covers back, on this PC or another one. Stop any
running scan first. The library you had before is saved in `data\backups` each time. Folder settings are not restored; set them
in **Menu > Settings**. Your book files are neither included in the ZIP nor changed.

**Save cover** on a book's page downloads that cover alone.

## Install and run

You need Windows and [Python](https://www.python.org/) 3.10 or newer.

Double-click **Book Library.bat**. The first time, it offers to install the two packages it needs (PyMuPDF and Pillow);
click **Yes**. To install them yourself instead, run this in the app's folder:

```powershell
py -m pip install -r requirements.txt
```

To close the app, use **Menu > Quit Book Library**.

The folders to read are set in **Menu > Settings**, one per line (default: `\\gub_nas\2_BOOKS`). The first scan of a
large library on a network drive takes a while, because every book is opened and online catalogues are asked politely.
You can use the library meanwhile, or stop and carry on later.

## How sure is it?

| Label | Meaning |
|---|---|
| ISBN confirmed | The ISBN was read in the file, and the catalogue's title or author agrees |
| Matched by title | Found by title and author; your file may be another edition |
| To check | There is an ISBN in the file, but the catalogue does not know it or gives another title |
| Not identified | Nothing convincing was found; details come from the file and its name |
| Set by you | You picked the right book yourself |

Scanned PDFs have no readable text, so an ISBN printed in them cannot be found.
**Menu > Look up unidentified books again** retries the last two kinds of automatic result.

## Online sources

[Open Library](https://openlibrary.org/developers/api) and the
[BnF general catalogue](https://api.bnf.fr/fr/api-sru-catalogue-general) are used without an account.
[Google Books](https://developers.google.com/books) is optional and needs a free API key, set in Settings.
Only ISBNs, titles and author names are sent; files never leave your PC.

## Change subjects and tags

`blib/topics.json` holds the names given to your folders (`folders`), the tags that are merged (`aliases`; an empty
name drops the tag) and the words that add a tag (`keywords`). Restart the app, and the next scan applies your changes.

## Where data is kept

The database, covers and settings (including the Google key) are in `data\` next to the app, which git ignores.
The app answers only to this PC (`127.0.0.1:8765`). Set `BOOKLIBRARY_PORT` or `BOOKLIBRARY_DATA` to change the port
or the data folder.

## Tests

```powershell
py -m unittest discover -s tests
```

## Project layout

```text
app.pyw              starts the server and opens the browser
blib/library.py      database, scanning, background work
blib/extract.py      reads details, text and covers from files
blib/names.py        understands file names
blib/isbn.py         finds and checks ISBNs
blib/online.py       Open Library, BnF and Google Books, and choosing the right match
blib/tags.py         subjects and tags (with topics.json)
blib/duplicates.py   finds and deletes duplicates
blib/backup.py       saves and restores the library
blib/server.py       local web server
web/                 the interface
tests/               unit tests
```
