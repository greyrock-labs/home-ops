# Silo branding

Grey Rock images for the Silo media server, in the style and colors of the Grey Rock Labs badge.
Silo keeps its own copy of what is uploaded; nothing deploys these files.

| Silo branding slot | File |
| --- | --- |
| Logo (wordmark) | `wordmark.png` |
| Logo (icon) | `icon.png` |
| Favicon | `favicon.svg` |
| Sign-in background | `sign-in-background.png` |
| Accent color (Custom) | `#4B8495` |

To change them, edit `generate.py`, run `python3 docs/branding/silo/generate.py` (needs
`google-chrome-stable`), and upload the new files.

- The wordmark is 7:3 because the sidebar shows it at 112x48 px, on dark only.
- The sign-in background is bright, with the tree and house at the sides, because Silo puts a 70%
  dark layer and a centered card over it.
