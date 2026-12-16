# Charsadda Police Staff Manager (v3.3)

Desktop app for District Police Charsadda. It opens on an **interactive district map** and lets you record **sanctioned strength** and **staff posted** at every
police station, police post (PP) and check post (CP), and to **find** any officer quickly.
Works fully offline. Data stays on the computer in one file:
`Documents\CharsaddaPoliceStaff\staff.db`.

## Install on Windows (one time)
1. Install Python 3.10 or newer from python.org and tick **"Add python.exe to PATH"**.
2. Double-click **build_windows.bat**. After 1–2 minutes you get `dist\CharsaddaPoliceStaff.exe`.
3. Copy the .exe to the Desktop (or any PC – the .exe does not need Python) and double-click it.

Quick alternative without building: double-click **run_app.bat** (needs Python installed).

## First start – administrator account
The first time the app opens it asks you to **create the administrator account** (user name + password,
at least 8 characters with letters and a digit). Then the app shows a **recovery key** (e.g. `ZARS7-2CSA3-TX7UZ-QR7VY`):
write it down or save it (to a USB drive, not on this PC) and keep it in a sealed envelope.
After that the app always opens with a **log-in window**.

## Forgotten administrator password
On the log-in window click **Forgot password? (administrator)**, enter the user name, the **recovery key** and a new password.
The key works **once**: after use the app shows a new key – write that one down too.
* *Account → My recovery key (forgotten password)…* makes a new key at any time (asks for the password; the old key stops working).
* Administrators who were created before v3.3 are asked at log-in to create a key.
* Wrong keys count as wrong passwords (5 tries, then locked 5 minutes). Every use is in the change log. Only a scrambled
  (hashed) form of the key is stored, never the key itself.
* Data-entry and viewer users: an administrator resets their password (*Account → User accounts… → Reset password*).
* If every administrator has lost both the password and the key, the account cannot be opened – so keep a
  **second administrator** account as well.

## User accounts and roles (Account → User accounts…, administrator only)
| Role | Can do |
|---|---|
| **Administrator** | Everything: sanctioned strength, units, ranks, user accounts, restore, change log, settings, road speeds, boundary import |
| **Data entry** | Add / edit / transfer staff, import staff CSV, export, print reports (incl. CNIC/phone), make backups, edit resources and duty rosters. Cannot delete staff or change sanctioned strength |
| **Viewer** | Look, find, print reports **without** CNIC / phone. Cannot change or export anything |

* A new user gets a **temporary password** and must choose their own at first log-in. *Reset password…* does the same.
* 5 wrong passwords lock that account for 5 minutes. The last active administrator cannot be disabled or demoted.
* The app **locks itself after 15 minutes without use** (change under *File → Automatic backup settings…*; 0 = never).
  *Account → Lock now* (Ctrl+L) locks it at once; *Switch user / log out* changes user.
* Passwords protect the **app**. The data file itself is not encrypted, so also keep a Windows log-in password on the
  PC (and BitLocker if available) and keep backup copies secure.

## What is preloaded
* **DPO Office Charsadda** (district headquarters) at 34.16129879°N, 71.79452777°E (coordinates supplied by the DPO office user,
  12 Dec 2026). It has its own red star on the map and is listed under *Headquarters* at the top of the list; staff posted
  there can be entered like at any unit. Its position can be corrected under *Details*.
* 13 police stations and 29 PP/CP from the DPO list `PSs-PPs_Coordinates.docx` (11 Dec 2026), grouped by
  sub-division, each with its coordinates.
* 11 designations: SHO, Inspector, Sub-Inspector, ASI, Head Constable, Constable, Lady Constable,
  Driver Constable, Computer Operator, Moharrir/Clerk, Class-IV. Add or reorder under **Settings → Designations**.
* Sanctioned numbers start at **0** and no staff are entered – fill them from the official sanction order.

