---
name: blackbird-results
description: Export and review Blackbird search results. Use when saving results with --pdf, --csv, --json or --dump, finding the output files under results/, running the optional AI analysis with --setup-ai and --ai, or deciding how to interpret and verify the findings.
---

# Blackbird results and exports

## Export options

Add any of these flags to a username or email search:

```bash
python blackbird.py --username johndoe --pdf
python blackbird.py --username johndoe --csv --json
python blackbird.py --email johndoe@example.com --dump
python blackbird.py --pdf --csv --username johndoe --email johndoe@example.com
```

| Flag | Output |
| --- | --- |
| `--pdf` | A PDF report of the found accounts, with profile images when available |
| `--csv` | A CSV with `name` and `url` columns |
| `--json` | A JSON list of the found accounts, including extracted metadata |
| `--dump` | The raw response of each found account, saved as `.html`, `.json` or `.txt` |

## Where files are saved

Exports go to `results/<target>_<MM_DD_YYYY>_blackbird/` in the current directory, one folder per username or email. File names follow `<target>_<MM_DD_YYYY>_blackbird.<ext>`, for example `results/johndoe_12_16_2026_blackbird/johndoe_12_16_2026_blackbird.json`. Dumps go in a `dump_<target>/` subfolder, and PDF profile images in `images_<target>/`. `results/` is gitignored, apart from `results/example.json`.

Exports are only written when at least one account was found.

## AI analysis

```bash
python blackbird.py --setup-ai
python blackbird.py --username johndoe --ai
```

- `--setup-ai` requests a free API key and stores it in `.ai_key.json`. It asks for confirmation because the service registers the IP address for key management and abuse prevention.
- `--ai` asks for consent before sending the names of the sites where the target was found to the Blackbird AI service. Only site names are sent, not the username or email. Let the user answer this prompt; don't confirm it on their behalf without asking.
- Analysis only runs when more than two accounts were found, and is subject to a daily quota.
- The AI summary is also added to PDF exports. Treat it as a rough hint, not a conclusion.

## Reviewing results

- A found account means that name or address exists on the site. Different people can share a username, and sites can return false positives, so each result should be checked by hand.
- Verbose output (`--verbose`) shows which sites did not match, which helps when a result looks wrong.
- Keep exported files private. They can contain personal information, and should only be kept as long as the authorized purpose requires.
