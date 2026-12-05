# InkReader Books

Private EPUB library for InkReader Pro 0.7 and later. The app’s **Download books** menu reads `catalog.json` from this repository. Downloaded books remain available offline. Local import still works.

## Connect InkReader

1. [Create a fine-grained GitHub token](https://github.com/settings/personal-access-tokens/new?name=InkReader&contents=read). Select only this repository, grant **Contents: Read-only**, and set an expiration.
2. In InkReader, select **Download books → Connect / manage GitHub**. Paste the token there, not in chat or a commit.
3. Tap **Download** next to a book. **Refresh** checks for updates.

## Publishing

Keep one stable `books/<slug>.epub` per title. Update the EPUB and its catalog entry in the same commit. Set the entry’s SHA-256 to the exact file bytes. Keep drafts, notes and credentials out of this repository.
