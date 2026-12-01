# e-Mandira Pranali — Product Overview for Marketing and Video Production

> **Purpose of this file.** One place to understand the whole product so you can plan, script and shoot the advertisement video.
> It covers what the product is, who it helps, every main feature, how it looks, and a ready-to-use video guide (scripts, scenes, on-screen text).
> Everything marked ✅ is built in the product today. Items under **"Check before you publish"** (last section) need a quick confirmation so the advert does not promise more than the software does.

---

## 1. The product in one breath

**e-Mandira Pranali** is temple management software that runs in a web browser. It handles the whole counter and office of a temple or trust in one place: **seva bookings, donations, hall bookings, the daily panchanga calendar, accounts, reports, printing, and now a management dashboard with recommendations**.

It was built to replace a long-running Windows desktop program, **on the very same database**, so a temple can move to the browser without losing a single record, and the old and new versions can even run side by side during the change-over.

### Taglines (pick one, or mix)

| Style | Line |
|---|---|
| Plain and clear | **"Your whole temple office, in one browser tab."** |
| Devotional tone | **"Serve devotees. Let the software do the paperwork."** |
| Trust and continuity | **"Every record you already have. A far simpler way to use it."** |
| Management angle | **"From counter to committee: sevas, donations and halls, with the insight to grow."** |
| Short | **"Seva made simple."** |

### The 30-second pitch (voice-over ready)

> Every day, a temple counter books sevas, takes donations, rents out halls and keeps the books, and at the end of the month, someone has to make sense of it all.
> **e-Mandira Pranali** puts all of it in one clean, familiar screen: in English or Kannada-friendly forms, on any computer, tablet or phone.
> Book a seva in seconds. Print the same receipt devotees already know. Ask a question in your own language and get the answer as a chart.
> And at the end of the month, see which sevas devotees love most, how income is growing, and what to promote next.
> **e-Mandira Pranali. Seva made simple.**

---

## 2. Who it is for

| Audience | What they care about | What the product gives them |
|---|---|---|
| **Counter staff / cashiers** | Speed, no mistakes, queues moving | Fast keyboard-friendly entry, auto bill numbers, one-click print, split payments |
| **Temple office / accountants** | Correct books, audit, reports | Vouchers and ledgers posted automatically, day book, outstanding and ageing reports, full audit trail |
| **Trustees / committee** | Transparency, growth, decisions | Management dashboard, top sevas, income growth, forecast, recommendations |
| **Temple administrators / IT** | Safe change-over, low risk, control | Same database, old and new run together, role-based rights, settings in one place |
| **Devotees (indirectly)** | Quick service, familiar receipts, correct names / gothra / nakshatra | Short queues, the same receipt layout, a live "today's sevas" board |

### Problems it solves (before → after)

| Before | After with e-Mandira Pranali |
|---|---|
| Software tied to one Windows PC at the counter | Opens in any modern browser: office, counter, phone |
| Manual receipt books and a separate account book | Seva or donation is saved **once**; receipt and accounts post by themselves |
| Hall double-bookings and clashes | Hall calendar and an overlap check that stops a clash before it is saved |
| Month-end panic to total sevas and donations | Reports and an analytical dashboard that are ready any time |
| "Which sevas are popular? Are we growing?" answered by guessing | Top sevas of the month, revenue growth, forecast and recommendations |
| Staff afraid to change systems | Same database, same receipts, old and new run side by side |

---

## 3. Look and feel (for designers and video editors)

The brand is taken from the **e-Mandira Pranali logo**: a deep maroon circle, a golden temple gopuram with a lotus, on warm ivory.

| Element | Value | Notes |
|---|---|---|
| **Maroon (kumkum)** | `#7A1F1F` (deep: `#5A1414`, darkest `#2B0909`) | Headers, primary buttons, dark panels |
| **Temple gold** | `#C79A3D` (light `#F4E1A6`) | Highlights, accents, medals, dark-mode text |
| **Ivory** | `#FBF6EC` | Page background |
| **Headings font** | Marcellus (a classical serif) | Gives the temple feel |
| **Body font** | Noto Sans (and Noto Sans Kannada) | Clear, with Kannada script support |
| **Light and dark** | Both | Dark mode is maroon-brown with ivory text and gold accents, **never plain black** |
| **Colour palettes** | Default maroon-gold, Burgundy, Blush Beige | Switchable from the header |
| **Motion** | Gentle rise and lift on cards, a temple "welcome video" at sign-in | Calm, devotional, not flashy |