## Home page – district map
The app opens on the **Map** tab: district and tehsil boundaries, rivers, roads, towns and every
police station, post and check post (and any office you add with coordinates).
* **Mouse wheel** zooms, **drag** moves the map, **Fit district** resets. The map is drawn as vector graphics, so it stays sharp at every zoom.
* Station symbols are **coloured by staffing**: green = no vacancy, amber = vacancy up to 25 %, red = above 25 %, grey = sanction not entered.
  A police station's colour includes its PP/CP.
* **Hover** shows sanctioned / posted / vacant; **click** selects and shows the rank-wise figures on the right;
  **double-click** (or *Open this station*) jumps to its sanctioned-strength page.
* The right panel shows the district at a glance: totals, vacancies and the largest gaps by rank.
* Base map is georeferenced from the DPO draft map – not an official survey boundary.

## Map, satellite or both (switch at the top right of the map)
* **Map** – the drawn layers (tehsils, rivers, roads, towns) as before. Works fully offline.
* **Satellite** – satellite photos with the district boundary (yellow) and all police stations, posts and routes on top.
* **Satellite + layers** – the photos with roads, rivers, tehsil boundaries and town names drawn over them.
Each user's choice is remembered. Stations, roads and boundaries are placed by the exact coordinates of each photo tile,
so they sit on the right spot of the photo (checked against the imagery over Tangi and Charsadda city).
* Photos: **Esri World Imagery** (Esri, Vantor, Earthstar Geographics and the GIS User Community; credit shown on the map),
  detailed to about 1 m over the district. It needs **internet**; areas you have viewed are saved on the PC
  (`Documents\CharsaddaPoliceStaff\tiles`, up to 400 MB, oldest removed first) and then also show offline.
  Without internet, unsaved areas stay dark and the map says so – switch back to **Map**.
* The date of the photos differs from place to place; new buildings or roads may not show yet.
* **Settings → Satellite imagery source…** (administrator): use your own imagery instead – a tile server address or a folder of
  tiles on the PC or network (e.g. from the GIS branch), written like `D:\Imagery\{z}\{x}\{y}.jpg` (standard 256-px XYZ tiles).
  The same window shows how much imagery is saved and can delete it.
* Esri's terms of use apply to their imagery (goto.arcgisonline.com/maps/World_Imagery). The app only saves what you view;
  for a fully offline district copy use your own imagery as above.

## Roads on the map
The map now shows the **full road network** from **OpenStreetMap** (via the Overture Maps release 2026-11-18.0): about 27,000 road sections,
from motorway down to village streets and tracks. Smaller roads appear as you zoom in.
Roads © OpenStreetMap contributors, licence ODbL (openstreetmap.org/copyright). OpenStreetMap is mapped by volunteers,
so a few new or very small roads may be missing; `tools/fetch_overture_roads.py` and `tools/make_road_data.py` refresh the roads.

## Nearest police station from any spot (📍 Nearest station)
Click **📍 Nearest station** and then click any spot on the map (or right-click an empty spot → *Nearest police stations*).
A pin is placed and the right panel lists the **5 nearest police stations and 3 nearest posts by road**, with road km,
estimated driving time and the straight line. Click a name to watch the car drive from that station to the pin.
If station boundaries have been imported it also says *"Inside the boundary of PS …"*. Right-click also offers *copy coordinates*.

## Drive between stations (route animation)
Above the map: choose **Drive from** and **to** (or right-click a station on the map → *Start from* / *Drive here*), then **▶ Go**.
A police car drives from **A** to **B** along the mapped roads in exactly **5 seconds**, with a live km counter,
and the distance is shown when it arrives (road distance and straight-line distance). **⇄** swaps start and destination, **Clear** removes the route.
* The car follows the OpenStreetMap roads. All 861 pairs of stations and posts now route on roads (no more straight-line cases).
  The panel shows road km, **estimated driving time**, the main roads used ("via …") and the straight line.
* **Settings → Road speeds…** sets the assumed average speed for each road type (defaults: motorway 100, main road 60, primary 50,
  secondary 40, tertiary 35, village road 30, street 20, track 15 km/h) and whether the car takes the **shortest** or the **fastest** route.
