# Pocket ID branding

Grey Rock images for Pocket ID, drawn with the parts and colors of the [Silo set](../silo/README.md),
with the Pocket ID keyhole as the door of the house. Pocket ID keeps its own copy of what is
uploaded; nothing deploys these files.

| Pocket ID branding slot | File | Size | Pocket ID accepts |
| --- | --- | --- | --- |
| Logo, Light | `logo-light.svg` | square vector | SVG, PNG or WebP, at least 256 px wide |
| Logo, Dark | `logo-dark.svg` | square vector | SVG, PNG or WebP, at least 256 px wide |
| Sign-in background | `sign-in-background.webp` | 2560x1920 | JPEG, PNG or WebP, at least 1920 px wide |
| Email logo | `email-logo.png` | 512x512 | PNG or JPEG |
| Favicon | `favicon.svg` | square vector | SVG, PNG or ICO |
| Default profile picture | `default-profile-picture.png` | 512x512 | PNG, JPEG or WebP, square |

Colors, entered with the eyedropper under Settings, Appearance, Colors:

| Color | Dark | Light |
| --- | --- | --- |
| Background | `#0D2029` | `#E4ECEC` |
| Sidebar | `#0A1A22` | `#F3F7F7` |
| Surface | `#07151C` | `#FFFFFF` |
| Primary | `#4B8495` | `#4B8495` |

To change the images, edit `generate.py`, run `python3 docs/branding/pocket-id/generate.py` (needs
`google-chrome-stable`), and upload the new files under Settings, Appearance, Branding.

- The logos are square because Pocket ID fits them in a 24 to 32 px square; the email logo is
  forced to 32x32.
- The sign-in background is cropped around its center: nearly portrait beside the panel, wide
  behind the card. Keep everything that matters in the middle 1440x1440.
- The default profile picture replaces the initials of every user without a picture.
- Background, Sidebar and Surface are saved per mode; the sun and moon switch in the preview picks
  which one is edited. Primary is one color for both, the same as Silo's accent, and Pocket ID
  darkens it slightly on buttons so white text stays readable.