**Brand assets in the project** (use these in the video, not screenshots of logos):

| Asset | Location |
|---|---|
| Primary logo and cut-outs (horizontal, light, vertical, mark) | `frontend/public/brand/` |
| Gopuram mark, kolam pattern and other illustrations | `frontend/public/illustrations/` |
| Welcome video clips (temple awakening, aarati, sunrise image) | `frontend/public/welcome/` |
| Official logo master | `logo/primary-logo@2x.png` |

**Mood words for the video:** warm, devotional, calm, trustworthy, simple, modern.

---

## 4. The headline features (the "big eight")

These are the features to put on screen first. Each has a one-line message and a **demo moment**.

### 4.1 Seva Entry: book a seva in seconds ✅
- **Message:** *"Name, gothra, nakshatra, seva, dates. Done."*
- Choose the sannidhi (sanctum) and seva, pick one or many **seva dates** from a date picker, enter the devotee's **name, gothra, nakshatra, rashi and mobile**, take payment, save.
- The seva **receipt and the accounts entry are created automatically**: no double entry.
- Cancelling a seva **reverses** the receipt and the accounts correctly.
- **Demo moment:** a counter staffer books a seva, presses Save and Print, and the receipt prints. Show the bill number appearing on its own.

### 4.2 Donation Receipt ✅
- **Message:** *"Every donation, receipted and recorded."*
- Donor details, amount (and the amount **in words** automatically), payment mode, optional seva link, remarks.
- **Split payment:** one bill paid in parts by different modes (for example part cash, part UPI), recorded correctly.
- **Demo moment:** a donation split between cash and UPI, with the receipt showing the total in words.

### 4.3 Hall and Kalyana Mantapa Booking ✅
- **Message:** *"No more double-booked halls."*
- Book halls with advance, partial and final payments, and cancel with the money reversed correctly.
- A **hall status board** shows halls against days, with booked days in maroon and today in gold, across months.
- A **clash check** stops overlapping bookings (the old program could miss some clashes; the new check catches them).
- **Demo moment:** try to book an already-booked day and watch it refuse; then show the colourful status board.

### 4.4 Panchanga calendar ✅
- **Message:** *"The temple's own calendar, always at hand."*
- Month calendar of festival days and special occasions with symbols, moon phases, imports from a file, and a tool for **Rathotsava** (car festival) dates.
- Printable and exportable.
- **Demo moment:** scroll through the month; click a festival day.

### 4.5 Printing exactly as before ✅
- **Message:** *"The same receipts your devotees already trust."*
- It prints the temple's **original report layouts** (the existing Crystal Reports files), so receipts look identical. Nothing is redrawn or approximated.
- Receipts on **3-inch roll paper** are cut at the right length automatically; ordinary paper sizes (A4 and others) are left untouched.
- A small **Print Agent** on a counter PC prints **silently to that PC's own printer**: no print dialog.
- **Demo moment:** press Print; the receipt slides out of the thermal printer with no dialog.

### 4.6 Ask the Data: ask in your own language ✅
- **Message:** *"Just ask."*
- Type (or speak) a question such as "how many sevas last month" and get a **table and a chart**, in **English, Tamil, Kannada, Malayalam or Telugu**, even with spelling slips or colloquial phrasing.
- It works from carefully tested question templates, so answers are reliable; and only safe, read-only queries ever run.
- **Demo moment:** ask in Kannada, watch a chart appear.

### 4.7 Seva Analytics: the management dashboard ✅
- **Message:** *"See what devotees love, and where income is heading."*
- A clean dashboard fed from a **Google Sheet copy** of the temple's data (details in section 6).
- **Top 3 Sevas of the Month**, income by seva and sannidhi, payment-mode mix, a weekday heat board, festival and calendar views, donations and halls, and **Management Insights**: revenue growth, a **3-month forecast**, sevas worth promoting, sevas devotees book together, the busiest days ahead.
- **Demo moment:** open the dashboard, tap the folder to reveal the three top sevas; switch to Management Insights.

