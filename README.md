# Dhaba Express

A Python restaurant CLI with customer accounts, unpaid order cancellation,
concurrent cooking, simulated payments, weather estimates and JSON sales reports.

## Run in PowerShell

Use Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).
From the cloned repository root, run

```powershell
Set-Location .\Python_for_FastAPI_student_kit\dhaba-starter
uv sync --locked
uv run main.py
```

The defaults work without a local `.env`. To customize them, copy
`.env.example` to `.env` only if you haven't created one yet.

## Check the app

Use a fresh demo database for predictable order IDs. For example, before
starting the app in a separate PowerShell window, run
`$env:DB_PATH = Join-Path $env:TEMP "$([guid]::NewGuid()).db"`.
The `report` command writes or replaces `report.json` in the working directory.

Enter each command at the prompt. Choose a password of at least eight
characters when prompted, then use the same password at login.

```text
help
register demo
logout
login demo
menu
order karahi
order chai 2
my-orders
cancel 1
cook
my-orders
report
logout
my-orders
quit
```

Use the actual karahi ID if it differs from 1. Cancellation is available only
to the owner before payment starts. The cancelled order stays in history.
If the chai payment succeeds, revenue is Rs 160 and the best seller is chai.
If all simulated payment attempts fail, revenue is zero. The weather estimate
is 30 or 50 minutes, with a 30-minute fallback. After logout, order history
requires login again.

## Run the checks

From the application directory, run

```powershell
uv run pytest -q
uv run pytest tests/test_bonus_cancel.py -v
```

The suite uses isolated databases and simulated services. This version has
35 original tests, 20 stabilization tests and 24 cancellation tests.

Weather data comes from [Open-Meteo](https://open-meteo.com/) (CC BY 4.0).
Payments are simulated and no money changes hands.
