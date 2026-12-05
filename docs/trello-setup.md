# Trello credentials

The Trello integration needs a **pair** of values: a public API key that
identifies the Power-Up, and a private token that grants access to your
account's boards. The key alone grants nothing; the token alone is useless
without the key. Together they can read *and write* your entire Trello
account, so the token is treated exactly like a password.

## 1. Create a Power-Up

Trello only mints API keys against a Power-Up, even a private one you never
publish.

1. Go to <https://trello.com/power-ups/admin>.
2. Click **New**.
3. Fill in a name (for example `phrase-automation`), pick the Workspace you
   want it to belong to, and give it any URL — `http://localhost` is fine for
   a personal integration.
4. Click **Create**.

## 2. Generate the API key

1. Open the Power-Up you just created.
2. Switch to the **API Key** tab.
3. Click **Generate a new API Key**.
4. Copy the value. This is `TRELLO_API_KEY`.

## 3. Generate the token

1. On that same **API Key** tab, click the **Token** link to the right of the
   key. That opens the standard authorization screen — the same one an end
   user would see.
2. Review the requested permissions and click **Allow**.
3. Trello redirects you to a page showing the token. Copy it. This is
   `TRELLO_API_TOKEN`.

The token generated this way never expires and carries read/write scope. To
mint one with different settings you can build the authorize URL yourself:

```
https://trello.com/1/authorize?expiration=never&scope=read,write&response_type=token&name=phrase-automation&key=YOUR_API_KEY
```

Swap `expiration=never` for `1day`/`30days` if you would rather the
credential ages out, and drop `write` from `scope` for a read-only mirror.

## 4. Store them

Create a `.env` in the repository root:

```sh
cp .env.example .env
$EDITOR .env
```

```
TRELLO_API_KEY=your_key_here
TRELLO_API_TOKEN=your_token_here
```

`.env` is already covered by `.gitignore` (line 119), and nothing env-shaped
is tracked in this repository — verify at any time with:

```sh
git check-ignore -v .env && git ls-files | grep -i '\.env'
```

The first command must print the ignore rule; the second must print nothing.

An exported shell variable always beats the file, so
`TRELLO_API_TOKEN=... pa ...` works for one-off overrides without editing
anything.

## 5. Confirm they work

```sh
python -c "
from src.trello_client import TrelloClient
r = TrelloClient().verify()
print(r.status, r.data or r.detail)
"
```

`ok` plus your username means both values are good. Other outcomes:

| Status | Meaning |
| --- | --- |
| `no_key` | One or both variables are missing — `.env` not found or misspelled name. |
| `unauthorized` | The token was revoked, or it does not match the key it was minted against. |
| `rate_limited` | Too many calls; the client already retries with backoff. |
| `request_failed` | No network route to `api.trello.com`. |

## Rotating or revoking

Revoke a token at <https://trello.com/my/account> under **Applications**, or
regenerate the key from the Power-Up's **API Key** tab. Regenerating the key
invalidates every token minted against it, so you will need to redo step 3.

**If a token is ever pasted into a chat log, a terminal recording, an issue,
or any other shared surface, revoke it immediately.** Rotation is cheap;
assuming a leaked credential is harmless is not.