### 4.8 One system, any screen ✅
- **Message:** *"Counter PC, office laptop, or phone."*
- Works from large desktops down to small phones, in light and dark themes.
- **Demo moment:** the same page shown on a laptop, a tablet and a phone side by side.

---

## 5. Complete feature catalogue

### 5.1 Daily counter work
| Feature | Highlights |
|---|---|
| **Seva Entry** | Multi-date sevas, devotee details (name, gothra, nakshatra, rashi), auto receipt + accounts, cancel with reversal, search / recent list, payment modes, split payment |
| **Group Seva** | Book sevas for groups |
| **Donation Receipt** | Donor details, amount in words, modes, split payment, seva link, PAN / contact |
| **Hall Booking & Hall Booking Entry** | Advance / partial / final payments, clash check, cancel with reversal, GST fields |
| **Hall Status board** | Halls × days calendar, months at a glance, export to Excel |
| **Panchanga** | Festival calendar, symbols, import, Rathotsava tool, print / export |
| **Today's Seva Display Board** | A no-login screen for a TV at the counter showing today's sevas, refreshing by itself |
| **Alertify reminders** | One click from a bill to create a reminder in the Alertify reminder app (on Seva, Donation and Hall bills) |
| **Attendance and Monthly Attendance** | Mark and review staff attendance (where configured) |
| **Label printing** | Print labels |

### 5.2 Accounts
| Feature | Highlights |
|---|---|
| **Vouchers** | Payment, Receipt, Journal, Credit Note, Debit Note, Contra; expense entry; asset entry |
| **Automatic posting** | Seva and donation receipts post to the ledgers in the same save: all-or-nothing |
| **Ledgers and groups, bank masters** | Maintain accounts; opening balances bill-by-bill |
| **Day Book** | Daily vouchers with subtotals |
| **Party Ledger, Outstanding, Ageing, Reminder** | Who owes what, how old, and reminder lists |
| **Voucher Listing, Profit Margin, Multi-payment plan** | Further account reports |

### 5.3 Inventory (for temples that keep stores)
Stock Adjustment, Store Issue, Purchase Bill, Purchase Voucher, Bill of Materials (BOM), Stock Balance, Stock Ledger, Item Referencer, stock level and ageing reports.

### 5.4 Masters (the lists everything is built on)
Sannidhi, Seva (and which sevas belong to which sannidhi), Gothra, Nakshatra, Rashi, Hall, Event, Holiday, Ledger Group, Ledger, Bank, Company, Users, Roles. Master screens are driven by the database, so the captions, lists and mandatory fields follow the temple's own setup.

### 5.5 Reports and printing
| Feature | Highlights |
|---|---|
| **Collection and subsidiary reports** | Seva collection by sannidhi / seva / payment mode, donation and hall reports, daily and product sales |
| **Customised Reports** | Build your own report without a programmer |
| **PDF Generator** | Bulk-generate receipts as PDFs |
| **Excel export** | From reports and lists |
| **Print options** | Each document prints to its configured layout; a print-format picker where more than one exists |
| **Silent counter printing** | Print Agent installed from a one-click self-extracting installer |

### 5.6 Management and insight
| Feature | Highlights |
|---|---|
| **Dashboard (home)** | Today's seva bookings, today's collection, today's donations, active hall bookings, quick actions, recent seva and donations |
| **Seva Analytics** | See section 6 |
| **Ask the Data** | See 4.6 |
| **Audit Trail** | Who changed what, and when |

