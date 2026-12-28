# Epicollect Sync (Frappe app)

Pulls Epicollect5 entries into Frappe, for any number of projects. Every form and every branch question of a
project gets its own DocType, with one field per question. Built for Frappe/ERPNext **v15**.

## What you get
| DocType | Purpose |
|---|---|
| **Epicollect Project** | One per Epicollect project: slug, client ID/secret, how often to sync, deletion checks, email alerts. Buttons: **Sync Now**, **Check for Deleted Entries Now**, **Reset Checkpoints**, **Test Connection**, **Set Up Forms and Fields**, **Open Dashboard**. |
| *Generated DocTypes* | One per form and one per branch question, named `<prefix> <form name>` and `<form DocType> <branch question>`. One record per entry, named by its Epicollect UUID. |
| **Epicollect Sync Target** | Managed by the app: one per synced form or branch, holding its DocType, checkpoint and field maps. Users never edit it, so an open form can't overwrite the sync state. |
| **Epicollect Sync Log** | One row per run: status, new / changed / unchanged / deleted counts, a row per form, duration, error trace. |
| **Epicollect** workspace | Sync health (entries added, syncs and failures this week, daily charts), and a section per project with a shortcut to every synced form and branch. |
| **Epicollect Viewer** role | Read, report and export access to the synced entries, without System Manager. |

Each generated DocType has:
- **Entry UUID**, **Project**, **Title**, **Created At** / **Uploaded At** (UTC), **Created By**.
- **Parent Entry** (child forms and branches): a link to the entry they belong to, so the parent shows its children under *Connections*.
- **Deleted in Epicollect**: set by the deletion check (entries are flagged, never removed).
- **Latitude** / **Longitude**: filled from the form's first location question, so the list has a **Map** view.
- **Raw Entry (JSON)**: the entry exactly as received.
- One **Small Text** field per question, holding the answer exactly as received, plus typed columns (below).

## Install
```bash
cd ~/frappe-bench
bench get-app https://github.com/<your github account>/epicollect_sync
bench --site yoursite.local install-app epicollect_sync
bench --site yoursite.local enable-scheduler
```
If the repository is private, GitHub asks for a username and a personal access token (not your password).

Background workers must be running (`bench start` in development, supervisor in production): syncs run on the
`long` queue. Email alerts need an outgoing Email Account.

## Update
Run as the bench user (not root), from the bench folder. `bench get-app` names the remote `upstream`; check
with `git remote -v`.
```bash
cd ~/frappe-bench/apps/epicollect_sync && git pull upstream main && cd ../..
bench setup requirements --python
bench --site yoursite migrate
bench build --app epicollect_sync
sudo supervisorctl restart all     # production; in development restart `bench start`
```
If `git pull upstream` says *'upstream' does not appear to be a git repository*, add the remote once:
`git remote add upstream https://github.com/sharif-basha/epicollect_sync.git`, then pull again.

## Use
1. Create an **Epicollect Project**: the slug (the part after `/project/` in the project's address), client ID and
   secret. Optionally set **DocType Name Prefix** (for example `Household Survey`) before the first sync.
2. Click **Set Up > Test Connection** to check the credentials, then **Sync > Sync Now**.
   The first sync creates the DocTypes, fields and dashboard, then fetches every entry. You can also run
   **Set Up Forms and Fields** first to create everything before any data arrives.
3. Follow the run in **Epicollect Sync Log**. After that the project syncs on its own every **Sync Every** minutes.

Later runs fetch only entries uploaded since each form's checkpoint (with a 5-minute overlap), insert new ones in
bulk and update only those whose data changed. Forms, branches and questions added to the project in Epicollect
are picked up automatically on the next sync.

## Typed columns
Some question types also get typed columns next to their text field, for filters, charts and maps. The type comes
from the project definition.

| Epicollect question type | Extra columns |
|---|---|
| Integer | `<field>_num` (Int) |
| Decimal | `<field>_num` (Float) |
| Date | `<field>_date` (Date) |
| Location | `<field>_lat`, `<field>_lng` (Float, 7 decimals), `<field>_acc` (accuracy in metres) |

- A blank answer, or one that can't be parsed (text in a number question, a whole number outside the Int range,
  coordinates out of range, an invalid date), leaves the typed column **empty, not 0**, so "no answer" is not
  counted as zero in sums and averages. The text field still has the answer as received.
- Frappe normally creates number columns that can't be empty; the app changes them to allow empty values, when
  they are created and again at the start of each sync (which also repairs DocTypes from older versions).
- Dates are used as they appear in Epicollect, with no timezone shift. Dates not in ISO form are read using the
  question's day/month order.
- Field names are generated (`q_` + the API key, lower-case, with a short hash if too long). Short, clean API keys
  make better names: set up a custom mapping with short ASCII names in Epicollect and enter its number as
  **Mapping Index**.

## Deleted entries
Epicollect's export has no list of deletions, so the app finds them by re-reading every entry: weekly by default
(**Check for Deleted Entries**: Weekly, Daily or Never), or on demand with **Check for Deleted Entries Now**.
Entries no longer returned are flagged **Deleted in Epicollect**; if one comes back, the flag is cleared. As a
safety net, nothing is flagged if Epicollect returns fewer than half of the entries already synced; the log says so.

## Access tokens and Epicollect's limit
Epicollect limits how many access tokens a client can request per hour.
- The app reuses one token until it expires (about 2 hours), whatever the number of forms and pages.
- If Epicollect says the limit is reached (HTTP 429), the app requests no token until the wait Epicollect gives
  is over: the run stops at the first form, **Sync Now** says how many minutes are left, and the scheduler
  skips the project until then. Syncing then resumes on its own, from each form's checkpoint.
