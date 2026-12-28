# GitHub Profile Analyzer

A small Streamlit web app that looks up any public GitHub user and turns their
profile and repositories into an interactive dashboard: a profile card, headline
metrics, charts, and a filterable repo table you can download as CSV.

## Screenshots

![Profile card for the microsoft account showing avatar, bio, location, follower and repo counts, and a notice that only the 300 most recently updated repos are shown](docs/screenshot-profile.png)

*Profile view: search bar, profile card, and the notice shown when a user has more than 300 repositories.*

![Dashboard with total stars, total forks, most used language and original vs forked counts above bar charts of repos by language and top 10 repos by stars](docs/screenshot-charts.png)

*Analysis view: headline metrics, repos by primary language, top 10 repos by stars, and repos created per year.*

## Features

- **Search** any GitHub username, with validation before any API call is made
- **Profile card**: avatar, name, bio, followers, following, public repos and a link to GitHub
- **Metrics**: total stars, total forks, most used language, original vs forked repos
- **Charts** (Plotly, interactive):
  - Repos by primary language
  - Top 10 repos by stars
  - Repos created per year
- **Repo table** with a language filter, sort options and a "Hide forks" toggle
- **CSV download** of the filtered table
- **Caching**: API responses are cached for 10 minutes with `st.cache_data`
- **Pagination**: follows GitHub's `Link` header for up to 3 pages (300 repos) and
  tells the user if the list was cut off
- **Compare two users** side by side in a separate tab:
  - Profile (avatar, name, followers, link to GitHub) and metrics (total stars,
    total forks, public repos, most used language) for each user
  - Grouped bar chart of repos by primary language (top 8 across both users,
    "Unknown" left out) and repos created per year on a shared, gap-free year axis
  - One fixed colour per user in both charts, with a legend, readable in light and dark themes
  - If one user fails to load, the other is still shown, with the error and a
    **Retry** button in the failed user's column
  - Reuses the 10-minute cache, so users you already looked up cost no extra API calls
- **Clear loading and error states**, and the user never sees a raw traceback

## Tech stack

| Purpose        | Tool                                   |
| -------------- | -------------------------------------- |
| Language       | Python 3.10+                           |
| Web UI         | [Streamlit](https://streamlit.io)      |
| HTTP client    | [requests](https://requests.readthedocs.io) |
| Data wrangling | [pandas](https://pandas.pydata.org)    |
| Charts         | [Plotly](https://plotly.com/python/)   |
| Tests          | [pytest](https://pytest.org) with `unittest.mock` |

## Getting started

You need **git** and **Python 3.10 or newer** (Python 3.9 and older will not work).
Check your version first:

```bash
python3 --version        # Windows: py --version
```

If the default `python3` is older than 3.10, install a newer version (for example
from [python.org](https://www.python.org/downloads/) or `brew install python@3.12`)
and create the virtual environment with that specific interpreter, as shown below.

### macOS / Linux

```bash
git clone https://github.com/<your-username>/github-profile-analyzer.git
cd github-profile-analyzer

python3 -m venv .venv            # if python3 is 3.10+
# or pick a specific version:
python3.12 -m venv .venv

source .venv/bin/activate
python --version                 # should print 3.10 or newer

pip install -r requirements.txt

streamlit run app.py      # opens http://localhost:8501
pytest                    # run the test suite
```

### Windows (PowerShell)

```powershell
git clone https://github.com/<your-username>/github-profile-analyzer.git
cd github-profile-analyzer

py -m venv .venv                 # uses the newest installed Python
# or pick a specific version:
py -3.12 -m venv .venv

.venv\Scripts\Activate.ps1
python --version                 # should print 3.10 or newer

pip install -r requirements.txt

streamlit run app.py      # opens http://localhost:8501
pytest                    # run the test suite
```

> If PowerShell blocks the activate script, run
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or use
> `.venv\Scripts\activate.bat` from Command Prompt instead.

## Optional: GitHub token

Without a token, GitHub allows **60 requests per hour** per IP address. Each search
uses 2 to 4 requests (1 for the profile plus 1 to 3 for repos), and repeat searches
within 10 minutes come from the cache. To raise the limit to 5,000 per hour, create a
[personal access token](https://github.com/settings/tokens) (no scopes needed for
public data) and set it as an environment variable before starting the app:

```bash
# macOS / Linux
export GITHUB_TOKEN=ghp_yourtokenhere
```

```powershell
# Windows PowerShell
$env:GITHUB_TOKEN = "ghp_yourtokenhere"
```

The token is read only from the environment. It is never logged or shown in the
UI, and `.env` and `.streamlit/secrets.toml` are listed in `.gitignore`.

## API endpoints used

| Endpoint | Purpose |
| -------- | ------- |
| `GET https://api.github.com/users/{username}` | Profile details |
| `GET https://api.github.com/users/{username}/repos?per_page=100&sort=updated` | Public repositories, paginated through the `Link` header (max 3 pages) |

## Project structure

```
github-profile-analyzer/
├── app.py                  # Page layout and flow only
├── src/
│   ├── github_client.py    # All API calls, timeouts, custom exceptions
│   ├── transform.py        # Pure pandas functions: cleaning and aggregations
│   ├── charts.py           # Functions that return Plotly figures
│   └── components.py       # Streamlit display functions
├── tests/
│   ├── test_app.py         # UI tests with Streamlit's AppTest
│   ├── test_github_client.py
│   └── test_transform.py
├── docs/
│   ├── screenshot-profile.png
│   └── screenshot-charts.png
├── requirements.txt
└── README.md
```

Each layer only depends on the ones below it: `app.py` → `components.py` →
`charts.py` / `transform.py`, and only `github_client.py` talks to the network.
This keeps the data logic testable without Streamlit or the internet.

## How loading and error states are handled

`github_client.py` turns every failure into a specific exception, and `app.py`
catches each one and shows a friendly message:

| Situation | What the user sees |
| --------- | ------------------ |
| Fetching data | A spinner: "Fetching @user from GitHub…" |
| Empty or invalid username | A validation warning. **No API call is made** (checked against GitHub's username rules) |
| User not found (404) | "No GitHub user named X was found" |
| Rate limit (403/429 with `x-ratelimit-remaining: 0`) | The local reset time from `x-ratelimit-reset`, minutes remaining, and a tip about `GITHUB_TOKEN` |
| Timeout (10 s) | Error message with a **Retry** button |
| Network failure | Error message with a **Retry** button |
| Other API errors (5xx, bad token, invalid JSON) | Error message with a **Retry** button |
| Any unexpected exception | Generic error with a **Retry** button. The details are logged on the server, never shown as a traceback |
| User has no public repos | The profile card plus an empty-state message, and no charts are drawn |
| More than 300 repos | A warning that only the 300 most recently updated repos are shown |
| Filters match nothing | "No repositories match these filters." |
| Null language / description | Shown as "Unknown" / blank, and "Unknown" is ignored when picking the top language |

Errors are **not cached** by `st.cache_data`, so clicking Retry always makes a
fresh request.

## Running the tests

```bash
pytest -v
```

The suite has **68 tests**. All HTTP calls are mocked, so the tests run offline and
never touch the real API. They cover: a successful fetch, pagination (including the
3-page cap), 404, rate limits (403 and 429), timeouts, network errors, an empty repo
list, and null languages and descriptions.

The compare feature adds transform tests (different languages and years, missing
years filled with 0, null languages, one or both users empty) and UI tests with
Streamlit's `AppTest`: success, invalid input, the same user twice, one user not
found, a network error, an unexpected error, rate limits, a user with no repos,
more than 300 repos, and both tabs showing the same user at once.