* Times are **estimates** from those speeds: traffic, one-way streets, closures and check-posts are not modelled.

## Station boundaries (Settings → Import police-station boundaries…)
The app **never estimates or draws boundaries itself**. When the official boundary map is available as a GeoJSON, KML/KMZ or
Shapefile (zip or .shp + .dbf + .prj; UTM 42N/43N or lon/lat), import it: the app shows every area with the police station it
matched by name (change it or choose *(skip)*), and you must type the **source / authority** (e.g. the notification number),
which is stored and written in the change log. Tick **Station boundaries** above the map to shade them.
*Settings → Remove all boundaries* deletes them (administrator only).

## Vehicles, weapons and equipment (Resources tab)
For each PS/PP/CP: **sanctioned, held, serviceable, unserviceable, shortage and surplus** for 22 standard items (vehicles, weapons,
protective gear, wireless sets, other equipment). *Edit numbers…* opens one grid for the whole unit. Add your own items under
*Settings → Items list…*. Print with *Print statement (PDF)* (district version has a PS × item table).

## Duty roster and nakabandi / patrol sheets (Duty roster tab)
Pick a date (◀ ▶ Today), then *Add duty*: duty type, point/place, from–to time, vehicle, remarks and the team.
The app warns if someone is not "On duty" or is already on another duty at overlapping times (also past midnight).
*Copy previous day* repeats yesterday's duties (leaving out officers no longer on duty there).
*Print roster* gives the day's roster; *Print nakabandi sheet* gives a sheet for each nakabandi/patrol duty with blank columns
for vehicles checked, persons checked, recoveries and the in-charge's signature. Duty types are edited under *Settings → Duty types…*.

## Urdu (Account → Language…)
* The screen language can be set to **Urdu** for each user (menus, tabs, buttons, table headings; some detail windows stay in English).
* Every printed report has an **English / Urdu** choice. Urdu reports run right-to-left in the Noto Naskh Arabic font (bundled, OFL licence).
* Ranks and items come with Urdu names. **Urdu names of stations and staff** are typed by you: *Station details → Name in Urdu*,
  the staff form's *Name in Urdu*, and *Settings → Designations → Urdu name…*. Where no Urdu name is entered the English name is printed.
* If Urdu letters look disconnected or reversed on a PC, change *Urdu letters on screen* in the same window.

## Dashboard (Dashboard tab)
Tiles for sanctioned, posted, vacant % and change since last month; a **line chart of sanctioned and posted strength month by month**
(with a table view), and vacancy bars by police station and by rank. Follows the selection on the left (district, sub-division or unit).
The app saves the figures **automatically once a month** (with the daily backup), so the trend starts from the month you begin using it –
there is no past history to show before that.

## Distance chart (File → Print reports… → Distance chart)
A printable table of road km and driving time between all 13 police stations (PDF, English or Urdu), or an Excel file for every unit.

## Daily use
| Task | How |
|---|---|
| Enter sanctioned strength | Select a PS/PP/CP on the left → **Sanctioned** tab → *Edit sanctioned strength…* (or double-click a row) |
| Add an officer | **Staff** tab → *+ Add staff* (or *Save and add another* for fast entry) |
| Transfer | Select the officer → *Transfer…* (logged in *History*) |
| Find | Type in the top **Find** box (name, belt no., CNIC with/without dashes, phone) or use the **Find** tab with designation / status / station filters |
| District picture | **Overview** tab – posted/sanctioned for every PS, vacancies in red |
| Printed returns | **File → Print reports (PDF)…** (Ctrl+P) – see below |
| Excel / CSV | **File → Export everything to Excel** (summary, vacancy by PS, staff list, units) or CSV |
| Bulk entry | **File → Download CSV import template**, fill in Excel, save as CSV, **File → Import staff from CSV** |
| Add DPO office, Police Lines, SDPO offices, Traffic, CTD… | **Settings → Add police station / post / office** |

