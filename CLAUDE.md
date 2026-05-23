# YNAB API Agent

Claude Code agent for managing a YNAB (You Need A Budget) budget via the REST API. Claude drives all API interactions through skills and shell tooling. Python is used for supporting utilities (transaction matching, etc.), not as the primary interface. The SDK at `ynab-sdk-python/` is used only as a reference for API definitions.

## Project Structure

- `src/ynab_api/` - Python package (matcher, run_match, etc.)
- `tests/` - Test suite (pytest)
- `scripts/ynab-curl` - Shell wrapper for YNAB API calls. Handles auth and base URL.
- `.claude/skills/` - Claude Code skills: 44 API endpoint references (organized by resource group), categorization rules, and payee lookup
- `pyproject.toml` - Project metadata and tool configuration
- `ynab-sdk-python/` - Official YNAB Python SDK (reference only). The OpenAPI spec is at `ynab-sdk-python/open_api_spec.yaml`.

## API Conventions

- **Base URL**: `https://api.ynab.com/v1`
- **Auth**: Bearer token via `$YNAB_TOKEN` environment variable (sourced from `~/.secrets/ynab.sh`)
- **Amounts**: All monetary values are in **milliunits** (divide by 1000 for dollars, e.g. 1500000 = $1,500.00)
- **Dates**: ISO format (e.g. `2026-01-01`). Use `"current"` for current month where supported.
- **Plan ID**: Use the UUID or `"last-used"` / `"default"` shortcuts. The active budget is "My Budget" (`0487617c-8193-45bb-9b2e-2d2a64444f6d`).
- **Delta requests**: Pass `last_knowledge_of_server` to get only changed entities since last fetch.

## Working with the API

- **Use `./scripts/ynab-curl`** for all API calls. It handles auth and base URL automatically. The script auto-loads the token from `~/.secrets/ynab_token.txt` or `~/.secrets/YNAB_TOKEN.txt` if `$YNAB_TOKEN` is not set — no manual export needed.
  ```bash
  # GET — redirect to file
  ./scripts/ynab-curl GET /plans/last-used/transactions?since_date=2026-01-01 > /tmp/out.json
  # POST with body
  ./scripts/ynab-curl POST /plans/last-used/transactions /tmp/body.json > /tmp/result.json
  ```
- **NEVER** create new categories or category groups without explicitly asking the user first and receiving confirmation.
- Prefer `jq` for JSON processing and formatting. Fall back to python3 only for complex data transformations that exceed jq's capabilities.
- **NEVER use pipes (`|`) in bash commands.** Save outputs to files, then run the next command reading from that file.
- Do NOT use raw `curl` or the Python SDK to make API calls.
- **Bank downloads**: Bank export files are named `bk_download.csv`. Column headers must be normalized to the YNAB transaction model before importing.
- **Auth**: Place the token in `~/.secrets/ynab_token.txt` (any platform). The `ynab-curl` script loads it automatically if `$YNAB_TOKEN` is not set.
- **Temp files**: Use `C:/Users/copej/AppData/Local/Temp/` for intermediate JSON files. `/tmp/` does not persist reliably on Windows.
- **Python subprocess cannot exec bash scripts on Windows**: Generate a `.sh` file and run it with `bash script.sh` instead.

## Reconciliation Tactics

### CSV → YNAB Diff (Finding Missing Transactions)
- Build a `defaultdict(int)` keyed on `(date, milliunits)` from YNAB transactions
- Walk the CSV, decrement matches, collect unmatched rows as "missing"
- Dedup by consuming counts (not set membership) — correctly handles same-day duplicate amounts
- Skip Chase credit card rows by checking `Original Description` for `CHASE CREDIT`
- **Authorization vs posting date**: YNAB often stores transactions 1–2 days earlier than the bank CSV (authorization date vs posting date). These appear as "missing" in the diff but are correctly rejected as duplicates at import time via `import_id`. Do not force-import them.

### Import Format
- `import_id` format: `YNAB:<milliunits>:<date>:<index>` — index increments per same date+amount pair
- `cleared`: `"uncleared"` for Pending/Scheduled status, `"cleared"` for Posted
- YNAB rejects future-dated transactions (date > today). Remap to today and add `memo: "Bank date: YYYY-MM-DD"`
- Scheduled/recurring transactions share a base UUID with date suffix (`{uuid}_YYYY-MM-DD`), have no `import_id`, and are deduplicated by YNAB automatically at import — do not try to re-import them

### Bulk Budget Rebalance
- Fetch `/budgets/last-used/months/YYYY-MM-01` for per-category balances
- For each category where `balance < 0`: `budgeted_needed = abs(balance)` (milliunits)
- PATCH `/budgets/last-used/months/YYYY-MM-01/categories/{id}` with `{"category": {"budgeted": <milliunits>}}`
- Generate a `.sh` loop file and run with `bash` — do not use Python subprocess to call ynab-curl on Windows

### Cross-Month Date Shift Detection
- Parse `import_id` to extract bank's posting date, compare month to YNAB transaction date month
- Fix via `PUT /budgets/last-used/transactions/{id}` with `{"transaction": {"date": "YYYY-MM-DD"}}`

### Balance Reconciliation Math
```
Bank ledger    = Bank available + Bank pending holds
YNAB working   = YNAB cleared + YNAB uncleared
Target: YNAB working == Bank available
```
- YNAB cleared should equal bank ledger (posted transactions only)
- YNAB uncleared should equal bank pending holds
- Gap in working balance = ghost uncleared entries or missing imports
- **Ghost uncleared**: Fetch ALL uncleared since Jan 1 (not just current month). Entries with no matching bank CSV posting are stale manual entries — delete via `DELETE /budgets/last-used/transactions/{id}`