### 5.7 Administration and safety
| Feature | Highlights |
|---|---|
| **Users, roles and rights** | Each role can be given add / edit / delete / print / view and more, screen by screen |
| **Financial-year handling** | Work in any year; numbering and lists follow the year |
| **Document numbering** | Automatic bill numbers in the temple's own format (for example `26SLV00549`) |
| **Global Settings** | Many behaviours of the software set in one place, with an **Other Settings** menu for field captions, prefixes, login settings, filters and more |
| **Import from Excel** | Bring data in from spreadsheets |
| **Bulk Update** | Safely correct many records at once (admin) |
| **Read-only SQL tools** | For administrators: run safe SELECT queries and save them |
| **Welcome video** | A temple welcome clip after sign-in; the administrator can add their own video or turn it off |
| **Themes** | Light / dark and three colour palettes |
| **Keyboard-first** | Shortcuts such as Alt+N (new), Alt+E (edit), Alt+S (save), Alt+D (delete), Alt+P (print) so counter staff rarely touch the mouse |
| **Database Settings** | Point the app at another temple database without reinstalling |

---

## 6. Seva Analytics in detail (the newest feature)

**What it is.** A separate, small service that copies the temple's data to a **Google Sheet** and shows a dashboard that reads **only from that sheet**. It opens **inside e-Mandira Pranali**, under the same header and menu, so it feels like one product.

**Why it matters.** Trustees get the answers they ask for ("which sevas, how much, is it growing?") without touching the counter software, and the live temple database is never overloaded.

| Part | What the viewer sees |
|---|---|
| **Seva overview** | Sevas booked, seva income, devotees, average offering, cancelled sevas, with trend lines; income by seva; payment-mode share; income by sannidhi; a seva × weekday heat board; a sannidhi wheel that filters the whole page |
| **Top 3 Sevas of the Month** | A folder that opens to reveal the three most-booked sevas with a score ring and reasons ("8 bookings, up/down X% on last month, ₹ income") |
| **Festival & calendar** | Coming seva days, busiest weekdays, bookings by month, spread by nakshatra, rashi and gothra |
| **Donations & halls** | Donation trend and payment mix, hall bookings by hall and month, balances still to collect |
| **Devotees & data quality** | "Devotee of the Month" folder; how complete the records are (gothra, nakshatra, rashi, mobile) |
| **Management Insights** | **Revenue growth** (this month vs last month, vs same month last year, financial year so far); **3-month forecast** with a likely range and an honest accuracy note; **sevas worth promoting next month**; **sevas devotees often book together**; **busiest days in the next four weeks**; **devotees due for a renewal call** (for authorised staff only) |
| **Daily auto-transfer** | The administrator sets a time; the data refreshes by itself every day |
| **Privacy by design** | Every role sees only what it is allowed to; people in very small groups are kept out of totals; names and mobile numbers are shown only to authorised staff |
| **Look** | The same maroon, gold and ivory look in light and dark; adapts from desktop to phone |

---

## 7. Why a temple can trust it

- **Same database, no migration scare.** The web app reads and writes the temple's existing SQL Server database in the exact format the old program uses, so both can run together during the change-over.
- **Old passwords keep working.** The legacy password format is honoured while the old program is still in use.
- **All-or-nothing saves.** A seva or donation, its receipt and its accounts entries are saved as **one transaction**: either everything is recorded or nothing is.
- **Rights and audit.** Role-based rights on every screen, and an audit trail of changes.
- **Safe by construction.** Database access uses parameterised queries only; admin SQL tools are read-only; the Ask the Data feature runs only checked, read-only queries.
- **Multi-temple ready.** Different temples' databases differ slightly; the software checks what each database has and adapts, so a feature simply shows "not available in this database" instead of breaking.
- **Corrected old bugs.** For example, hall clash checking and the reversal of a cancelled seva's accounts were improved over the old program.

---

## 8. Frequently asked questions (for the script and the website)

**Do we have to install anything at every counter?** No. It opens in a browser. Only silent printing to a counter PC's own printer uses a small optional Print Agent.

**Will our old receipts and reports change?** No. The original layouts are used as they are.

**Can we keep using the old software while we try the new one?** Yes. They share the same database.

**Which languages?** The screens are in English with Kannada script support in names and fields; **Ask the Data** understands English, Tamil, Kannada, Malayalam and Telugu.

**Does it work on a phone?** Yes. It adapts from large desktop screens down to small phones.

**Who can see devotees' phone numbers?** Only roles that have been given access; everyone else sees totals.

**What if we use a different set of sevas and sannidhis?** Masters are yours to define; the screens follow your setup.