Counting rules: *Posted* = every record whose status is not "Transferred out" or "Retired".
*On duty* = status "On duty". *Vacant* = sanctioned − posted (never below 0); *Excess* = posted − sanctioned.
Ticking *Include PP/CP under a police station* shows a PS together with its posts.

Checks: name and designation required; CNIC format `17301-1234567-1` and must be unique; duplicate belt
or personal numbers give a warning; dates `YYYY-MM-DD`; units cannot be deleted while staff are posted there.

## Printable PDF reports (File → Print reports…)
* **Sanctioned strength return** for one police station (with or without its PP/CP): strength by rank,
  breakdown by post, staff list, signature lines for Moharrir / SHO / SDPO.
* **District vacancy statement**: every police station × every rank (posted / sanctioned), vacancies in red,
  district totals.
* **Nominal roll** of staff for the district, a sub-division or one unit.
* **Resources statement**, **duty roster**, **nakabandi / patrol sheet** and **distance chart** (see above). Every report can be printed in English or Urdu.
Every page has the DPO heading, date and "Page x of y". Ticking *Include CNIC and phone numbers* marks the
report **CONFIDENTIAL** (not allowed for viewers). Each printed report is written in the change log.

## Sanction order from Excel (Settings menu, administrator only)
1. **Download sanctioned-strength Excel template…** – one row per PS/PP/CP, one column per rank, already filled with today's numbers.
2. Type the numbers from the sanction order (leave a cell blank to keep it unchanged) and save.
3. **Import sanctioned strength from Excel…** – a preview lists every change (old → new, cell reference).
   If any row has a problem (unknown unit, text instead of a number, duplicate row) nothing is saved until it is fixed.
   *Save changes* makes an automatic backup first and writes every change to the change log.

## Change log – who did what (Account → Change log…, administrator only)
Every log-in, failed log-in, staff added / changed / transferred / deleted, sanctioned-strength change
(e.g. "ASI: 4 → 6"), import, export, printed report, backup, restore and setting change is recorded with
date, time and user. Filter by text, user and dates; *Export CSV…* for an inquiry; double-click for details.
Entries are chained with checksums: **Verify integrity** reports if any entry was altered or removed
outside the app.

## Backups – automatic
* A copy of the database is saved **automatically once a day** (at log-in, hourly check, and on exit),
  and before every import, restore or sanction-order import.
* Copies go to `Documents\CharsaddaPoliceStaff\backups` and the newest **30** are kept.
  *File → Automatic backup settings…* lets you change the folder, the number kept, and add a
  **second folder** (USB drive or network share) – if it is not reachable the app warns you.
* *File → Back up now* or *Back up to a file…* any time. *File → Restore from backup…* first saves a
  safety copy of the current data, so a wrong restore can be undone.
* The status bar shows the time of the last backup.

## Files
* `staff_app.py` – the program (Tkinter interface)
* `staff_db.py` – database logic (SQLite), users and roles, change log, backups
* `admin_ui.py` – log-in, users, change log, backup settings, reports and import windows
* `reports.py` – PDF reports (reportlab); `sanction_io.py` – sanctioned-strength Excel template and import
* `routing.py` – road routing (shortest / fastest, nearest station); `roads_data.py` – embedded OpenStreetMap roads
* `map_view.py` – the home-page district map; `map_data.py` – embedded map layers; `areas.py` – boundary file import
* `ext_db.py` – resources, duty roster, boundaries, monthly snapshots; `ops_ui.py` – Resources, Duty roster, Dashboard tabs and settings windows
* `urdu.py` + `fonts/` – Urdu translations and font
* `sat_tiles.py` – satellite tiles: download, saved copies on the PC, tile placement
* `tools/make_map_data.py` – regenerates `map_data.py` if the boundary layers are updated (needs geopandas)
* `tests/` – automated tests: `python tests/test_staff_db.py`, `python tests/test_routing.py`, `python tests/test_security_reports.py`, `python tests/test_v3.py`
* `build_windows.bat`, `run_app.bat`, `requirements.txt`
