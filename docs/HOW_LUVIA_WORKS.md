# How LUVIA Works — explained in plain, simple language

*This guide is for anyone, even if you have never written a line of code.
It explains what you see on every part of the LUVIA website, where that
information comes from, and how LUVIA decides whether to trust it.*

*Last updated: 28 November 2026*

---

## Table of contents

1. [What is LUVIA, in one paragraph?](#1-what-is-luvia-in-one-paragraph)
2. [The big picture: collect, check, show](#2-the-big-picture-collect-check-show)
3. [Where the information comes from (the "messengers")](#3-where-the-information-comes-from-the-messengers)
4. [How often everything updates](#4-how-often-everything-updates)
5. [A walk through the main page, top to bottom](#5-a-walk-through-the-main-page-top-to-bottom)
6. [The details panel ("Incident Intelligence") explained](#6-the-details-panel-incident-intelligence-explained)
7. [The other pages: Analytics, Verification, About](#7-the-other-pages-analytics-verification-about)
8. [How LUVIA decides how serious something is (severity)](#8-how-luvia-decides-how-serious-something-is-severity)
9. [How LUVIA decides whether to trust something (verification)](#9-how-luvia-decides-whether-to-trust-something-verification)
10. [How LUVIA reads the radar pictures](#10-how-luvia-reads-the-radar-pictures)
11. [How the 7-day history charts work](#11-how-the-7-day-history-charts-work)
12. [Keeping the database from filling up](#12-keeping-the-database-from-filling-up)
13. [What LUVIA cannot do (honest limits)](#13-what-luvia-cannot-do-honest-limits)
14. [Frequently asked questions](#14-frequently-asked-questions)
15. [Dictionary of words used on the site](#15-dictionary-of-words-used-on-the-site)
16. [For the curious: where each piece lives in the project](#16-for-the-curious-where-each-piece-lives-in-the-project)

---

## 1. What is LUVIA, in one paragraph?

LUVIA is a website that keeps watch over the weather across India.
Every few minutes it collects weather information from several trusted
organisations, checks that information against each other, decides how
serious each situation is, and shows everything on one page: a map, lists,
alerts and 7-day weather charts for each place. Its job is to help a person
quickly answer three questions:

1. **What is happening right now, and where?**
2. **How serious is it?**
3. **Can I trust it?**

---

## 2. The big picture: collect, check, show

Think of LUVIA like a newsroom.

- **Reporters** go out and collect stories. In LUVIA these are the
  *data sources*: weather services, airports, radars, government alert
  systems.
- **Editors** read every story, compare it with other reporters' stories,
  decide how important it is, and mark whether it has been confirmed.
  In LUVIA this is the *backend*: the part that runs quietly on a
  computer (the "server") and does all the checking.
- **The newspaper** is what readers see. In LUVIA this is the
  *website* (also called the *frontend* or *dashboard*).
- **The archive** is where every story is kept. In LUVIA this is the
  *database*, a well-organised storage room on the internet (we use a
  service called Neon).

The flow looks like this:

```
  Weather services, airports, radars, government alerts
                        │
                        ▼
        ┌───────────────────────────────┐
        │  1. COLLECT  (every few min)  │
        └───────────────┬───────────────┘
                        ▼
        ┌───────────────────────────────┐
        │  2. CLEAN UP  (same units,    │
        │     same format, no junk)     │
        └───────────────┬───────────────┘
                        ▼
        ┌───────────────────────────────┐
        │  3. JUDGE SERIOUSNESS         │
        │     (low / medium / high /    │
        │      critical)                │
        └───────────────┬───────────────┘
                        ▼
        ┌───────────────────────────────┐
        │  4. CHECK TRUST               │
        │     (do different sources     │
        │      agree?)                  │
        └───────────────┬───────────────┘
                        ▼
        ┌───────────────────────────────┐
        │  5. STORE in the database     │
        └───────────────┬───────────────┘
                        ▼
        ┌───────────────────────────────┐
        │  6. SHOW on the website       │
        └───────────────────────────────┘
```

All of this happens automatically, all day and all night, without anyone
pressing a button, as long as the LUVIA server is running.

---

## 3. Where the information comes from (the "messengers")

LUVIA does not invent any weather information. Everything comes from outside
organisations. Here is each one, what it is, and why we use it.

### 3.1 Open-Meteo: the "weather model" (main source)

- **What it is:** A free international weather service. It takes the
  forecasts of big national weather agencies (from Europe, the USA, Germany,
  and others) and calculates what the weather is at any point on Earth.
- **Simple comparison:** It is like a very smart *estimate*. Nobody stood
  in Nagpur with a thermometer. A computer calculated "it is probably
  22 °C in Nagpur right now" using satellites, weather balloons and physics.
- **What we get:** temperature, humidity (how much moisture is in the air),
  rain in the last hour and last 24 hours, wind speed, wind gusts, air
  pressure, cloud cover, and a "weather code" (clear, cloudy, rain,
  thunderstorm…).
- **For which places:** 58 major Indian cities (all state capitals and big
  metros, for example Delhi, Mumbai, Kolkata, Chennai, Bengaluru, Nagpur,
  Leh, Guwahati…).
- **How often:** every 15 minutes.
- **Why we chose it:** free, no password or key needed, works for every
  city, very reliable.
- **Weakness:** it is a *calculation*, not a real instrument reading. That
  is why LUVIA also uses the next sources to check it.

### 3.2 METAR: airport weather reports ("real instruments")

- **What it is:** Every airport has a weather station with real
  instruments: thermometers, wind meters, visibility sensors. Every 30–60
  minutes the airport publishes a short coded report called a **METAR**.
  Pilots use these reports, so they must be accurate.
- **Where we get it:** the US government's free aviation weather website
  (aviationweather.gov), which collects METARs from airports worldwide,
  including Indian ones (their codes start with "V", e.g. **VIDP** = Delhi,
  **VABB** = Mumbai, **VANP** = Nagpur, **VILH** = Leh).
- **What a METAR looks like (raw):**
  `METAR VILH 281430Z VRB02KT 6000 SKC M00/M12 Q1034 NOSIG`
  Nobody can read that easily, so LUVIA translates it into:
  *"Temperature 0 °C, humidity 40 %, wind 4 km/h variable, visibility
  6 km, pressure 1034 hPa, no significant weather."*
- **For which places:** 38 of our 58 cities have a nearby airport that sends
  METARs. (At night, some small airports close and stop sending.)
- **Why it matters:** it is an **independent measurement**. If the
  weather model (Open-Meteo) says 22 °C and the airport thermometer also
  says 22 °C, we can trust the reading much more.

### 3.3 IMD Doppler weather radar ("eyes that see rain")

- **What it is:** The India Meteorological Department (IMD), India's
  official weather agency, runs about 40 big radar machines across the
  country. A radar sends out radio waves; when they hit raindrops, they
  bounce back. The radar turns those echoes into a coloured picture: blue
  = light rain, yellow = heavier, red = very heavy.
- **What we get:** IMD puts the *latest radar picture* of each station on
  its website (for example the Nagpur radar picture). It updates about
  every 10 minutes. IMD does **not** offer the numbers directly, only the
  picture.
- **What LUVIA does with it:** two things.
  1. **Shows the picture** in the details panel (see section 6).
  2. **Reads the picture automatically** to find out whether it is raining
     near each city (see section 10). This becomes a third independent
     "witness".
- **Coverage:** 31 radar stations show pictures; for 10 of them LUVIA can
  read the picture automatically (more in section 10).

### 3.4 IMD district warnings ("official government weather warnings")

- **What it is:** Every day IMD publishes a warning for **every district in
  India** (about 750 districts) for today and the next 4 days, using four
  colours:

  | Colour | Meaning | LUVIA treats it as |
  |---|---|---|
  | 🟢 Green | No warning | Low |
  | 🟡 Yellow | *Watch*: be aware | Medium |
  | 🟠 Orange | *Alert*: be prepared | High |
  | 🔴 Red | *Warning*: take action | Critical |

  Each warning also says *what* it is for: heavy rain, thunderstorm &
  lightning, fog, heat wave, cold wave, etc.
- **Where we get it:** IMD's official map service.
- **How often:** every 30 minutes.
- **Why it matters:** this is the **official government opinion**. If IMD
  has issued an orange warning for heavy rain in a district *and* our
  measurements show heavy rain there, that is the strongest kind of
  confirmation LUVIA has.
- **Two surprises we discovered (and fixed):**
  - IMD's feed stores the colours *backwards* (its number 4 means green,
    1 means red). LUVIA flips them so they are correct.
  - IMD's feed leaves the "state" empty for almost every district, so LUVIA
    matches warnings to cities by **district name** instead.

### 3.5 NDMA SACHET ("official disaster alerts")

- **What it is:** SACHET is the National Disaster Management Authority's
  alert system. It collects official alerts from many government bodies:
  - **IMD** (weather),
  - **CWC**, the Central Water Commission (floods, river levels),
  - **INCOIS** (ocean: high waves, tsunami),
  - **State Disaster Management Authorities (SDMAs)** (local alerts,
    e.g. "Pre-fire alert in Himachal Pradesh forests").

  These are the same alerts that can be sent to people's phones as SMS.
- **Format:** each alert follows an international standard called **CAP**
  (Common Alerting Protocol), which always includes: what the danger is,
  where, how severe, how urgent, how certain, when it starts and ends, and
  what people should do.
- **How severe → LUVIA level:** Extreme → Critical, Severe → High,
  Moderate → Medium, Minor → Low.
- **How often:** LUVIA checks every 10 minutes. It only downloads the full
  details of *new* alerts, so it does not waste time re-reading old ones.
- **Where you see it:** the **"Disaster alerts"** box on the main page.

### 3.6 Weather history: Open-Meteo past days ("the last 7 days")

- **What it is:** Open-Meteo, the same free service as above, also returns
  the **past days** for any place. LUVIA asks it for the last 6 days plus
  today:
  - daily high and low temperature
  - rain per day
  - the strongest wind gust per day
  - hourly pollution levels from the air-quality service, which LUVIA turns
    into one CPCB AQI per day
- **Where you see it:** the **"Last 7 days"** charts at the top of the
  details panel.
- **Cost / passwords:** free, no key needed. Your browser asks directly when
  you open an incident, and the answer is kept for 30 minutes.

### 3.7 Helpers for the "Live weather" card

- **Open-Meteo forecast**, again: gives current weather + the next 12
  hours for *any* place in the world.
- **Open-Meteo place search**: turns a typed name ("Shimla") into map
  coordinates.
- **BigDataCloud**: turns your location (from your browser) into a place
  name ("New Delhi, Delhi, India"), because Open-Meteo cannot do that.

### 3.8 Air quality: Open-Meteo / CAMS ("how clean is the air")

- **What it is:** an air-pollution model run by Europe's Copernicus service
  (CAMS), offered free by Open-Meteo, the same provider as section 3.1.
  It estimates PM2.5, PM10, nitrogen dioxide, sulphur dioxide, ozone and
  carbon monoxide for any place.
- **What LUVIA does with it:** every hour it fetches the last 24 hours
  for all 58 cities and calculates **India's official AQI (CPCB)**:
  Good (0–50), Satisfactory, Moderate, Poor, Very Poor, Severe (401–500).
- **Where you see it:** the "Air quality" box in the details panel, the
  "Air pollution" bar in the Analytics hazards chart (cities with AQI above
  200), and the chatbot.
- **Kept separate:** air quality does **not** change a city's weather
  severity or map colour. Otherwise North India would stay red all winter.
- **Weakness:** it's a *model estimate* (squares about 40 km wide), not a
  ground station. It's good for comparing cities, but one spot can differ.

### 3.9 IMD station API (built, but waiting)

IMD also has an official service with readings from its own weather
stations. It only works for computers whose internet address IMD has
*approved* (called "IP whitelisting"). LUVIA's code for it is ready but
switched off until IMD approves the request (the request form is at
city.imd.gov.in/citywx/api_request.php).

### 3.9 Summary table of all sources

| Source | Who runs it | What it gives | Real instrument or estimate? | How often LUVIA checks |
|---|---|---|---|---|
| Open-Meteo | International free service | Weather for 58 cities | Estimate (computer model) | 15 min |
| METAR | Airports (via US aviation weather site) | Airport weather readings | **Real instruments** | 15 min |
| IMD radar | India Meteorological Dept. | Rain pictures | **Real instrument** (radar) | 15 min |
| IMD district warnings | India Meteorological Dept. | Official colour warnings, ~750 districts | Official forecast | 30 min |
| NDMA SACHET | National Disaster Management Authority | Official disaster alerts | Official alerts | 10 min |
| Open-Meteo history | International free service | Last 7 days: temperature, rain, gusts, AQI | Estimate (computer model) | When you open an event |
| Open-Meteo Air Quality (CAMS) | European Copernicus service | PM2.5, PM10 etc. → CPCB AQI | Estimate (computer model) | 60 min |
| IMD station API | India Meteorological Dept. | Station readings | Real instruments | Waiting for approval |

---

## 4. How often everything updates

| What | How often | Notes |
|---|---|---|
| Weather readings (Open-Meteo → airports → radar) | every 15 minutes | Done one after another, in that order, so airports and radar can be attached to the fresh reading |
| IMD district warnings | every 30 minutes | Fetched first when the server starts |
| SACHET disaster alerts | every 10 minutes | Only new alerts are downloaded in full |
| The website asks the server for new data | every 30 seconds | You don't need to refresh the page |
| Live weather card | every 10 minutes | Directly from Open-Meteo |
| Database clean-up | once a night at 3:30 am (India time) | See section 12 |
| How far back the main page looks | last 48 hours | Older readings stay in the database but are not loaded on the main page |

---

## 5. A walk through the main page, top to bottom

### 5.1 The header (very top)

- **LUVIA logo and menu:** *Live Map* (main page), *Analytics*,
  *Verification*, *About*.
- **Connection light:** shows whether the website can talk to the LUVIA
  server ("API connected" in green) or not (red).
- **Clock / theme:** the colours of the site change with the time of day
  (dawn, morning, evening, night). You can also choose a theme yourself.

### 5.2 Live weather card ("LIVE WEATHER · OPEN-METEO")

The first box you see.

- **What it shows:** the weather *right now* for one place:
  - big temperature, a picture (sun, cloud, rain…) and a description
    ("Clear sky", "Light rain"…),
  - "feels like" temperature, today's highest (H) and lowest (L),
  - humidity, wind (speed + direction it comes from), gusts, rain now and
    today, pressure, UV index (sun strength), cloud cover, sunrise and
    sunset,
  - a strip with the **next 12 hours**: time, picture, temperature and
    chance of rain (shown in bold blue when 50 % or more).
- **Which place:**
  - **By default, your own location.** The browser asks
    "Allow location?". If you allow, it shows *your* weather with a green
    "Your location" tag.
  - **Any other place:** type in the search box ("Search any city or
    town…") and pick from the list. Indian places are listed first. Your
    choice is remembered next time.
  - **"My location" button:** goes back to your own location.
  - **If you block location:** it shows New Delhi and a small note
    explains why.
- **IMD line at the bottom:** for places in India, it shows today's IMD
  warning for that district, e.g. "IMD yellow · Thunderstorm & Lightning
  today", or "No district warning today".
- **Where it comes from:** directly from Open-Meteo (weather), Open-Meteo
  search (place names), BigDataCloud (your location's name). It does *not*
  go through the LUVIA server, and your location is not stored by LUVIA.

### 5.3 Official IMD district warnings strip

One line under the Live weather card that summarises today's IMD warnings,
for example: *"Official IMD district warnings today · 3 red · 13 orange
· 150 yellow of 756 districts · retrieved 8:36 pm · IMD source"*. "Today"
means IMD's Day 1 forecast (IMD also forecasts days 2–5). The link opens
IMD's official warning map.

### 5.4 Search and filter bar (just above the map)

It sits below the four number cards (5.6), directly above the map and
lists, because it controls them:

- **Find a city:** click the box (or the little arrow) to open a drop-down
  of **every place LUVIA has readings for**, in A–Z order. Each place has a
  coloured dot for its severity and a Medium/High tag when it needs
  attention. Typing narrows the list, and you can use the arrow keys and
  Enter.
  - **Picking a city:** the map flies to it, its details open on the right,
    and the map and lists show only that city.
  - **Typing other text** (a state or an event type, like "Kerala" or
    "fog") filters everything that matches.
  - **×** clears it.
- **Time range:** last hour / 6 hours / 24 hours / 7 days / all.
- **Event type:** e.g. "weather observation", "heavy rainfall",
  "thunderstorm", "cold wave".
- **Status:** verified / corroborated / needs review / pending /
  unverified (explained in section 9).
- **Severity:** critical / high / medium / low.
- **Filters → Quick views:** one-click buttons: "High severity",
  "Needs review", "Confirmed dangers".
- **Refresh:** fetch the newest data immediately.
- **Clear:** remove all filters.

### 5.5 The status line

A thin line under the filter bar that says, for example:
*"CONNECTED DATA · 1605 weather readings from 77 places · 1605 shown of 1605 loaded readings · Last update: 9:15 pm"*.

- **CONNECTED DATA** (green) = real data from the server.
  **DEMO DATA** (yellow) = made-up example data (only used for testing).
- "shown of loaded" = how many pass your filters.

### 5.6 The five number cards

Each card shows a big number and one short line. Tap the small **ⓘ** in the
card's corner for the full explanation below (Esc or × closes it).

| Card | What it counts |
|---|---|
| **Weather readings (48 h)** | How many weather readings were loaded (last 48 hours), and from how many places. Each place sends a new reading every 15 minutes, so every place is counted many times and this number is naturally large. That is why it is much bigger than the State activity tiles, which count each place once. A reading is a *measurement*, not necessarily a problem. |
| **High priority** | When IMD warnings are available: the number of districts in India with an **orange or red** IMD warning today (the line below splits red vs orange, and adds how many of our own reports are high/critical). It keeps showing the last IMD numbers while the next refresh downloads, so it no longer jumps. Only if IMD has never loaded does it count our high/critical readings instead. |
| **Needs review** | **Places** where a human should look: something serious that has *not* been confirmed, or sources that disagree. Counted per place, like the map legend; the small line adds how many readings that is in 48 h. |
| **Confirmed dangers** | How many places have a **danger confirmed** by 2 independent sources or a reviewer, with their names, e.g. "Amritsar · fog, Leh · cold". Small on calm days. |
| **Double-checked** | **How many of the places are backed by 2 or more independent sources**, e.g. "31 of 58". It adds up the places where sources agree on normal weather and the places with a **confirmed danger** (section 9). This is the trust number. "Confirmed danger" alone is small on calm days because it only counts dangers, not because the data is untrustworthy. |

### 5.7 India live map ("GEOGRAPHIC OVERVIEW")

- **Each dot is a city** (or an airport/station). When there are several
  reports for the same place, they are grouped and the most important one
  is shown.
- **Dot colour = how serious it is:**
  🔴 red = high/critical, 🟠 orange = medium, 🔵 blue = low.
  High and critical dots also get a soft glow so they stand out.
- **Ring around the dot = trust status:**
  - dashed orange ring = needs review,
  - solid green ring = verified,
  - solid blue ring = corroborated,
  - thin white ring = unverified (nothing special).
- **Click a dot:** a small popup shows the title, place, severity, status,
  any IMD alert, and how many reports exist at that place. At the same
  time the full details open in the **Incident Intelligence** panel on the
  right. Close the popup with the × in its corner.
- **Legend under the map:** counts of each colour and status, and
  "77 locations · 367 reports".
- **Reset button (circular arrow):** zooms back to all of India.

### 5.8 Regional activity ("State activity" tiles)

The box under the map with coloured tiles, one per state.

- **Tile size:** how many *places* in that state have reports. Each city
  counts once, however many readings it has.
- **Tile colour:** the *worst* severity in that state
  (red = high/critical, orange = medium, blue = low, grey = unknown).
- **Small chips** on a tile: e.g. "5 review" (needs review), "2 verified".
- **Toggle "Priority / All reports":**
  - *Priority* shows only high-severity incidents (so calm states
    disappear and you see where the trouble is),
  - *All reports* shows everything.
- **Click a tile:** the whole page (map + list) filters to that state.
  Click again or "Clear" to undo.
- **Where it comes from:** it is simply a *summary* of the same reports
  shown on the map. No extra source.

### 5.9 Disaster alerts ("OFFICIAL ALERTS · NDMA SACHET")

The box under Regional activity.

- **What it is:** live **official** alerts from the government's SACHET
  system (IMD, CWC floods, INCOIS ocean, state disaster authorities).
  Only *active* alerts (not yet expired) are shown.
- **Each row shows:** the danger (e.g. "Moderate Thunderstorms",
  "Pre Fire Alert"), a severity chip (HIGH, MEDIUM…), the area
  (districts or places), how long it lasts ("Ends in 2h", "Until 3 Dec")
  and who issued it (e.g. "Kerala-SDMA").
- **Click a row** to open: the full headline, the official advice
  ("what to do"), urgency, certainty, and a link to the official CAP
  record.
- **Buttons All / High / Other:** filter by severity.
- **"Show more":** the list starts with 5 alerts; this shows the rest.
- **Important:** these alerts are separate from LUVIA's own readings.
  LUVIA shows them exactly as the government issued them; it does not
  change or judge them.

### 5.10 Recent incidents ("LATEST REPORTS · PRIORITY FIRST")

Where it sits depends on whether an incident is open:

- **Nothing selected:** the list fills the right column, beside the map,
  under a small "Select an incident" prompt.
- **An incident selected** (from the map or the list): its details take the
  right column, and the list moves to the bottom of the left column, under
  "Disaster alerts". The page scrolls up to the details by itself. Closing
  the details moves the list back.

This keeps both columns about the same height either way.

- **What it is:** **one row per place**, after your filters. Each city gets
  a new reading every 15 minutes, so showing every reading would repeat the
  same city dozens of times. Instead each place shows its *most important*
  reading (the most serious one; if several are equal, the newest). This is
  the same reading its dot on the map shows.
- **Order:** most serious first; then the best-confirmed first
  (verified → … → unverified); then newest first. That is what
  "priority first" means.
- **Each row shows:** title (e.g. "Weather observation — Nagpur"),
  severity chip, place, how long ago ("12 min ago"), trust status with a
  small shield icon, an IMD chip if an IMD warning applies, and how many
  readings that place has in the loaded time (e.g. "18 readings").
- **Click a row** to open it in the details panel.

### 5.11 "Ask LUVIA" chatbot

The round blue button in the corner opens a chat assistant. You can ask
questions like "What's the weather in Pune?" or "Any warnings in Kerala?".
It answers in this order:

1. **LUVIA's own database first:** IMD district warnings, NDMA disaster
   alerts, LUVIA's readings and trust labels, recent hazards, plus live
   Open-Meteo weather for any place. The AI (a model called GPT-OSS, run by
   a service called Groq) is only allowed to repeat what these return.
2. **If the database doesn't have the answer,** the AI searches the
   internet, and the reply says so clearly: *"Not in LUVIA database · AI
   web search"*, with links to the pages it used.
3. **General questions** ("What is a heatwave?") are answered from the AI's
   own knowledge, labelled *"AI general knowledge"*.

**It only answers weather questions.** Weather and climate terms are
welcome ("What is global warming?", "What is El Niño?"). Ask it something
unrelated ("What is AI?", "How do you play cricket?") and it politely says it can only help
with weather, warnings, disaster alerts and weather safety, with a grey
label "Weather questions only". If a question mixes topics ("Will rain
disturb the cricket match in Mumbai?"), it answers only the weather part.

A small coloured label on every answer shows which of these happened:
green = LUVIA database, blue = live weather, orange = AI. You can ask in
English, Hindi or Hinglish. If the AI service is down or busy, the chatbot
still shows LUVIA's data directly.

### 5.12 The note at the bottom

A reminder that "weather observations are measurements, not necessarily
separate incidents", and that "Confirmed danger" only appears when the server has
really confirmed something.

---

## 6. The details panel ("Incident Intelligence") explained

When you click a dot or a list row, the right-hand panel shows everything
LUVIA knows about that report.

### 6.1 "Last 7 days" charts (Temperature / Rainfall / Air quality / Wind gusts)

At the top of the panel are four buttons. Each one shows a simple, smooth
**line chart of the last 7 days** for that place (6 past days + today):

| Tab | What the line shows | Hazard line (dashed red, shown when values come near it) |
|---|---|---|
| **Temperature** | Daily high (orange) and daily low (blue), °C | Heat wave 40 °C; cold 4 °C |
| **Rainfall** | Rain in each day, mm | Heavy rain 64.5 mm (IMD) |
| **Air quality** | One CPCB AQI per day. Each dot is coloured by its category (green Good to maroon Severe) | Poor, 200 |
| **Wind gusts** | Strongest gust in each day, km/h | Strong wind 62 km/h |

- **Which tab opens first:** the one matching the incident. A rain or
  thunderstorm incident opens on Rainfall, a wind incident on Wind gusts,
  an air pollution incident on Air quality. Everything else opens on
  Temperature.
- **Takeaway line:** above each chart, e.g. *"26.4 mm in total, 5 rainy days.
  Wettest: Wed 25 Nov (8.8 mm). No heavy-rain day."*
- **Hover** a point to see that day's exact numbers.
- **"Today"** includes Open-Meteo's forecast for the rest of the day.
- **AQI here is a model estimate** (CAMS, about a 40 km grid), not a ground
  station, the same as everywhere else in LUVIA.
- **Why not pictures?** Radar and satellite images were shown here before,
  but most viewers could not read them. The charts show the same idea
  ("was this weather unusual for this place?") in a form anyone can read.
  The **radar check itself still runs in the background**. It still helps
  decide whether a report is "Confirmed danger"; only the picture was removed.

### 6.2 Title, place and severity

e.g. **"Weather observation — Nagpur"**, *Nagpur, Maharashtra*, and a
coloured severity label (Low / Medium / High / Critical).

### 6.3 Four facts

- **Reported time:** when the reading was taken (India time).
- **Event type:** "weather observation" for a normal reading, or the hazard
  name (heavy rainfall, thunderstorm, strong wind, heat, cold wave, snow).
- **Verification status:** see section 9.
- **Credibility score:** a confidence number between 0 and 1 (e.g. 0.7 =
  fairly confident, 0.9 = very confident). "Not available" means no
  confidence has been calculated, usually a normal, unconfirmed reading.

### 6.4 "Why this is flagged"

A yellow box listing the **reasons** in plain words, for example:

- "air temperature 0.5 °C (cold-wave range)"
- "IMD yellow for Coimbatore today: Heavy Rain, Thunderstorm & Lightning"
- "Cross-check: airport VANP, Open-Meteo model, radar Nagpur agree on
  humidity, rain, temperature, wind"
- "Cross-check: sources disagree on temperature, airport VABB 30.0 °C vs
  Open-Meteo model 27.4 °C"

Every colour and status on the site can be explained by these reasons.

### 6.5 Description

A one-line summary of the main measured numbers, e.g.
*"Temperature: 22.3 °C, Humidity: 45 %, Rainfall: 0.0 mm"*.

### 6.5b Air quality

A small box shows the city's **AQI** (India's CPCB scale) as a coloured
number, its level (e.g. "Very Poor"), the main pollutant, PM2.5 and PM10
(24-hour averages), and one line of health advice for that level. It comes
from a computer model (section 3.8) and does not change the report's
severity.

### 6.6 Evidence & sources

This section shows **each witness separately**, in plain language.

**First, the agreement table** (green box = agree, yellow box = partly
disagree). Example for Nagpur:

| | Station | Model | Radar | |
|---|---|---|---|---|
| Temperature | 22.0 °C | 22.3 °C | — | Agree |
| Humidity | 50 % | 45 % | — | Agree |
| Wind | 4 km/h | 9 km/h | — | Agree |
| Rain | Haze | 0.0 mm last hour | Dry | Agree |

**Then one card per source:**

- **Airport card** (green "MEASURED" badge): airport name and code,
  temperature, humidity, wind with direction, gusts, visibility in km,
  pressure, and weather in words ("Haze", "Heavy thunderstorm with
  rain"). Link: that airport's recent reports.
- **Open-Meteo card** (blue "MODEL ESTIMATE" badge): the calculated
  values for the city centre, including rain in the last 1 hour and
  24 hours and cloud cover.
- **Radar card** (green "MEASURED" badge): "IMD Doppler radar — Nagpur",
  rain result ("No rain (no echoes)", "Light rain", "Heavy rain"…),
  strongest echo (in dBZ, see dictionary), how much of the area around the
  city shows rain, and the picture time.
- **"Original …" (folded):** the untouched raw data, for experts only.

### 6.7 "How sure are we?" box

Under "Why this is flagged". It shows:

- **The trust label in plain words**, with a one-line meaning (section 9.1),
  and "· by a reviewer" if a person decided it.
- **"Backed by N independent sources: Airport · Model · Radar"**, the
  sources that stand behind this reading.
- **Re-check now** (the big blue button). The server asks the weather
  model, the city's airport station and the nearest IMD radar **again,
  right now**, stores the new data, and compares them. After a few seconds
  you see the result, e.g. *"Re-check done · Sources agree. Fresh reading
  from 8:30 pm. 2 sources: Airport station, Weather model. 4 checks agree,
  0 disagree."* Each check is listed (temperature 18 °C vs 17 °C → agree…).
  The panel then shows that fresh reading.
- **Reviewer decision:** after looking at the evidence, a person can press
  **"It really happened"** (→ *Verified*) or **"False alarm"**, with an
  optional note such as "confirmed by local news". The note is shown on the
  report. **Undo review** brings back the automatic label. Automatic checks
  never overwrite a reviewer's decision.

---

## 7. The other pages: Analytics, Verification, About

- **Analytics:** four headline numbers (places watched, flagged right now,
  confirmed by 2+ sources, IMD orange/red districts today) and seven
  charts. Each answers one question and shows a one-line takeaway. Under
  each chart, two buttons open more on demand: "How to read this chart"
  (simple pointers) and "See the numbers" (a table). Both stay closed at
  first:
  - *Flagged places over time*: how many places were medium or worse at
    each 15-minute update in the last 48 hours. Only the time LUVIA was
    recording is drawn; each period when the server was off is shown as a
    thin grey line labelled with how long it lasted (e.g. "19 h off").
  - *How serious is it right now?*: every place's latest reading split
    into normal / medium / high.
  - *Can we trust the readings?*: verified / corroborated / needs review
    / unverified. Each place is judged by its best-checked reading in the
    last hour, because airports report only every 30 minutes.
  - *What kind of hazards did we measure?*: all 8 hazards LUVIA watches
    (air pollution, cold, fog, heat, heavy rain, snow, strong wind,
    thunderstorm), with 0 for the ones that did not happen. Air pollution
    counts cities whose AQI is above 200 ("Poor" or worse); hover the bar
    to see each city's AQI. And
    in how many places.
  - *Which states had trouble?*: states with flagged places (hover to see
    which cities).
  - *Today's official IMD warnings*: what IMD warns about today, by
    yellow / orange / red.
  - *Is it getting better or worse?*: IMD warnings for today and the next
    4 days.
- **Verification console:** a table of reports to inspect, with tabs for
  *needs review*, *verified*, *reviewed by a person* and *all*. Each row
  shows its trust label and which sources back it (e.g. "Airport · Model ·
  Radar"). **Inspect** opens the report on the main map, where you can
  re-check it or give a reviewer decision (section 6.7).
- **About:** a short description of LUVIA.

---

## 8. How LUVIA decides how serious something is (severity)

LUVIA uses **official IMD rules** wherever they exist. A reading is
compared with these limits:

| Danger | Medium | High | Critical | Where the rule comes from |
|---|---|---|---|---|
| Rain in 24 hours | 64.5 mm or more ("heavy") | 115.6 mm ("very heavy") | 204.5 mm ("extremely heavy") | IMD rainfall categories |
| Rain in 1 hour | 30 mm | 50 mm | 100 mm (cloudburst) | IMD cloudburst definition + international practice |
| Heat | 40 °C | 45 °C (heat wave) | 47 °C (severe heat wave) | IMD heat-wave rules |
| Cold | 4 °C or less | 2 °C or less | — | IMD cold-wave rules (plains) |
| Wind gusts | 62 km/h (gale) | 89 km/h (storm) | 118 km/h (hurricane force) | Beaufort wind scale |
| Fog (airport visibility) | 500 m or less (moderate fog) | under 200 m (dense fog) | under 50 m (very dense fog) | IMD fog categories; only when no rain or snow is falling |
| Weather type | thunderstorm, heavy rain, heavy snow | thunderstorm with hail, violent showers | — | International weather codes |

Then:

- **The worst danger wins.** If a city has normal temperature but heavy
  rain, it is rated by the rain.
- **IMD warnings can raise the level.** If IMD has an orange (high) or red
  (critical) warning for that district today, the report is raised to at
  least that level, even if our own reading looks calm. A yellow watch
  raises it to medium.
- **LUVIA never lowers** a level that was already set higher.
- **IMD warnings are attached only to the newest reading** of each place
  (within the last 3 days), because today's warning is about today, not
  last week.

> **Example: why Leh is red/high at night.** In November, Leh (Ladakh)
> drops to about 0 °C at night. 0 °C is below IMD's 2 °C cold-wave limit,
> so the reading is rated **high**. That is correct by the rule, even if it
> is normal for Leh in winter. (The rule is written for the plains, a
> known limit, see section 13.)

---

## 9. How LUVIA decides whether to trust something (verification)

This is the most important idea in LUVIA: **one source alone is not
proof.** Just like a journalist wants two independent witnesses, LUVIA wants
independent sources to agree.

### 9.1 The trust labels

Every reading shows **how many independent sources back it** (e.g. "3
sources: Airport · Model · Radar") and one of these labels:

| Label on the site | Colour on map | Meaning in plain words |
|---|---|---|
| **Not confirmed** | thin white ring | A normal reading with **only one source**, or where sources differ on something minor. *This is not bad.* It just means "not double-checked". |
| **Sources agree** | solid blue ring | A **normal, everyday reading** that **2 or more independent sources agree on**. E.g. the airport thermometer, the weather model and the radar all say "22 °C, dry". |
| **Needs review** | dashed orange ring | **A human should look at this.** Something serious was seen but not confirmed, or IMD has a warning but our measurement doesn't show it, or the sources disagree about a medium-or-worse event. |
| **Confirmed danger** (verified) | solid green ring | **A real danger confirmed by two independent sources** (an official IMD orange/red warning + our measurement of the same kind of danger, or radar heavy rain + our measured heavy rain), **or confirmed by a reviewer**. |
| **False alarm** | grey | A **reviewer** looked and decided it was not real. |
| **Pending** | — | Waiting for a check (rarely used). |

(Inside the database and the API the same labels are stored as
`unverified`, `corroborated`, `needs_review`, `verified`, `rejected` and
`pending`.)

### 9.2 Who counts as an independent witness?

There are three "roles":

1. **The model:** Open-Meteo (a calculation).
2. **The station:** the airport (METAR), and in future, IMD's own stations
   (real thermometers etc.). A city without its own airport uses a
   **nearby airport within about 45 km**, e.g. Gurugram uses Delhi airport
   (14 km), Thane uses Mumbai (18 km), Kohima uses Dimapur (41 km). The
   distance is stored with every report. This gave 13 more cities a second
   source, so 51 of the 58 cities now have an airport. Pune, Shimla,
   Gangtok, Port Blair, Kanpur, Prayagraj and Jodhpur still don't: their
   airports publish no reports, or none is close enough.
3. **The radar:** IMD radar (real rain detection).

Plus the **official opinion:** IMD district warnings.

### 9.3 What is compared

| Check | Compared between | Counts as "agree" if the difference is at most |
|---|---|---|
| Temperature | airport vs model | 2.5 °C |
| Humidity | airport vs model | 15 percentage points |
| Wind | airport vs model | 10 km/h |
| Rain or no rain | every pair of model, airport, radar | both say "wet" or both say "dry" |

Some readings are honestly **"not sure"** and are left out of the rain
check rather than forced:

- the model shows only a tiny bit of rain (more than 0.1 but less than
  0.5 mm in an hour),
- the radar shows only a few scattered spots of echo near the city.

**Air pressure is deliberately not compared.** Airports report pressure
adjusted in one way (for aircraft altimeters), the model in another way
(adjusted to sea level). In high places like Leh these differ for normal
reasons, so comparing them would create false alarms.

### 9.4 The rules, step by step

0. If a **reviewer** decided (verified or false alarm), that decision
   stays. Nothing automatic changes it.
1. If the report is **already verified** (IMD rule), it stays verified.
2. If it is a **rain or thunderstorm danger** (medium or worse) **and** the
   radar shows **heavy** rain **and** no source disagrees → **Confirmed danger**
   (confidence 0.85).
2b. If it is a **measured danger** (medium or worse) and **the model and
   the airport each show that same danger on their own** (LUVIA's
   thresholds applied to each source separately), and they don't disagree
   on the value behind it → **Confirmed danger** (confidence 0.85). Example: Leh,
   model -0.2 °C and Leh airport 0.0 °C, both in the cold-wave range: two
   independent thermometers say the same thing.
3. If sources **disagree** about something:
   - and the report is medium or worse → **Needs review**,
   - and the report is low → stays **Not confirmed**, with the
     disagreement written in the reasons.
4. If at least **two different roles** are present and at least **two
   checks** agree (and nothing disagrees) → **Sources agree**
   (confidence 0.7).
5. Otherwise → unchanged.

### 9.5 A real example: Nagpur, 28 November 2026, 9 pm

- **Open-Meteo (model):** 22.3 °C, humidity 45 %, wind 9 km/h, 0.0 mm rain.
- **Nagpur airport VANP (station):** 22.0 °C, humidity 50 %, wind 4 km/h, haze
  (no rain).
- **Nagpur radar:** no rain echoes near the city.
- **Checks:** temperature ✓ (0.3 apart), humidity ✓ (5 apart), wind ✓
  (5 apart), rain ✓ (all three dry).
- **Result:** **Sources agree**, confidence 0.7, reason:
  *"Cross-check: airport VANP, Open-Meteo model, radar Nagpur agree on
  humidity, rain, temperature, wind."*

### 9.6 A real example of disagreement: Mumbai

- Airport VABB: 30.0 °C. Model: 27.4 °C. Difference 2.6 °C (more than 2.5).
- Result: stays **Not confirmed**, reason:
  *"Cross-check: sources disagree on temperature, airport VABB 30.0 °C vs
  Open-Meteo model 27.4 °C."*
- Why that's fine: the airport is near the coast and concrete runways; the
  model estimates the city as a whole. Differences like this are normal,
  and LUVIA reports them honestly instead of hiding them.

### 9.7 What about cities with only the model and the radar?

Then only **one** check is possible (rain or no rain). One check is not
enough to say "Sources agree", so it stays **Not confirmed**, but the
reason "model and radar agree on rain" is still recorded.

### 9.8 Checking again on demand, and the human reviewer

- **Automatic:** every new airport or radar report triggers the check above
  for that reading, so nobody has to press anything.
- **"Re-check now"** (details panel): fetches **fresh** data from the
  model, the airport and the radar for that one city, then checks the
  city's **best-checked reading of the last hour**. It picks the reading
  with the most sources, then the newest, because airports report only
  every 30 minutes while the model reports every 15. Takes about 5 seconds.
- **Reviewer decision:** a person settles a case the machines can't, e.g.
  a "Needs review" report confirmed by local news. *It really happened* →
  Verified; *False alarm* → False alarm. The decision, the note and the
  automatic label it replaced are saved, so *Undo review* brings the
  automatic label back.
- Reviewed reports are always kept when old data is cleaned up
  (section 12).

---

## 10. How LUVIA reads the radar pictures

IMD gives radar only as **pictures**, not numbers. So LUVIA "looks" at the
picture, a bit like a person would, but very carefully.

### 10.1 What a radar picture contains

*(Open the Radar tab of any recent report near Nagpur, Hyderabad or Jaipur to see one while reading this.)*

- **A big square map** on the left: the radar is exactly in the middle;
  the square reaches 250 km in every direction. District borders and town
  names are drawn on it.
- **Coloured patches** on that map wherever there is rain.
- **A colour scale (legend)** on the right: from dark purple (weak, 20
  dBZ) through blue, white, yellow, orange to red (very strong, 60 dBZ).
- **The time** in big digits, e.g. **15:22:20Z** (Z = UTC, which is India
  time minus 5½ hours), the **date** (28 NOV 2026), and the India time
  below (20:52:20 IST).
- Two side panels showing rain height (not used by LUVIA).

### 10.2 The steps LUVIA follows

1. **Download** the latest picture from each of the 10 readable stations
   (Agartala, Bhopal, Delhi, Goa, Hyderabad, Jaipur, Karaikal, Mohanbari,
   Nagpur, Paradip).
2. **Check the picture's layout.** Only one layout (880 × 720 pixels) is
   understood. The other 21 stations use about 15 different layouts; LUVIA
   still *shows* their pictures but does not *read* them, rather than risk
   reading them wrongly.
3. **Find the map square** by looking for its solid black border line.
   From its size, LUVIA knows how many pixels make one kilometre.
4. **Read the colour scale** of *this* picture (each station uses slightly
   different colours), so LUVIA knows "this exact shade of yellow = 46 dBZ".
5. **Read the time printed on the picture.** LUVIA compares the shapes of
   the digits with stored examples of every digit. If even one digit is
   unclear, the picture is **not used**.
6. **Check that the picture is fresh:**
   - its **date** must match the date shown on most other stations' pictures,
   - its **time** must be within the last **60 minutes**.
7. **Find the city on the picture** using its distance and direction from
   the radar, and look at a **circle of 10 km** around it.
8. **Count the rain pixels** in that circle, ignoring:
   - anything within **4 km of the radar** itself (radars always "see"
     nearby buildings and hills, called *ground clutter*, plus the
     station's own marker),
   - **lonely pixels and thin lines**: a pixel only counts if at least 3
     of its 8 neighbours are also rain. Real rain forms patches; map
     symbols (like the little aeroplane at an airport) and radio
     interference (thin straight streaks) do not.
9. **Decide:**

   | What the circle shows | LUVIA says |
   |---|---|
   | rain on less than 2 % of the circle, or weaker than 20 dBZ | **No rain** |
   | rain on 2–5 % | **Isolated echoes**: *not conclusive*, not used for checks |
   | more, mostly under 30 dBZ | **Light rain** |
   | 30–40 dBZ | **Moderate rain** |
   | 40–50 dBZ | **Heavy rain** |
   | 50 dBZ or more | **Intense rain / possible hail** |

10. **Save the result** (only the numbers, not the picture) as an extra
    source for that city's current report, then **re-run the trust check**
    (section 9).

### 10.3 The big surprise: old pictures pretending to be new

While building this, we found that IMD's website says *every* radar
picture was "last updated" at the same moment, even when it isn't true.
On 28 November 2026:

- the **Goa** radar picture was actually from **5 November** (23 days old),
- the **Delhi** radar picture was from **26 November** (2 days old).

If LUVIA had trusted the website's "last updated" time, it would have used
3-week-old pictures to "confirm" today's weather. That is why LUVIA reads
the time printed **inside** the picture and compares dates between
stations. On that day, Goa and Delhi were correctly rejected; the other 8
stations were used.

### 10.4 One small, safe guess

The digit **9** never appeared in any picture we could collect (radar times
that day never contained a 9). In this style of lettering, a 9 is the same
shape as a 6 turned upside-down, so LUVIA uses that shape. If the guess
were wrong, the only effect would be that radar pictures are *skipped*
between 9:00–9:59 and 19:00–19:59 UTC. It can never produce a wrong time,
because an unrecognised digit always means "don't use this picture".

---

## 11. How the 7-day history charts work

- When you open an incident, **your browser** asks Open-Meteo for that
  place's last 6 days plus today. It sends two requests: one for
  weather, one for air quality. LUVIA's own database is not used here,
  because the server does not run all the time and would leave gaps.
- **Weather:** Open-Meteo gives daily values directly: high and low
  temperature, total rain, strongest gust.
- **AQI per day:** Open-Meteo gives pollution levels for every hour. For
  each day LUVIA uses India's CPCB rules:
  - PM2.5, PM10, NO2 and SO2 are averaged over the day.
  - For O3 and CO, the worst 8-hour average is used.
  - Each pollutant gets a score from CPCB's table, and the **highest score is
    the day's AQI**. That pollutant is named as the main one.
  - This is the same method as the backend's live AQI.
- **Lines** are drawn smooth (the "monotone" curve style), so they never
  swing above or below the real values between days.
- **Hazard lines** use the same limits as LUVIA's severity rules
  ([section 8](#8-how-luvia-decides-how-serious-something-is-severity)). They
  appear only when the values come close, so a calm week isn't squashed flat
  at the bottom of the chart.
- Answers are kept in the browser for **30 minutes**, so reopening the same
  city is instant.

---

## 12. Keeping the database from filling up

LUVIA collects about **5,600 readings per day**. Without care, the database
would grow by about 250 MB per month, and the free plan (0.5 GB) would be
full in about 2 months. So every night at **3:30 am** a clean-up runs:

| Age of a normal reading | What is kept |
|---|---|
| Last 48 hours | everything (every 15 minutes) |
| 2 to 7 days | 1 reading per city per hour |
| 7 to 30 days | 1 reading per city per 6 hours |
| Older than 30 days | deleted |

- **Important readings are kept for a full year:** any measured danger,
  anything high or critical, anything verified or needing review, and
  anything someone re-checked or reviewed. ("Sources agree" readings are
  everyday readings, so they follow the normal table above.)
- When keeping "1 per hour", LUVIA keeps the reading with the **most
  sources** (e.g. the one that has airport and radar attached).
- **Official alerts** are deleted 30 days after they expire, and **IMD
  warning records** 30 days after their date.
- Test/demo data is never touched.

---

## 13. What LUVIA cannot do (honest limits)

- **It covers 58 cities, not every village.** Places in between are not
  measured directly (but the live weather card works for any place).
- **The weather model is an estimate.** It can be a few degrees off,
  especially near coasts and mountains. That's why we cross-check it.
- **Only 10 of 31 radars are read automatically**, and on a given day some
  of them are stale (like Goa and Delhi on 28 Nov). Many cities therefore
  have no radar check.
- **Radar sees rain, not everything.** Heat, cold, fog and wind are not
  visible on radar.
- **Airports close at night** in some cities, so there may be no airport
  reading.
- **The cold-wave rule is written for the plains.** Hill and mountain
  places (Leh, Shimla…) are often flagged "high" in winter even when that
  is normal for them.
- **IMD's own station data** is not yet available (waiting for IMD's
  approval).
- **"Sources agree" and "Confirmed danger" are strong signals, not absolute proof.**
  They mean "independent sources agree", which is exactly what a careful
  human would check first.
- **The 7-day charts depend on Open-Meteo.** If it is down, the panel says
  the history could not be loaded; everything else still works.

---

## 14. Frequently asked questions

**Why do most dots say "Not confirmed"? Is something broken?**
No. Most readings are normal weather in cities that have only one source
at that moment (the model reports every 15 minutes, airports only every
30). "Not confirmed" just means "not double-checked". It does not mean
"wrong". Press *Re-check now* to see the newest comparison.

**Why is a dot blue but the city has an IMD yellow warning?**
Blue means LUVIA's *measurement* is low right now. An IMD yellow *watch*
raises the newest report to medium (orange). Look at "Why this is flagged"
in the details panel; every colour has its reason written there.

**Why does "High priority" show 15 but I see only 2 red dots?**
"High priority" counts IMD **districts** with orange/red warnings across
all of India (about 750 districts), while the map shows LUVIA's **58
cities**. Most warned districts are not among our 58 cities.

**Why is there no Air quality tab for some places?**
The air-quality model had no data for that spot, so the tab is hidden.

**Why does "Today" look different from what I feel outside?**
Today's point includes Open-Meteo's forecast for the rest of the day, and
the numbers are a model estimate for a roughly 10 km area.

**Why did a city change from "Sources agree" back to "Not confirmed"?**
A new source arrived (e.g. a new airport report) that disagrees. LUVIA
re-checks every time a new source is attached.

**Does LUVIA store my location?**
No. The live weather card sends your location only to Open-Meteo (for the
weather) and BigDataCloud (for the place name), and only after you allow
it in your browser. LUVIA's server never receives it.

**What does "Re-check now" change?**
It fetches fresh data from every source for that city, stores it, and runs
the same trust check. It cannot make a report "verified" unless the
sources really agree. Only a reviewer can confirm a report by hand.

**Are the Disaster alerts written by LUVIA?**
No. They are official government alerts from SACHET, shown exactly as
issued.

---

## 15. Dictionary of words used on the site

| Word | Meaning |
|---|---|
| **API** | A doorway through which one computer program asks another for data. "API connected" = the website can reach the LUVIA server. |
| **Backend / server** | The part of LUVIA that runs on a computer in the background, collects and checks data. |
| **Frontend / dashboard** | The website you look at. |
| **Database** | Organised storage of all readings and alerts. |
| **Reading / observation / report** | One set of weather numbers for one place at one time. |
| **Incident / event** | Used loosely on the site for a report. A "hazard event" is a report showing danger (heavy rain, storm…). |
| **Severity** | How serious: low, medium, high, critical. |
| **Model / model estimate** | Weather calculated by computers (Open-Meteo), not measured by an instrument at that spot. |
| **Measured** | Read by a real instrument (airport station, radar, satellite). |
| **METAR** | The coded weather report airports publish every 30–60 minutes. |
| **ICAO code** | An airport's 4-letter code, e.g. VIDP (Delhi), VABB (Mumbai). |
| **IMD** | India Meteorological Department, India's official weather agency. |
| **NDMA / SACHET** | National Disaster Management Authority / its alert system. |
| **CAP** | Common Alerting Protocol, the international format for official alerts. |
| **SDMA** | State Disaster Management Authority. |
| **CWC** | Central Water Commission (rivers and floods). |
| **INCOIS** | Indian National Centre for Ocean Information Services (sea, waves, tsunami). |
| **Day 1** | Today, in IMD's 5-day district warnings. |
| **Doppler radar** | A machine that detects rain by bouncing radio waves off raindrops. |
| **dBZ** | The unit for how strong a radar echo is. Roughly: under 20 = nothing, 20–30 light rain, 30–40 moderate, 40–50 heavy, 50+ very heavy / hail. |
| **Echo** | Radar signal coming back from rain. |
| **Ground clutter** | False echoes from buildings, hills and trees close to the radar. |
| **UTC / Z** | World standard time. India time (IST) = UTC + 5 h 30 min. "15:22Z" = 8:52 pm IST. |
| **Infrared** | A "heat picture". In weather satellite infrared, cold things (high clouds) look white. |
| **True colour** | A normal photo, as a human eye would see it. |
| **Sources agree** (corroborated) | A normal reading that 2 or more independent sources agree on. |
| **Not confirmed** (unverified) | Only one source, or a minor difference between sources. Not wrong. |
| **False alarm** (rejected) | A reviewer decided the report was not real. |
| **Confirmed danger** (verified) | A danger confirmed by two independent sources, or by a reviewer. Only for dangers, so it is small on calm days. |
| **Double-checked** | A place backed by 2 or more independent sources that agree: normal weather or a confirmed danger. The main trust number on the dashboard. |
| **Needs review** | A human should look at it. |
| **Credibility / confidence score** | 0 to 1: how sure LUVIA is. |
| **Humidity** | How much water vapour is in the air, in percent. |
| **Dew point** | The temperature at which air would form dew; used to calculate humidity from airport reports. |
| **Gust** | A short, sudden burst of wind, stronger than the average wind. |
| **hPa** | Hectopascal, the unit for air pressure. Normal is about 1013. |
| **UV index** | Strength of the sun's burning rays. 0–2 low, 3–5 moderate, 6–7 high, 8–10 very high, 11+ extreme. |
| **Retention / clean-up** | The nightly job that deletes or thins out old routine data. |
| **Whitelisting** | Being added to an approved list (needed for IMD's station data). |

---

## 16. For the curious: where each piece lives in the project

You don't need this to use LUVIA, but if you ever want to point a developer
to the right place:

| Topic | Where |
|---|---|
| Full history of every change, with reasons | `CHANGELOG.md` (project root) |
| List of the 58 cities | `backend/app/ingestion/locations.py` |
| Collecting from each source | `backend/app/ingestion/adapters/` (one file per source) |
| The "collect → check → store" steps | `backend/app/ingestion/live_pipeline.py` |
| Timetable (every 10/15/30 min, nightly clean-up) | `backend/app/services/ingestion_scheduler.py` |
| Seriousness rules (section 8) | `backend/app/ai/severity.py` |
| Trust / cross-check rules (section 9) | `backend/app/ai/corroboration.py` |
| Radar picture reading (section 10) | `backend/app/ingestion/adapters/imd_radar_adapter.py` and `radar_stations.py` |
| Database clean-up (section 12) | `backend/app/services/retention.py` |
| Main page | `frontend/src/features/live-map/` |
| Details panel, 7-day charts, evidence | `frontend/src/components/EventDetails.jsx`, `WeatherHistory.jsx` (+ `services/weatherHistoryService.js`), `SourceEvidence.jsx` |
| "How sure are we?" box, Re-check now, reviewer | `frontend/src/components/VerificationBox.jsx`, `services/verificationService.js` → `backend/app/api/verification.py` (`POST /verify`, `POST /verify/review`), `recheck_city()` in `backend/app/ingestion/live_pipeline.py` |
| Live weather card | `frontend/src/features/live-map/LiveWeatherCard.jsx` |
| Chatbot | `Chatbot/` |