**Is our data safe in the analytics sheet?** Access is controlled by role; the temple chooses what is copied, and sensitive columns can be locked behind a personal PIN if the temple chooses to enable that.

---

## 9. Video production guide

### 9.1 Recommended cuts

| Cut | Length | Use |
|---|---|---|
| **Teaser** | 20–30 s | Social media, WhatsApp, reels |
| **Main advert** | 60–90 s | Website home page, YouTube, presentations |
| **Walk-through** | 3–4 min | Sales demo, trustee meetings, training |
| **Feature clips** | 10–20 s each | One per "big eight" feature for social posts |

### 9.2 Tone and voice
Warm, calm, respectful. Short sentences. Speak to the **temple team**, not to technology people. Use temple words (seva, sannidhi, gothra, nakshatra, panchanga) naturally. Avoid jargon (no "cloud-native", "API").

### 9.3 Storyboard for the 60–90 second main advert

| # | Scene | On screen | Voice-over | On-screen text |
|---|---|---|---|---|
| 1 | **Opening: the temple** | Dawn at a temple gopuram; bells, lamps. Use the welcome clip (`temple-awakening.mp4`) | "Every morning, a temple opens its doors to devotees." | — |
| 2 | **The pain** | A busy counter; a paper receipt book; a person flipping pages | "Behind every seva is a receipt, a record, and an account to keep." | "Paper. Duplicate entry. Late nights." |
| 3 | **The reveal** | Logo animates in on ivory: *e-Mandira Pranali* | "Meet e-Mandira Pranali." | **e-Mandira Pranali** — *Seva made simple* |
| 4 | **Seva Entry** | Screen recording: choose seva, pick dates, enter name / gothra / nakshatra, Save | "Book a seva in seconds." | "Seva booking" |
| 5 | **Receipt** | The thermal printer slides out a receipt; close-up of the printed receipt | "Print the same receipt your devotees already know." | "Your original receipt layout" |
| 6 | **Donation and split payment** | Donation form with a cash + UPI split, amount in words appears | "Donations, receipted and recorded. Even paid in parts." | "Donation Receipt" |
| 7 | **Hall booking** | Hall status board in maroon and gold; a clash is refused | "Halls, booked without clashes." | "Hall booking" |
| 8 | **Panchanga** | Calendar of festival days | "The temple's calendar, always at hand." | "Panchanga" |
| 9 | **Ask in your language** | Type a question in Kannada; a chart appears | "Ask a question in your own language." | "Ask the Data: 5 languages" |
| 10 | **Management dashboard** | Dashboard opens; folder opens on the Top 3 Sevas; income line with forecast | "And see which sevas devotees love most, and where income is heading." | "Seva Analytics" |
| 11 | **Any screen** | Same page on laptop, tablet and phone side by side | "On a computer, a tablet, or a phone." | "Works on every screen" |
| 12 | **Trust** | Two logos / icons: new app and old app sharing one database | "Same records you already have. Run it beside your old software while you switch." | "Same database. No data loss." |
| 13 | **Close** | Logo on ivory with the gopuram mark; gentle bell | "e-Mandira Pranali. Seva made simple." | Logo + [website / phone / email] |

### 9.4 Walk-through order (3–4 minutes)
1. Sign in and the welcome video → 2. Home dashboard → 3. Book a seva → 4. Print the receipt → 5. Donation with split payment → 6. Hall booking and the status board → 7. Panchanga → 8. A report and Excel export → 9. Ask the Data → 10. Seva Analytics (overview, Top 3, Management Insights) → 11. Settings: rights and audit trail → 12. Dark mode and phone view → 13. Close.

### 9.5 Shots that will look good
- **Close-ups:** the gold "1st / 2nd / 3rd" medals on the Top 3 Sevas folder opening; the score rings; the hall board filling with maroon.
- **Hands-on:** a counter staffer using the keyboard shortcuts; the receipt printing.
- **Contrast:** light mode, then a smooth switch to the maroon-brown dark mode.
- **Responsive demo:** a browser window being dragged narrower and the layout rearranging.
- **Sound:** soft temple bells, a gentle flute or veena bed; keep voice-over clear.

