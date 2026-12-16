---
name: blackbird-username-search
description: Search for public accounts by username with the Blackbird CLI. Use when running a username search, searching a list of usernames, generating username permutations with --permute or --permuteall, limiting the sites checked with --filter or --no-nsfw, or adjusting --timeout, --proxy and --max-concurrent-requests.
---

# Username searches with Blackbird

Blackbird checks whether a username exists on sites listed in the WhatsMyName data. It downloads that list into `data/wmn-data.json` on first run, unless `--no-update` is given.

## Responsible use

- Only search usernames that belong to you, or that you are authorized to investigate (for example your own accounts, a client engagement, or an approved security review). The project disclaimer says not to use it without permission.
- A match only means an account with that name exists on the site. It does not prove the account belongs to the same person. Check results by hand before drawing conclusions.
- Don't use results to harass, stalk, dox or profile people.
- Keep request volume reasonable, and don't raise concurrency just to hit sites harder.

## Setup

Run commands from the repository root, because Blackbird reads `data/` and writes `logs/` and `results/` relative to the current directory.

```bash
git clone https://github.com/p1ngul1n0/blackbird
cd blackbird
pip install -r requirements.txt
python blackbird.py --help
```

## Searches

```bash
python blackbird.py --username johndoe
python blackbird.py --username johndoe janedoe   # several usernames, checked one after another
python blackbird.py --username-file usernames.txt  # one username per line
```

Short forms: `-u` for `--username`, `-uf` for `--username-file`.

Found accounts are printed with the site name and profile URL. When Blackbird has metadata extraction rules for a site, details such as name, bio, avatar or location are printed under the result.

## Permutations

`--permute` and `--permuteall` need two or more username parts passed to `--username`. They replace the list of usernames with the generated variations.

```bash
python blackbird.py --username balestek 86 --permute
python blackbird.py --username balestek 86 --permuteall
```

- `--permute` combines the parts in every order, joined with nothing, `_`, `-` or `.`, and also adds a leading or trailing `_` to the unseparated combinations.
- `--permuteall` does the same and also includes each single part on its own and with a leading or trailing `_`.
- A single part produces no variations. Parts are lower-cased.

Permutations multiply the number of searches, so only use them when the user asks for variations of their own or an authorized identifier.

## Limiting the sites checked

```bash
python blackbird.py --username johndoe --filter "cat=social"
python blackbird.py --username johndoe --filter "name~Mastodon"
python blackbird.py --username johndoe --filter "name=Instagram"
python blackbird.py --username johndoe --no-nsfw
```

Filter properties: `name`, `cat`, `uri_check`, `e_code`, `e_string`, `m_string`, `m_code`. Operators: `=`, `~` (contains), `>`, `<`, `>=`, `<=`, `!=`. Conditions can be joined with `and` or `or` and are evaluated left to right. Values can't contain spaces. If no site matches the filter, Blackbird prints an error and exits.

`--no-nsfw` removes sites in the `xx NSFW xx` category.

## Other options

| Option | Effect |
| --- | --- |
| `-v`, `--verbose` | Also print sites where the account was not found |
| `--timeout N` | Seconds to wait for each HTTP request (default 30) |
| `--max-concurrent-requests N` | Maximum concurrent requests (default 30) |
| `--proxy URL` | Route HTTP requests through a proxy, e.g. `http://myproxy:9090` |
| `--no-update` | Skip the WhatsMyName list update check |
| `--about` | Print about information and exit |

To save results, see the `blackbird-results` skill.