- Don't keep clicking **Sync Now** or **Test Connection** while waiting: requests during the wait can extend it.
- Other tools using the same client ID share the limit. Give this Frappe site its own client in Epicollect.
- Epicollect answers a missing, expired or refused token with **HTTP 404, `ec5_256` Access denied** (not 401).
  The app then gets one new token, unless its token is only minutes old. If the new token is refused too, the
  run stops with one message instead of failing every form, and no more tokens are requested.
- Requests are spaced 15 seconds apart. Epicollect allows 5 a minute and can suspend API access for a project
  whose requests keep exceeding its limits. A first sync of a large project takes a while: about 2,000 entries
  a minute with 500 per page.

## Alerts
With **Email Alerts To** filled in, the app emails:
- when a project's sync starts failing, and once more when it works again (not on every failed run);
- daily, when no new entries have arrived for **Alert if No New Entries for (days)**, although syncs work.

## Dashboards
- **Epicollect** workspace: entries added, syncs and failed syncs over the last 7 days, and daily charts. Below them,
  a section per project with a shortcut to each form and branch (showing its number of entries) and to the project
  dashboard. These are added when forms are created, kept up to date when forms or projects change, and restored by
  `bench migrate`. Shortcuts you add yourself are left alone.
- **Epicollect &lt;project&gt;** dashboard, one per project (**Open Dashboard**): for each form and branch, total
  entries, entries in the last 7 days and entries per day; for the main form, entries by collector. They are created
  once and then yours to edit; build more from the typed columns with **Dashboard Chart** or **Report Builder**.
- **Map** view on every generated DocType: `/app/<doctype>/view/map`.

## Upgrading from 0.1 (and the old Epicollect Entry DocType)
`bench --site yoursite.local migrate` moves the old **Epicollect Settings** into an **Epicollect Project**
(credentials, checkpoint, field maps) and removes Epicollect Settings.

Version 0.1 kept its one form in a DocType called **Epicollect Entry**, and versions up to 1.0.2 kept syncing the
first form of an upgraded project there. The app no longer has that DocType. On `migrate`, that form gets its own
DocType named like the others (`<prefix> <form name>`), and the following move with it: entries, fields (including
any you added by hand), comments, attachments, reports, charts and number cards. Its branch DocTypes
(`Epicollect Entry <branch>`) are renamed to match, and other forms' links point at the new DocType. Checkpoints
stay, so the next sync carries on where it left off.

Then Epicollect Entry is deleted. If it still holds entries that belong to no project on the site, it is kept as
a site DocType instead, so those rows stay readable.

Anything that reads the database table directly (reports in SQL, exports to another database) must switch from
`tabEpicollect Entry` to the new table. The new name is on the project's **Epicollect Sync Target** rows.

## Notes
- Only one sync or set-up runs at a time per project. If you click a button while one is running, you are told so.
- Entries are fetched in `uploaded_at` order, using the newest entry seen as the start of the next request (not
  page numbers), so entries edited during a run are never skipped. If Epicollect ever returns entries out of
  order, the run stops without moving the checkpoint.
- Network errors, HTTP 5xx and 429 are retried with backoff. Other errors show Epicollect's code and message.
  Getting a token is retried only when the request never reached Epicollect (a failed name lookup or refused
  connection), because each token that does arrive counts against Epicollect's hourly limit. A failure in one form is logged and the other forms
  still sync. A killed run (timeout, worker restart) is marked Failed at the start of the next one. Sync logs
  older than 90 days are deleted.
- Never commit credentials. The client secret is stored encrypted by Frappe's Password field.
- Not synced: photos, audio and video files (only the answers), and anything from Frappe back to Epicollect.
- Tested on Frappe 15 with a fake Epicollect API, not against a live project yet. Try it on a development site first.

## Troubleshooting
| Symptom | Cause and fix |
|---|---|
| Sync Log: *Epicollect's limit on new access tokens is reached* | See [Access tokens](#access-tokens-and-epicollects-limit). Wait the minutes shown; it resumes on its own. |
| Sync Log: *Epicollect denied access to project … Access denied. (ec5_256)* | Epicollect refused a new access token too. In Epicollect (Project > Details > API), check that the client app still exists and belongs to this project, and that the client ID and secret match the Epicollect Project here (enter a regenerated secret again). If they do, Epicollect may have suspended API access for the project: contact Epicollect support. |
| Sync Log: *HTTP 404 … Project does not exist. (ec5_11)* | The Project Slug is wrong, or the project was renamed or deleted in Epicollect. |
| Where are the entries of a form? | Each form and branch has its own DocType, listed on **Epicollect Sync Target** and in the Epicollect workspace. |
| *Module import failed for Epicollect Entry* | The app was updated but `bench migrate` hasn't run yet. Run it: it moves the old form to its own DocType. |
| Answers don't show in the list | The list shows only title, upload time and collector. Open an entry, or use **Report view** and pick columns. |
| A form has fewer entries than Epicollect | Check the latest Sync Log for errors. Then **Sync > Reset Checkpoints** and **Sync Now**: everything is re-read, unchanged entries are skipped. |
| *Column '..._num' cannot be null* (versions before 1.0.2) | Update the app; the next sync repairs the columns. |

## Tests
Integration tests run on a real site against a fake Epicollect API:
```bash
bench --site test.local set-config allow_tests true
bench --site test.local run-tests --app epicollect_sync
```
CI (`.github/workflows/ci.yml`) runs them with lint on every push.
