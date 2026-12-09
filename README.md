# MUN News Desk

A self-updating news page for Model UN delegates. It reads RSS feeds from major outlets
every 10 minutes and lets you filter by country, committee, source and keyword.
Each article links back to its original source.

## Run locally
    python3 server.py
Then open http://localhost:8000 (Python 3.8+, no packages needed).

## Deploy on Render (free)
1. Push this repo to GitHub.
2. On render.com: New + > Web Service > pick this repo.
3. Language: Python 3 | Build Command: `echo ok` | Start Command: `python3 server.py` | Instance: Free.
4. Deploy. Free services sleep after 15 minutes of inactivity, so the first visit may be slow.

## Customize
- Add or remove news sources in the `FEEDS` list at the top of `server.py`.
- Edit the keywords for each committee in `COMMITTEES`.
- Edit country aliases in `ALIASES`.
