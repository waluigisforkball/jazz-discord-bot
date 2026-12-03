# Jazz Hands 🎷

Game-day automation for the Utah Jazz Discord. Runs free on GitHub Actions with free data from [balldontlie](https://www.balldontlie.io). There's no server to host and nothing left running.

**Every Jazz game day**
- **Morning (8 AM MT):** a new post in the `#game-day` forum, e.g. `🎷 UTA vs LAL · Dec 5`, with a preview card showing the tip-off in each person's local time, home or road, and both teams' records (overall + home/road). Tagged Home or Away.
- **At the final (checked every 10 min):** a final card in the same thread with the score, quarter-by-quarter linescore and the Jazz's new record. The thread renames itself to `✅ UTA 118–114 LAL · Dec 5` and gets a W or L tag.

**Every Monday:** West standings in `#analytics`, calculated from this season's results (by win %; official tiebreakers aren't applied).

---

## Setup (about 15 minutes)

### 1. Create the bot
1. Go to <https://discord.com/developers/applications> → **New Application** → name it **Jazz Hands**. Upload the avatar as the **App Icon** under **General Information**.
2. **Bot** tab → **Reset Token** → copy it. Treat it like a password.
3. Leave every **Privileged Gateway Intent** OFF. Jazz Hands doesn't read messages.
4. Invite it (replace `APP_ID` with the **Application ID** from General Information):

```
https://discord.com/oauth2/authorize?client_id=APP_ID&scope=bot&permissions=563276371053568
```
This grants only View Channels, Send Messages, Send Messages in Threads, Create Public Threads, Manage Threads, Embed Links, Attach Files, Read Message History and Create Polls. No admin rights.

### 2. Make the forum
1. Create a **Forum** channel named `game-day`. Add the tags `Home`, `Away`, `W`, `L` (case doesn't matter; missing tags are skipped).
2. Turn on **Developer Mode** (User Settings → App Settings → Advanced). Then right-click (or long-press) the forum → **Copy Channel ID**.

### 3. Get a free balldontlie key
1. Sign up at <https://app.balldontlie.io> (free plan, no card).
2. Copy your API key from the account page.

### 4. Add GitHub secrets
Repo → **Settings → Secrets and variables → Actions → New repository secret**:

| Name | Value |
|---|---|
| `DISCORD_BOT_TOKEN` | bot token (step 1) |
| `DISCORD_FORUM_ID` | forum channel ID (step 2) |
| `BALLDONTLIE_API_KEY` | balldontlie key (step 3) |
| `WEBHOOK_ANALYTICS` | already there; used by Monday standings |

### 5. Test it
**Actions → Jazz Hands game day → Run workflow.** It's a dry run by default (`dry_run = 1`): it prints what it would post and touches nothing. Put a past game date like `20261118` in `game_date` to preview a finished game.

The schedule is already live. To post for real right away, run it with `dry_run` set to `0`.

### 6. Custom emojis (optional)
Drop square PNGs (under 256 KB, ~128×128) into `/emojis` and push. The **Upload emojis** workflow adds them to the bot itself (application emojis).

| File | Used for |
|---|---|
| `jazz.png` | Jazz icon on cards (falls back to 🎷) |
| `team_lal.png`, `team_den.png`, … | Opponent icon next to team names (`team_<abbr>`, lowercase) |

---

## How it stays safe and quiet
- **Secrets live only in GitHub Secrets.** They're never printed or committed, even though the repo is public.
- **Least privilege:** no admin, no message reading, no always-on connection.
- **No double posts:** `state/games.json` records each game's thread and what's been posted, and runs never overlap.
- **Within the free plan:** at most 4 balldontlie requests per run (the limit is 5 a minute).

## Files
```
jazzhands/
  run.py            game-day runner (preview → final → rename)
  bdl.py            balldontlie client + parsing, record math
  discord_api.py    tiny Discord REST client
  upload_emojis.py  pushes /emojis to the bot
scripts/standings.py  Monday West standings (webhook)
state/games.json      bot memory (auto-committed)
tests/                offline tests: python tests/test_flow.py
```