### 9.6 Data and privacy rules for recording (important)
- **Do not film with real devotee names, mobile numbers, PAN numbers or real bills.** Use a **demo database** with made-up names and amounts.
- **Never show** passwords, database server addresses, connection strings, Google keys or any `.env` file on screen.
- **Blur or crop** any real temple names or personal data that slips into the frame, unless the temple has given written permission.
- Record at **1920 × 1080**, browser at 100% zoom, light theme first, then dark.
- Use a clean browser profile: no bookmarks bar, no extensions.

### 9.7 Suggested screens and where they are in the app

| Scene | App page |
|---|---|
| Home dashboard | `/` |
| Seva Entry | `/sevas` |
| Donation Receipt | `/donations` |
| Hall Booking / Entry | `/halls`, `/halls/entry` |
| Hall Status board | `/halls/status` |
| Panchanga | `/panchanga` |
| Reports | `/reports` |
| Ask the Data | `/ask-data` |
| Seva Analytics | `/analytics-hub` |
| Today's Seva display board | `/display` |
| Global Settings | `/settings/admin-master?tab=global-settings` |
| Audit Trail | `/audit-trail` |

### 9.8 Calls to action
- "Book a free demo."
- "See it with your own temple's setup."
- "Try it beside your old software: no risk."
- Contact: **[website / phone / email: to be added by the marketing team]**

---

## 10. Glossary (so the script uses the right words)

| Term | Meaning |
|---|---|
| **Seva** | A ritual service or offering performed at the temple on a devotee's behalf |
| **Sannidhi** | A shrine or sanctum within the temple (each can offer different sevas) |
| **Gothra** | A devotee's lineage name, recorded with the seva |
| **Nakshatra** | The birth star, recorded with the seva |
| **Rashi** | The zodiac sign (moon sign), recorded with the seva |
| **Panchanga** | The Hindu calendar of tithis, festivals and auspicious days |
| **Rathotsava** | The temple car (chariot) festival |
| **Kalyana Mantapa / Hall** | A hall rented out for weddings and functions |
| **Voucher** | An accounting entry (payment, receipt, journal and so on) |
| **Ledger** | An account in the books |

---

## 11. Check before you publish (honest status notes)

Marketing should not promise more than the product does today. Please confirm these with the development team before they appear in the video or on the website:

| Topic | Note |
|---|---|
| **Forecast accuracy** | The 3-month forecast is built from the temple's own history. With only a few months of data (as in the current test database) it is a **rough guide** and the screen says so. It improves as history grows. Present it as "helps you plan", not "predicts exactly". |
| **Year-over-year and "worth promoting"** | These need about **a year of history** to show full results. In a new setup they will show "no earlier data" at first. |
| **Renewal call list** | Shown only to authorised staff. Mention it as an optional feature for follow-up calls. |
| **Google Sheet** | The analytics feature needs a Google Sheet and a Google service account for the temple. A first full transfer to a real sheet has been run, but confirm the set-up steps with the team before promising "one-click set-up". |
| **Devotee details in the sheet** | The temple chooses what is copied; some temples copy names and mobile numbers in plain form. If privacy is a selling point, describe the **role-based visibility and the optional encryption and PIN**, and confirm the temple's chosen settings. |
| **Languages** | Ask the Data understands five languages. The main screens are in English with Kannada-script data entry. Do not claim "fully translated into Kannada" unless that has been confirmed. |
| **Silent printing** | Needs the small Print Agent installed on the counter PC. |
| **Original receipt layouts** | Printing uses the temple's existing Crystal report files; the temple must keep those files with the system. |
| **Inventory** | Present but rarely used by temples; keep it out of the main advert. |
| **Offline use** | The product is a web application and needs a network connection to the server; do not claim offline use. |
| **Mobile app** | It works well in a phone browser; there is **no separate downloadable phone app** and no "install to home screen" feature has been confirmed. |
| **Statistics and testimonials** | None are included here. Any numbers (time saved, temples using it) must come from real customers. |
| **Real temple names** | The product shows the temple's name from its own database. Use a neutral demo name in the advert unless a temple has agreed to feature. |

---

*Prepared from the project's own feature set and documentation. For anything uncertain, ask the development team, or test it in the demo database before filming.*
