# ODIN site images

The images the ODIN Diagnostics website shows. They are content, so the frontend
keeps no copy: a page loads each one from `GET /api/odin/image?name=<file name>`.
This folder is outside `static/`, so that route is the only address they have.

Each file comes from an image on <https://odin-diagnostics.com/>, used with ODIN's
agreement. The two logos and the site icon are the original files. The others
are smaller copies. The team photos are cropped to a square around the face.

| File | From the current site | Shows |
| --- | --- | --- |
| `logo-dark.svg` | `/images/logo/Odin-With-Text-Black.svg` | The ODIN mark and name in black, for light backgrounds |
| `logo-light.svg` | `/images/logo/Odin-With-Text-White.svg` | The ODIN name in white with the mark in black |
| `site-icon.png` | `/android-chrome-192x192.png` | The ODIN mark in black on white, 192 pixels square. The original site's manifest icon, used here for the browser's tab |
| `hero-headset-lens.webp` | `/images/hero/vr_green.png` | A close view of a headset lens in green light. The original site puts it behind the opening text of its home page |
| `product-headset.jpg` | `/images/capabilities/V3_ODIN2.jpg` | The ODIN headset |
| `eye-tracking.webp` | `/images/eyetracking/EyeOpen.gif` | Two eyes opening. It plays once and rests on the open eyes |
| `eye-tracking-loop.webp` | `/images/eyetracking/EyeOpen.gif` | The same two eyes opening, over and over, as the original does |
| `partner-evonexus.png` | `/images/about/evo_nexus.png` | The EvoNexus logo in white, on a clear background |
| `team-connor-heffler.webp` | `/images/about/connor_heffler_square.JPG` | Connor Heffler, Founder and CEO |
| `team-marina-zellers.webp` | `/images/about/marina_zellers.jpeg` | Marina Zellers, Product Manager |
| `team-connor-fourt.webp` | `/images/about/connor_fourt.jpeg` | Connor Fourt, Software Architect |
| `team-michael-noon.webp` | `/images/about/michael_noon.jpeg` | Michael Noon, Lead Software Engineer |

## What was changed

Size and file type. The lens photo also has a thin line trimmed from its top and bottom edges.

- The lens photo (`hero-headset-lens.webp`) is 1920 pixels wide. The original has a thin grey line along its top edge
  and a white one along its bottom edge. Two rows of pixels are trimmed from the top and six
  from the bottom, out of 2820, so both are gone. It is saved at a high quality setting,
  because a lower one left bands in the dark parts of the picture.
- The headset photo is 1600 pixels wide.
- The eye picture has the same 46 frames and timing as the original GIF, saved as an
  animated WebP at about an eighth of the size. The original loops without end. This
  one plays once, about two seconds, and stops: a page gives a visitor no way to pause
  a moving picture. Only the file's loop count was changed for that (two bytes in its
  ANIM chunk), so the frames are untouched.
- The EvoNexus logo is 600 pixels square.

## Things to know

- The lens photo's original was checked for a credit before it was added. Its embedded
  information holds three dates, all 20 August 2024, and no photographer, copyright or
  license. Ask ODIN where the photo came from. If it is a stock photo, its license has to
  cover this site.
- `logo-light.svg` is ODIN's own file, and its mark is black, so on a dark
  background only the name shows clearly. Ask ODIN for a version with a white mark.
- `eye-tracking.webp` plays once, beside the sign-in form. `eye-tracking-loop.webp` is the same
  file with its loop count set to no end, for the product page (Aarav's choice), which shows
  the still one to a visitor who asked for less motion. It has no pause button.
- The team photos were taken out when ODIN's team asked not to be listed (issue 12). They
  are back because Aarav says the team has since agreed. Take a person's file, row and section out if they
  ask again.
- Two images on the current site are left out. `logo-2.svg` is a leftover logo
  from a website template, not ODIN's. `download (1).png` is a LinkedIn icon.

## Adding an image

Put a web-sized file here with a lowercase name of words joined by hyphens, add
it to the table, and name it in the content (`model/dataconfigs/odin_pages.json`)
or the site basics (`model/dataconfigs/odin_site.json`). The route serves only
`.svg`, `.png`, `.jpg`, `.jpeg`, `.gif` and `.webp` files from this folder
(`model/odin_image.py`), so a file no page names could still be fetched by anyone.
`python scripts/verify/verify_odin_images.py` checks the folder: the names, the
table, that the content names every image, a 1 MB limit on each file, and that an
SVG holds no script and loads nothing from another site. When an image leaves the
content, take its file and its row out too.
