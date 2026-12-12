# Vendored files

Served from the container, so the page loads nothing from the internet. Do not edit these
files; to update one, download the new pinned version from the source below, replace the
file, update the references in `templates/base.html` and `static/app.css`, and update this
table.

| File | Project | Version | Licence | Source | SHA-256 |
|---|---|---|---|---|---|
| `bootstrap.min.css` | Bootstrap | 5.3.9 | MIT (notice in the file header) | https://cdn.jsdelivr.net/npm/bootstrap@5.3.9/dist/css/bootstrap.min.css | `9caac977a0af0c2229abd397eee3345899c4020da2a1a0b711c1cc543fe3719d` |
| `htmx-2.0.11.min.js` | htmx | 2.0.11 | Zero-Clause BSD, `htmx-2.0.11.LICENSE` | https://registry.npmjs.org/htmx.org/-/htmx.org-2.0.11.tgz | `d6fdc75f204e6bdefa99b69bf1e6d4ac69b8a364f77929f45c13476b4000f717` |
| `htmx-2.0.11.LICENSE` | htmx | 2.0.11 | Zero-Clause BSD | https://registry.npmjs.org/htmx.org/-/htmx.org-2.0.11.tgz | `d3d2456f76414f2456104660ebd65aff1c04cd7966b942bdabd63f3cdb316a38` |
| `fonts/inter-5.3.1-latin-400.woff2` | Inter | 5.3.1 | SIL Open Font License 1.1, `fonts/inter-5.3.1.LICENSE` | https://registry.npmjs.org/@fontsource/inter/-/inter-5.3.1.tgz | `8909904ab6c872eb994093482a88a28eca2cd95912d7b6fecd72103b0dc07edc` |
| `fonts/inter-5.3.1-latin-500.woff2` | Inter | 5.3.1 | SIL Open Font License 1.1, `fonts/inter-5.3.1.LICENSE` | https://registry.npmjs.org/@fontsource/inter/-/inter-5.3.1.tgz | `f3779f1efccc4bdcdf9c0a02ab95bf6bd092ed09c48c08cedc725889edd1d19f` |
| `fonts/inter-5.3.1-latin-600.woff2` | Inter | 5.3.1 | SIL Open Font License 1.1, `fonts/inter-5.3.1.LICENSE` | https://registry.npmjs.org/@fontsource/inter/-/inter-5.3.1.tgz | `f9a06e79cd3a2a20951c0f0e28f66dd0e6d3fda73911d640a2125c8fcb78f21a` |
| `fonts/inter-5.3.1-latin-700.woff2` | Inter | 5.3.1 | SIL Open Font License 1.1, `fonts/inter-5.3.1.LICENSE` | https://registry.npmjs.org/@fontsource/inter/-/inter-5.3.1.tgz | `6f56409fd3d64bb85f7d070bce20749db2d66b6d63cec586cc22d1c761be2491` |
| `fonts/inter-5.3.1.LICENSE` | Inter | 5.3.1 | SIL Open Font License 1.1 | https://registry.npmjs.org/@fontsource/inter/-/inter-5.3.1.tgz | `3b0a5fca3d17942cde889069889dedbbbd075e9b599968c82a95f4d944e9b345` |

The latin subset covers Latin-1, including æ, ø and å. Bootstrap's JavaScript is not
vendored: Whisper uses the native `<dialog>` and htmx.

The icons in `templates/_icons.html` are path data copied from Lucide (https://lucide.dev),
ISC licence; some of them derive from Feather, MIT licence. Both notices are in
`templates/_icons.LICENSE`, copied from https://github.com/lucide-icons/lucide/blob/main/LICENSE.
