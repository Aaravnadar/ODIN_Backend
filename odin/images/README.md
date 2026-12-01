# ODIN site images

The images the ODIN Diagnostics website shows. They are content, so the frontend
keeps no copy: a page loads each one from `GET /api/odin/image?name=<file name>`.
This folder is outside `static/`, so that route is the only address they have.

Each file comes from an image on <https://odin-diagnostics.com/>, used with ODIN's
agreement. The two logos and the site icon are the original files. The other
four are smaller copies, because the originals are between 1.5 and 4.4 MB each.

| File | From the current site | Shows |
| --- | --- | --- |
| `logo-dark.svg` | `/images/logo/Odin-With-Text-Black.svg` | The ODIN mark and name in black, for light backgrounds |
| `logo-light.svg` | `/images/logo/Odin-With-Text-White.svg` | The ODIN name in white with the mark in black |
| `site-icon.png` | `/android-chrome-192x192.png` | The ODIN mark in black on white, 192 pixels square. The original site's manifest icon, used here for the browser's tab |
| `hero-headset-lens.webp` | `/images/hero/vr_green.png` | A close view of a headset lens in green light. The original site puts it behind the opening text of its home page |
| `product-headset.jpg` | `/images/capabilities/V3_ODIN2.jpg` | The ODIN headset |
| `eye-tracking.webp` | `/images/eyetracking/EyeOpen.gif` | Two eyes opening. It plays once and rests on the open eyes |
| `partner-evonexus.png` | `/images/about/evo_nexus.png` | The EvoNexus logo in white, on a clear background |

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
- There are no team photos. ODIN's team asked not to be listed on the site, so
  their photos were taken out (issue 12).
- `eye-tracking.webp` is on no page today: the how it works page shows the lens
  photo in its place. It is kept on purpose, so a page can use it again, and the
  check below names it as the one image allowed to sit unused.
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
