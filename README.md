# InkReader Books

This is the public shelf for InkReader Pro 0.8. Open **Download books** and tap **Refresh** to see the latest catalog. There is no login or token. Downloaded books remain available offline, and regular file import is unchanged.

See the [current book catalog](catalog.json) for the available titles and editions.

## Preparing an edition

Use Python 3 with the following script. It converts TXT or HTML to EPUB, preserves an existing EPUB byte-for-byte, and updates the catalog for InkReader.

```sh
python tools/prepare_book.py /path/to/Second-Clock.txt --title "Second Clock (Final)" --slug second-clock
```

For a new edition, reuse the slug `second-clock` and change the display title to the new version. Commit the EPUB and catalog together. Keep source manuscripts outside the repo; only the EPUB belongs on the shelf. The script does not upload or run on a timer. Older commits may still contain books removed from the current shelf.
