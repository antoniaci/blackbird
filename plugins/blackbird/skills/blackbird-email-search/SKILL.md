---
name: blackbird-email-search
description: Search for public accounts linked to an email address with the Blackbird CLI. Use when running an email search, searching a list of emails from a file, combining email and username searches, limiting email sites with --filter or --no-nsfw, or explaining what an email search checks.
---

# Email searches with Blackbird

Blackbird checks whether an email address is linked to an account on the sites in `data/email-data.json`. That list is much smaller than the username list, so email searches finish quickly and may return few results.

## Responsible use

- Only search email addresses that belong to you, or that you are authorized to investigate. The project disclaimer says not to use it without permission.
- A match only shows that an account is linked to the address on that site. It does not prove who controls the account, so results need to be checked by hand.
- Don't use results to harass, stalk, dox or profile people.

## Searches

Run commands from the repository root.

```bash
python blackbird.py --email johndoe@example.com
python blackbird.py --email first@example.com second@example.com
python blackbird.py --email-file emails.txt   # one email per line
```

Short forms: `-e` for `--email`, `-ef` for `--email-file`.

Usernames and emails can be searched in the same run. Username checks run first, then email checks.

```bash
python blackbird.py --username johndoe --email johndoe@example.com
```

## Limiting the sites checked

```bash
python blackbird.py --email johndoe@example.com --filter "cat=social"
python blackbird.py --email johndoe@example.com --filter "name=Gravatar"
python blackbird.py --email johndoe@example.com --no-nsfw
```

The same `--filter` syntax as username searches applies: properties `name`, `cat`, `uri_check`, `e_code`, `e_string`, `m_string`, `m_code`; operators `=`, `~`, `>`, `<`, `>=`, `<=`, `!=`; joined with `and` or `or`. If no site matches, Blackbird exits with an error.

`--no-nsfw` removes sites in the `xx NSFW xx` category.

## Notes

- Some sites receive a transformed form of the address, for example a SHA-256 hash for Gravatar. The site list handles this.
- `--permute` and `--permuteall` only apply to usernames and require `--username`.
- `--verbose`, `--timeout`, `--max-concurrent-requests`, `--proxy` and `--no-update` work the same as for username searches.

To save results, see the `blackbird-results` skill.
