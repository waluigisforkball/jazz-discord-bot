# Jazz Hands 🎷

Game-day automation for the Utah Jazz Discord. Runs free on GitHub Actions — no server to host, nothing left running.

**Every Jazz game day**
- **Morning (8 AM MT):** a new post in the `#game-day` forum, e.g. `🎷 UTA vs LAL · Dec 5`, with a preview card: records, tip-off in each person's local time, TV, venue and the injury report. Tagged Home/Away (+ National TV).
- **At the final whistle (checked every 10 min):** in the same thread
  - a final card with the score, top 3 Jazz performers and a **win-probability squiggle** (Jazz purple rising, opponent color falling)
  - a 12-hour **Jazz Player of the Game** poll (top 4 Jazz players)
  - the thread renames itself to `✅ UTA 118–114 LAL · Dec 5` and gets a W/L tag

**Every Monday:** West standings in `#analytics` (the original webhook script in `scripts/`).

Data comes from ESPN's public (unofficial) API. If ESPN hasn't posted win probability ~30 min after the final, the card posts without the chart.

---

## Setup (about 15 minutes)

### 1. Create the bot
1. Go to <https://discord.com/developers/applications> → **New Application** → name it **Jazz Hands**. Set the avatar under **General Information**.
2. **Bot** tab → **Reset Token** → copy it (you'll paste it into GitHub in step 3; never paste it anywhere else).
3. On the same tab, leave every **Privileged Gateway Intent** OFF. Jazz Hands doesn't read messages.
4. Invite it with exactly the permissions it needs (replace `APP_ID` with the **Application ID** from General Information):

```
https://discord.com/oauth2/authorize?client_id=APP_ID&scope=bot&permissions=563276371053568
```
That's View Channels, Send Messages, Send Messages in Threads, Create Public Threads, Manage Threads, Embed Links, Attach Files, Read Message History, and Create Polls. No admin rights.

### 2. Make the forum
1. Create a **Forum** channel named `game-day`. Optional: set **Default Layout** to List, like the Mammoth server.
2. Add these forum tags (names must match, case doesn't matter): `Home`, `Away`, `W`, `L`, `National TV`. You can skip any of them; the bot ignores missing tags.
3. Turn on **Developer Mode** (User Settings → Advanced), right-click the forum → **Copy Channel ID**.

### 3. Add GitHub secrets
Repo → **Settings → Secrets and variables → Actions → New repository secret**:

| Name | Value |
|---|---|
| `DISCORD_BOT_TOKEN` | the bot token from step 1 |
| `DISCORD_FORUM_ID` | the forum channel ID from step 2 |

(The Monday standings job keeps using its `WEBHOOK_ANALYTICS` secret. The old `WEBHOOK_TEAM_NEWS`/`WEBHOOK_LEAGUE_NEWS` secrets can be deleted.)

### 4. Test it
**Actions → Jazz Hands game day → Run workflow.** It's a dry run by default (`dry_run = 1`): it prints what it *would* post and uploads the chart as an artifact you can download. Put a past game date (e.g. `20261031`) in `game_date` to preview a finished game.

When it looks right, the scheduled runs are already live. To post for real right away, run it again with `dry_run` set to `0`.

### 5. Custom emojis (optional)
Drop square PNGs (under 256 KB, ~128×128) into `/emojis` and push. The **Upload emojis** workflow adds them to the bot itself (application emojis), so they work in any server and don't use up server emoji slots.

| File | Used for |
|---|---|
| `jazz.png` | Jazz icon on cards (falls back to 🎷) |
| `team_lal.png`, `team_den.png`, … | Opponent icon next to team names (`team_<abbr>`, lowercase) |

---

## How it stays safe and quiet
- **Secrets live only in GitHub Secrets.** They're never printed in logs or committed, even though the repo is public.
- **Least privilege:** no admin, no message reading, no gateway connection.
- **No double posts:** `state/games.json` records each game's thread and what's been posted, and runs can't overlap.
- **Retries:** if a Discord call fails, the run shows a red X and the next run picks up where it left off.

## Files
```
jazzhands/
  run.py            game-day runner (preview → final → poll → rename)
  espn.py           ESPN scoreboard/summary parsing, win-prob series
  chart.py          win-probability chart (adapted from Squiggle)
  discord_api.py    tiny Discord REST client
  upload_emojis.py  pushes /emojis to the bot
scripts/            Monday standings (webhook)
state/games.json    bot memory (auto-committed)
tests/              offline tests: python tests/test_flow.py
```
