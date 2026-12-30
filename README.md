# DropCatch Software

A drop-catching console you run on your own computer or server. Watch expiring
domains, predict when they'll be released, and race registration requests
across your own registrar accounts the moment they drop.

Runs on your machine with your API keys. A caught domain lands directly in your
own registrar account.

## What's in it

| Screen | What it does |
|---|---|
| **Today** | The start screen, in big colour tiles: the best name about to drop with a button to catch it, a countdown to the next deletion run on a UTC day timeline, how many kept names are free right now, anything that needs you, and the best free and dropping names. Click a score to open its full breakdown. |
| **Daily drops** | Every day (at the hour you pick, UTC; on by default, and a list that fails to download is tried again an hour later) DropCatch downloads lists of names that **dropped yesterday** and names **expiring soon**, scores every name, keeps the best, and asks the registry about each of them. You see the best names as soon as they are scored; whether they are still free and in which extensions they are taken fills in over the next minutes. Names the registry reports as free are listed under *Free now*: anyone can register them at the normal price, so you pick what you want and press *Register* (one click, through your registrar account). Names still expiring show their stage and estimated drop date; press *Watch* and you're emailed when they drop. Out of the box it uses the free WhoisFreaks feed on GitHub (10,000 dropped and 10,000 expiring names a day, a sample of all drops), plus [NameBio.com](https://namebio.com)'s free Verisign drop-order file: every .com and .net name in the coming deletion runs (about five days, over 100,000 names a day), with its day and its place in that run. Each day keeps its own best names; choose a day under *Drops on*. Add any address that serves a CSV or TXT list, such as a drop-list service you subscribe to, or import a file you downloaded, such as an ExpiredDomains.net member export. On a day NameBio limits downloads, the page says so: download its file in your browser and drop it on the page, and it takes the place of that day's download. Only names scoring at or above your auto-register minimum (**95** by default) are ever bought without you, only if you switch that on, and only after every check is done. |
| **Register, wherever a name is free** | *Register* stands beside every free name: on Today, Daily drops, City + service, Dictionary words, Short names, Brand names, Live Twins, My filters, the Shortlist, Auto-register, the Availability checker, Compare and the name's own page. Tick several names to register them together, up to 50 at a time. A window first shows what each one costs now and every year after, through which account, and what you should know: a premium price, a trademark, nearly the same name you already have. Nothing is bought before you press *Register* there. You can close it while the orders run, stop the rest, and try the ones that didn't work once more. |
| **TLDs column** | Daily drops, the scoring table and both closeout lists show how many other extensions (.net, .org, .io, .co and so on) are already registered with the same name: a sign that others want it. DropCatch asks the registries for the best names of each list (the top 100 by default, settable), and uses Estibot's count from GoDaddy's files where it has one. Hover the number to see which extensions are taken, and filter by *TLDs from*. For Daily drops and Dynadot closeouts the count covers the 50 most-used extensions as one figure, **taken / answered** (for example 5/49): .net, .org, .co, .biz and .app are asked at their registries (exact), the rest (.io, .ai, .info, .de, .uk, .xyz, .shop, .us and so on) over a public DNS resolver, fast but approximate (a name registered without nameservers reads as free; extensions that answer for every name are left out). The registry of .io, .ai and .info stops answering after about 200 questions, so those are kept for the names you watch. Hover the number to see the extensions. A green **+N bonus** beside the score (not part of it) marks names also taken in the major extensions: .com/.ai/.io 6, .net/.org/.app/.co 5, .info/.biz/.us/.de/.uk/.shop/.online 4, at most 12. It counts towards your auto-buy minimum (switch it off under Score settings). It was tuned on names that dropped on 22 December 2026 and then checked on 2,336 names of the next day: of the 50 it ranked highest there, others took 66% at the drop, against 50% by score alone. For names still free after the drop it hardly helps. Daily drops counts every kept name of every drop day over 12 common extensions, and the best of each day precisely. It matters: of 560 good names that dropped on 22 December, others registered 27% of those used in no other extension, 58% of those used in one and over 90% of those used in two or more. |
| **Left after the drop** | Once the .com run is over (14:00 UTC, settable) the registry is asked again about the day's best names. The ones nobody caught are listed at the normal price, with one alert, and stay for three days while they are free. |
| **Used elsewhere** | 3,000 names of the next drop that score just below the cut are checked in other extensions. Those already registered in two or more get their own tab, because the score alone would have hidden them. |
| **Expired closeouts** | Two separate lists of names nobody bid on in expired auctions, now sold first come, first served: **GoDaddy closeouts** (GoDaddy's public file of about 270,000 Buy Now names from $5, no account needed) and **Dynadot expired closeouts** (loaded through your Dynadot API key; per Dynadot's help pages the price drops from $30 to $15 to $5 over three days). Each list is scored and the best are kept with price, TLD count, GoDaddy's valuation, age, the date and time it ends (UTC) with the time left, and a link that opens the name at GoDaddy or Dynadot; filter by score, price, age, extension and TLDs, export to CSV, run on demand or every day, and get each list by email. Closeouts are never bought automatically: open a name to buy it at the registrar. GoDaddy's file gives the time of the next price drop, not the end, so DropCatch works out today's price ($50, $40, $30, $11, $5), the next drop and the real end. Press the bell beside a price to be alerted about 10 minutes before a name drops to the price you want. |
| **Manual race** | Paste a list, set the interval in milliseconds, and race every registrar in your pool at once (or only the ones you pick). Shows the requests per second it adds up to. Every response appears live, numbered within its run, with its status, error code and HTTP code; filter them, sort newest or oldest first, export to CSV. A catch stops that domain instantly. |
| **Day plan** | The best names of the next drop, with a suggestion for each: race it yourself, backorder it, both, or skip it, and why. It uses how often such names are taken, your own results, your minimum score, the trademark check and your limits, and warns when names drop so close together that one account can't ask for all of them often enough. Then choose which one goes first, or give one to another account. A message each morning lists them. It only suggests. **Rivals** is the chance that someone else takes a .com or .net name at the drop, from its score and its use in other extensions; it learns from your own lists every day. |
| **Likely profit** | Beside each estimated price: what a name like it brings in on average, after the cost, renewals and a 15% sales fee. The chance of a sale counts only for the share of such names that anyone wanted when they dropped, because most free names have no buyer. *Pick for my budget* in Day plan ticks the best ones your limits leave room for. An estimate, not a promise. |
| **Who might buy it** | Click a price: DropCatch opens the front page of each site on the same name in other extensions and shows which are real websites. It writes to nobody. Up to 100 names a day are looked up ahead, so the answer is there when you open them: the ones you starred, watch or own, then the best of Daily drops (Settings, *Look for possible buyers by itself*). Don't offer a name to the owner of a trademark on it. |
| **Check before the drop** | Day plan: tries every account's keys, contact and balance, your limits and the planned names, without buying. Runs by itself at 11:30 UTC on days with planned names and alerts you if something would stop a purchase. |
| **More drop lists** | The day's .org, .xyz, .info, .top, .online, .shop, .store, .site, .app, .vip, .biz, .pro and .bond names from [PendingDelete.net](https://pendingdelete.net), with the minute each one drops, and optionally the Swedish registry's .se names. Switched off at first where the app already buys or watches names by itself. |
| **Shortlist** | Press the star beside any name, on any list. The Shortlist page keeps them together with your notes, and asks the registry where each one stands now: free, about to drop, taken, in an auction. Free ones have a *Register* button, dropping ones a *Watch* button. From eight starred or bought names on, names like them get a heart and sort first among equal scores. It only adds, and automatic buying doesn't count it. The crossed-out eye on any list hides a name everywhere; the Hidden tab brings it back. |
| **Ask Claude** | Settings, *Ask Claude*: get a small file, install it in the Claude app on the same PC (Settings, Extensions, Advanced settings, Install Extension), and ask in a normal chat, for example "Which names in DropCatch are worth buying under $50?" Claude looks up names, scores, prices, possible buyers and your own names here, compares them and explains its pick. It can only read: it buys and changes nothing, and never sees registrar accounts, keys or the people behind your offers. What it looks up becomes part of your chat with Claude. DropCatch must be running. *Disconnect* ends it at once. |
| **Compare** | Tick two to five names and press Compare: status, score, price, profit, rivals, past use, blocklist and trademark side by side. |
| **Checks on a name** | Click a price: whether the name is on a list of phishing sites (checked on your computer; the app won't buy a listed name by itself unless you allow it), whether SURBL lists it, what it was used for before (Wayback Machine, on the button), and the closest sales from a file you import and your own sales. |
| **Rehearse a drop** | Day plan: a race for up to 12 names at the real time and pace, against a simulator. Afterwards the registry's own times show whether your requests would have been in time, and whether the PC stayed awake. Nothing is bought. |
| **Scheduled windows** | Give a domain its drop date, start and end time (UTC), interval and registrar. The window fires on its own, with the browser closed, and keeps going after a restart. A 24-hour timeline shows when each one runs. Running windows show their progress, attempts, rate, time left and the last response, and each window has a request log you can filter, sort and export. A master switch holds every window. **Aimed at the drop**: .com and .net names are deleted one after another from 12:00 UTC in a published order, so DropCatch works out when each name's turn comes, measures the real pace after each day's run, and asks fastest around that moment (every 200 ms unless you change it). In our check on three days in December 2026, all 116 names that were taken as they dropped fell inside the span predicted from the day before. While names you race for are near, it also **follows the run as it goes**: one question to the registry every ten seconds shows how early or late the day is, and the fast part of your windows gets shorter and moves with it (Settings, *Follow the day's .com and .net run while it goes*). A **maximum price** set on Auto-register holds in windows too: your accounts are asked for their price before the window opens, and one that asks more isn't used. Optional: send the names above a score of your choice **through several accounts at once**; while one account has an open order for a name, the others wait. Accounts with about the same limit **take turns**: two that each allow a request a second ask half a second apart, so the name is asked for every half second. **Off on the dot**: a window is made ready before it opens, its connections stay open and waiting, and the first request leaves within a few milliseconds of the start. Windows, races and watches **share each registrar's request limit**: the next request goes to the name that needs it most (due now, then score), and none is left out. Everything else makes room: a daily list that is due while a race runs, or within ten minutes of one, waits until it is over (two hours at most). With several accounts, names set to *Best for the name* that drop together are **spread over your accounts**, and a window whose account keeps refusing goes on with another one. |
| **Auto-register** | Paste a drop list. Each name is checked every N minutes, RDAP first and WHOIS (port 43) as a fallback, and tracked through expired → redemption → pending delete → available. Registers automatically or just emails you; any available name gets a *Register now* button. A failed lookup is never treated as "available". An order that got no answer may have gone through, so its account is asked before a name is called lost. A .com that expired and was auto-renewed by the registry (as names in registrars' expired-name auctions are) is recognised as expired, with its drop estimated from the real expiry. A free name is retried every 10 seconds while it stays free; taken, rate-limited and timed-out answers never give up. Five account errors in a row (bad key, no funds) pause it as *needs attention*, and adding it again resumes it. A name is marked lost only when someone else registers it. When a name enters pending delete, a race window is armed around its predicted drop automatically. |
| **Backorders** | For names many people want. Lists the best names about to be deleted, opens each one at DropCatch.com, SnapNames, NameJet or Dynadot, and keeps track of what you ordered. With a Dynadot account, **Order now** places the backorder through its API (after you confirm), and *Read from Dynadot* adds orders you placed on its site (that needs the account's secret key). After the drop DropCatch asks the registry who got the name and tells you; mark it *Won* with its price and it joins your portfolio. Open backorders count in your spending limits on the day the name drops, and **Stop all buying** blocks placing new ones. |
| **City + service** | Its own tab for geo names, a place followed by a service: KuwaitDiving.com, CaymanCarRental.com, MallorcaPrivateChef.com, AustinPlumber.com. It does not make up names: it finds them among expired domains. **Scan now** scans the lists the app checks (the daily drop lists, GoDaddy closeouts, Dynadot closeouts and GoDaddy's 1.1M expired auctions) and asks the registry which of the dropped and expiring ones are free. **Paste a list** evaluates any list you paste or load from a file (one name a line, or the first column of a CSV) the same way. These names often score low in general scoring (long, specific), so the tab keeps every match and ranks them by a **geo value** of their own: size of the place, kind of service (legal, health, travel and home services first), extension and length. Both word lists live in your database and can be edited: about **200,000 places** (every place of 500+ people in GeoNames, US counties, countries, US states, and about 400 islands, regions and resort towns) and **about 1,700 service words** in 16 categories (travel, water sports, lodging, events, food, home services, legal, medical, beauty and fitness, real estate, auto, pets, education, finance and business, retail, local info); add, switch off or import your own. Places that are also everyday words (Nice, Mobile) and matches on villages or word fragments are marked and hidden unless you show them. |
| **Dictionary words** | Its own tab for names that are **one real word** (Harbor.com, Lantern.net) or **two real words joined** (BlueFox.com, SmartLane.com), in 30 languages: English, Spanish, French, German, Italian, Portuguese, Dutch, Polish, Swedish, Danish, Norwegian, Finnish, Czech, Slovak, Hungarian, Romanian, Croatian/Serbian, Catalan, Turkish, Indonesian, Malay, Filipino and Vietnamese, plus Chinese, Japanese, Korean, Hindi, Urdu, Bengali and Russian words in the Latin spelling people type (nihao, namaste, spasibo). Like City + service it finds them among expired domains: **Scan now** scans the same lists and asks the registry about the dropped and expiring ones, and **Paste a list** evaluates your own. English words are WordNet dictionary entries (base forms; city and country names and grammar words such as *then* or *have* are left out); the other languages use common words from the bundled word-frequency lists, without words that are also English. Plurals, -ing and past forms (gardens, wedding, baked, made) are marked and hidden unless you show them. Each name gets a **word value**: one word over two, English over other languages, how common the words are, length, and the extension (.com first; country extensions, other new extensions and names under someone else's domain lower). Switch languages and two-word names on or off under **List settings**. |
| **Short names** | Names of 2 to 4 letters and numbers from the same daily lists, with a value for the letters, the pattern and the extension. |
| **Brand names** | Made-up names that are easy to say, with a value for sound, length and spelling. Dictionary words are left out. |
| **Live Twins** | Names you can get whose *twins*, the same name with other extensions, are live websites. Tick the extensions (`.com` names with a website in `.org`, `.net`, `.io`, `.ai` and `.app`, say) and choose whether a name needs one in **all of them** or in **any of them**. **Find names** goes through every name on your lists, millions of them, the best scores first: Daily drops, GoDaddy and Dynadot closeouts, auctions, City + service, Dictionary words, Short and Brand names. The page says how many names each list has, and you can leave lists out. Public name servers (Cloudflare and Google) are asked first, thousands of names a second, and only the front pages that are left are opened, once. If your network blocks that, the search takes a slower way and says so. Names that GoDaddy counts in too few extensions are passed over; untick *Use GoDaddy's count* to look at them too. What was found can be filtered by date, score, estimated price and its strength, cost, age, status, list and extension, rechecked at the registry, and hidden. A page that is for sale, parked or empty doesn't count. An address that leads to its owner's other website does. Names on your never-buy list are left out. |
| **My filters** | Describe the names you want once ("`.com`, two words, up to 12 letters, 80+"). DropCatch looks through every list and tells you when a new name fits. A filter can also ask for a **strong estimate**, so you only hear about names whose words have sold often. |
| **Domain scoring** | Scores every name from 0 to 100 the way a domain investor would, using **666 parameters**: investor and domain-industry research, what companies choose as names, and which names draw bids. Checked against real company names, auction bids and sales statistics and the bids in GoDaddy's expired-auction list: extension, length, real words and phrases people actually use, commercial keywords, city + service, numeric and short-letter value (including Chinese-market patterns and pinyin), pronounceability and the radio test, word meaning and sound, end-user demand (lead value, B2B, regulated markets), auction bids and price, SEO-buyer value from backlinks, registry history, price and sell-through estimates from sales history, what the app saw of each name on earlier days (closeout price steps fallen through, days a dropped name has lain free, how often similar drops are caught), closeout revenue against price, plus trademark, typo, hyphen, spam, policy and registry risks. It runs offline, with no AI and no paid services. Paste a list, or open a `.txt`, `.csv`, `.json` or `.zip` drop list (GoDaddy's daily expiring-auctions file works as downloaded) of up to **2,000,000 names at once**, scored on every CPU thread (100,000 names take about 12 seconds on a 4-thread server, and more cores make it faster; the workers stay ready for 10 minutes, so the next list starts at once, and they run below normal priority so a drop race always comes first; grades count the whole list, the table lists the best 5,000; for lists of 20,000+ names, history keeps those scoring 50+). Filter by score, type and extension, open any score to see every point it got or lost, and send the best names to Auto-register or a race. A free **deep check** adds registry facts (age, status codes, previous owner's parking and mail records, how many other extensions are taken). You can also import backlinks, search volume and CPC from any tool's CSV, and keyword and extension sales statistics (such as NameBio's stats files) so every word is scored on its real retail sales. Imported data stays in your own database. [NameBio.com](https://namebio.com)'s free keyword and extension statistics are downloaded once a day into your database (remove them on the scoring screen to stop that). |
| **Suggested prices everywhere** | Every list, the Today page and the score page show what a name would likely bring, and a click on it opens the range, what makes this name dearer or cheaper part by part, the yearly chance of a sale and the sales of its words (NameBio), with one button to use it as your asking price. The estimate comes from a model of 10,000 real sales to end users; on 1,717 sales it had never seen it was off by 1.6 times in the typical case, and [how it works](docs/price-estimates.md) shows its limits. Neither the score nor auto-buy uses it. Three bars show how many sales an estimate rests on (weak, fair, strong). Filter any list by **Est. price from** and by **Estimate**: *Strong only* (30 or more reported sales of each word) or *Fair or strong* (10 or more). |
| **Date filter** | Daily drops, Expired closeouts, City + service and Dictionary words can be narrowed to today, tomorrow, the next 7 days, any day in the list or a range of dates (UTC). The choice is remembered. Offers that have ended are left out unless you tick **Ended offers**, and a list more than a day old says so. **Refresh every list daily** (Settings) switches all daily lists on at once. |
| **Daily learning** | The scoring corrects itself a little every day, on your computer and without AI: it checks which of the day's deleted names were caught and which auctions drew bids, and moves a weight only when that ranks days it hasn't seen better. Every change is listed, can be undone, and never touches weights you set yourself. Starts after 5 days of names. |
| **Daily list** | Switch it on under Domain scoring and every morning (at the hour you pick, UTC) DropCatch downloads GoDaddy's public list of expired and closeout auctions (about 1.1 million names, no account needed), scores all of it in a couple of minutes, and keeps the best with their auction details: bids, price, GoDaddy's valuation, end time and a link. It can email you the list and add the names to Auto-register, so any that go unsold are caught when they drop. Run it any time with *Run now*, or from a terminal with `dropcatch daily`. |
| **Only buy the best by itself** | The score gate is on by default, at **95**: Auto-register and Daily drops only buy a name on their own when it scores 95 or more (each watch can set its own minimum). Everything below is listed for you to review. Skipped names are still watched, and you're emailed when they drop. Beside the setting you see how many names a day each minimum would have let through on the lists so far, and which ones. **Catch dropping names by themselves** (Daily drops, List settings; off at first) puts the best names of the next drop on Auto-register each day: at your minimum, taken in at least one other extension, and at most 5 a day unless you change it. |
| **Never buy by itself** | Settings: tick topics (adult, swear words, gambling, drugs, weapons, dark) or add your own words. Auto-register, the daily run and planned windows leave such names to you. Scores don't change, and your own Register button still works. Adult and swear words are ticked at first. |
| **Scoring rules** | The parameter database: every parameter with how it's measured, its points, its sources, an on/off switch and a weight you can change. See [docs/domain-scoring.md](docs/domain-scoring.md). |
| **Sales reports** | Paste what sold on a day, such as the table of a daily sales report. The app finds the names and prices in it, whatever else the text holds, keeps the 100 highest of each day and shows how close its own price estimates were. It can also learn from them: small corrections to the prices, kept only when they price the newest days better, and a small bonus in the score for words that begin to sell. For NameBio's sales that is off until you have its permission; one switch turns it on. **Sales I found** takes sales you came across yourself, from any site and any day; one that is in a daily report too is kept only once. **Sales from NameHot** come by themselves: every day the app reads the new ones at [namehot.com](https://namehot.com), whose rules allow it, with where each was sold, who reported it and how sure the price is. One that is in your own reports or finds counts there and not again. They stand beside names like them under *Closest real sales*, with a link to their page. Every day at the time you choose (19:00 at first) it reminds you to paste the sales of the day before, until they are in: in the menu, on Today and, if you use them, by Telegram or email. Your reports stay on your PC. |
| **Price alerts** | Watch Sedo asking prices, GoDaddy Auctions bids, or the registration price at any of your registrar accounts. Every change is emailed; your threshold (either way, drops only or rises only) decides which are flagged as an alert. Sparklines and a full price chart per listing. |
| **Availability checker** | A plain verdict (available, taken, expired, redemption, pending delete), an estimated drop date with a confidence label, the lifecycle timeline with what each stage means, and the registry record: registrar and IANA ID, created/expiry/changed dates, nameservers, DNSSEC, the server that answered, and the raw RDAP/WHOIS answer. Every lookup is kept in a history table with totals; register a free name from there, or send any result straight to a watch, a scheduled window or a manual race. |
| **Coupons** | Registrars and marketplaces hand out promo codes now and then. Dynadot, Namecheap, NameSilo, Name.com, Openprovider, Alibaba Cloud and Internet.bs take them through their APIs (marked *coupons* on the accounts screen). Set a default coupon on the account, or a coupon on any one race, window or watch. If the registrar refuses a code, DropCatch retries straight away at the normal price, so an expired coupon can't cost you the drop (switch that off per account if you'd rather not buy without the discount), and tells you so with the registrar's reason. A code refused for one extension is still sent for the others. Other registrars' APIs have no coupon field: GoDaddy, Spaceship, Porkbun, Gandi, Enom, Joker, Route 53, GNAME, ConnectReseller, Above.com and EPP. |
| **Registrar accounts** | Credentials per registrar, *Look up a name*, on/off switches, and drag-to-reorder. **Go-live check** (one account, or *Check every account*) signs in and tells you what would stop a purchase: refused keys, a low balance, missing contact details, a sandbox address, missing key permissions. Porkbun and Gandi also rehearse an order without placing it. It never buys anything. Requests are spaced to each registrar's published limits, and an order a registrar accepts but hasn't finished is followed to the end instead of being sent twice. NameSilo accounts use its free drop-catch API for .com and .net around the daily drop (switch it off per account). GoDaddy asks you to accept agreements before each registration: DropCatch reads them and **accepts them for you** by default, listing what it accepted in the result; untick *Accept GoDaddy's agreements automatically* on the account and it buys nothing there instead. **Test purchase** takes you through one cheap real order, step by step, because only that proves the account can buy; accounts that have bought a name are marked. **Your own proxy** (optional): if a registrar doesn't answer on your connection, or only accepts a fixed address, enter an HTTP or HTTPS proxy at the bottom of Registrar accounts and switch on *Use my proxy* in the accounts that need it. Registrar keys stay encrypted end to end, and a request never falls back to the normal connection by itself. Dynadot hangs up after every answer, so DropCatch keeps its next connection open ahead of time: a proxy then costs one trip per request instead of four. |
| **Portfolio** | Every name DropCatch registers is added by itself, with what it cost, its registrar and its expiry date (read from the registry every week, daily near the end). **Import from Atom** reads the portfolio CSV you download from Atom: status, registrar, dates, what you paid, renewals, list prices and sales. Add the names you already own, set asking prices, mark names sold or let go, and see your profit after renewals. You're reminded 30, 7 and 1 day before each name expires. **Sell names** fills in the bulk-upload template you download from Afternic, Sedo or another marketplace with your names and prices, and makes ready "for sale" web pages, with a price and a contact button, to put on any web host. **Suggested asking prices** come from NameBio's sales averages for the words in the name, with the figures shown. **Renew?** weighs another year's cost against the estimated chance of a sale: a guide, not a valuation. After 20 sales of your own, your prices correct the suggestions. *Price names* suggests a price for every name at once, and you change or untick each one before saving. *From an account* reads your names from 17 of the registrars (read only). A tick shows that a bought name was seen in your account. |
| **Selling** | Portfolio, pencil: send a name's visitors to its Afternic or Sedo page (Porkbun, Spaceship, GoDaddy, NameSilo, Namecheap, Name.com, Dynadot), or list it on Spaceship's or Dynadot's own marketplace. Each asks before it changes anything. A name without an offer for half a year gets a suggested lower price, never below your lowest. |
| **Profit report** | Bought, renewed, sold and the result by month and year, with CSV files. |
| **Offers** | Write down who asked about a name and what they offered. **Reply** gives you ready-made answers to change and send yourself, and you are reminded of offers that wait. Suggested prices never go below a real offer, and renewal advice counts the interest. Kept in your own database only. Each buyer moves through five steps (asked, talking, agreed, paid, handed over) with a log of what happened, and every reply comes with a suggested counter-offer. |
| **Calendar** | Renewals, drops, closeout prices and buyers to come back to. Save it as a file for Google Calendar, Outlook or Apple Calendar. |
| **Decisions** | Everything DropCatch chose, bought, skipped or missed by itself, with the reason. *Practice mode* is here too: it chooses and plans as usual but buys nothing, and later checks which names you would have had. |
| **Results** | Click why a name was lost to see what happened and what to do differently. Also who catches most names, and the request pace learned for each account (never past a published limit). How each registrar does: names tried and caught, answer time, and what goes wrong most often. Names you raced for and lost are looked up an hour later: who registered them, and how many seconds before or after your first request. Three weeks later DropCatch also looks up a sample of the names it listed and didn't buy, per score band, and tells you whether your auto-buy minimum is right. It also shows which account **Best for the name** picks for each extension, why each name got away (asked too late, refused, between two requests, someone faster), how close the expected drop times were (after each run it checks them against the registry and widens or narrows its windows to fit), and how far each registrar is from your PC and your server. **Would your minimum have worked?** shows what became of the names you didn't buy: who registered them, how soon after the drop, and whether they are for sale three weeks later. |
| **Best registrar by itself** | With two or more accounts, choose *Best for the name* as the registrar of a watch or window. DropCatch then uses the account with the best record for that extension: names caught, answer time and problems. Your own account order decides until another account has at least 10 names tried and a clearly better record. An account whose latest requests were all refused is passed over. |
| **Trademark check** | Optional, with a free EUIPO key. Before a name is bought by itself, DropCatch searches the **EU** trademark register: a made-up word that is someone's live trademark is left alone (you can still buy it by hand), ordinary words are only noted. If the register doesn't answer, the purchase goes ahead. The US register has no free search by word, so the score sheet links to it and to TMview. This is a screening aid, not legal advice. |
| **Backups** | Every day a compressed copy of the whole database, the newest 14 kept, and a second copy in a folder you choose, such as another disk or OneDrive. Restore any of them under Settings. |
| **Stays quick** | After a good backup, at a quiet time, DropCatch tidies its history once a day. Single request lines older than 90 days are packed together (you can still open and export them), and scores older than 30 days are forgotten for names that were only on a list. Everything about names you own, watch, starred, ordered, raced for or lost stays. |
| **My server** | Optional. Links the app on your PC to a DropCatch on [your own VPS](deploy/vps/README.md#run-it-from-your-pc): see what it does, hand names over to it, stop its buying, compare its distance to each registrar with your PC's. |
| **Spending limits** | On by default: at most **10 names and $200 a day, $1,000 a month** bought by the app itself (auto-register, windows, races); change them under Settings. Requests in flight hold their place, so a race can't slip past a limit. With more names in a race than places left, the places go to the names that drop at that moment. Your limit on the yearly renewal price is checked before drop windows and races for watched names too. A switch leaves names with a max price alone while their price is unknown. Pressing *Register* yourself is not limited. Open backorders take a place too, at the price you set (an auction can end higher). **Stop all buying** (in the account menu and on Portfolio) stops everything at once, by hand too. Dry runs and registrars' test systems don't count. |
| **The right time** | DropCatch compares this PC's clock with internet time servers every half hour and corrects its own timing, so windows and races start when they should. A clock that is more than 2 seconds off is mentioned on Today. |
| **Updates** | On Windows, new versions install from inside the app: see [Updating](#updating). |
| **Settings** | Registrant contact, SMTP (any server, or Gmail with an app password), **Telegram alerts** (your own bot from @BotFather; the app finds your chat ID for you; optional **Register**, **Skip** and **Stop all buying** buttons under the alerts, for your own private chat only, where buying takes a second press that shows the price), which events alert you, marketplace keys, and the auto-armed window defaults. |

Also: a summary every Monday, quiet hours for minor alerts, an admin login (created on first run), 75 themes (the Original look, light or dark in six colour sets, and 74 others under the button at the top right; only the one you use is loaded), and a UTC clock on every screen. **Ctrl+K** finds any name, page or setting, **/** filters the list you're on, and ticking names (Shift-click for a range) brings up everything you can do with them. Click a column heading to sort.

**Copying and pasting names.** Double-click any domain name to copy it. Every box that takes a list accepts messy text: tables, e-mails, web pages, links, emoji and prices are skipped, only the domain names are used, and the names found are shown before you start. A subdomain counts as its main name, and a dash at the start of a pasted line is read as a bullet.

### Supported registrars

| Registrar | API |
|---|---|
| Dynadot | REST · api3.json |
| Spaceship | REST · v1 |
| GoDaddy | REST · v3 with a personal access token (v1 with an API key still works) |
| Namecheap | XML API |
| NameSilo | REST |
| Name.com | REST · v4 |
| Enom | XML · interface.asp |
| Gandi | REST · v5 |
| OpenProvider | REST · v1beta |
| GNAME | REST · MD5-signed |
| ConnectReseller | REST · ESHOP |
| Joker.com | DMAPI (session) |
| Real Time Registrar, or any EPP server you have access to | EPP over TLS, port 700 |
| Alibaba Cloud | RPC (signed) |
| Amazon Route 53 | JSON 1.1 · SigV4 |
| Porkbun | REST · v3 |
| NameBright | REST · OAuth |
| Cloudflare | REST · v4 |
| OpenSRS | XML (signed) |
| CentralNic Reseller (RRPproxy) | HTTPS |
| Realtime Register | REST · v2 |
| INWX | JSON-RPC · DomRobot |
| Netim | REST · 1.0 |
| Vercel | REST · v1 |
| Internet.bs | REST · JSON (coupons) |
| Above.com | REST · one request in flight at a time |
| Dry run | Simulator: try everything without spending money |

Notes on some of them:

- **Above.com** has no availability check in its API, so *Test* only confirms your key and reads prices; races simply try to register. Its API allows one request at a time per key, and DropCatch holds to that.
- **ConnectReseller** needs your server's IP whitelisted in their panel, your customer ID, and two nameservers.
- **GNAME** needs an APP ID, APP key and a registrant template ID. The API address comes from the open-source *lego* client, because GNAME's own docs don't state it.

- **NameBright**, **OpenSRS**, **Internet.bs** and **Netim** only answer after you allow this computer's IP, or the API itself, in your account there.
- **Cloudflare**, **OpenSRS**, **INWX**, **Netim**, **Vercel** and **Internet.bs** are asked whether a name is free before each order, so an attempt takes two requests. Premium names are never bought there.
- **Hostinger** is left out on purpose: it takes the payment first and registers afterwards, so a race could pay for names it doesn't get.

**Not included:** Namecheap Market as a price source. It has no public API, and scraping it is not supported. New adapters are one small file each in `dropcatch/registrars/`.

> **Testing status.** Every adapter is tested against simulated API answers
> (`tests/test_registrars.py`), but none has been run against a live account yet.
> Before a real drop, add the account and press **Test**, then try a cheap
> registration (or a sandbox/OTE mode where the registrar has one: Namecheap,
> GoDaddy, Name.com, Gandi, Enom, Joker). The Sedo and GoDaddy Auctions price
> sources are in the same position: use **Check now** first.

## Download for Windows

Get the latest from the [Releases page](https://github.com/mahfuz1997/DropCatch-Software/releases/latest):

| File | For |
|---|---|
| `DropCatch-<version>-setup.exe` | Installing. Adds a Start menu entry, an optional desktop shortcut, an optional *start when I sign in* (so scheduled windows keep running; also switchable from the tray), and an uninstaller. No admin rights needed. Data: `%APPDATA%\DropCatch`. |
| `DropCatch-<version>-windows-portable.zip` | No install. Unzip anywhere (a USB stick is fine) and run `DropCatch.exe`. Data stays in the `data` folder beside it. |

Double-click **DropCatch**: it opens in its own window, with its own taskbar icon. Closing the window keeps DropCatch running in the system tray, by the clock, because scheduled windows, auto-register and price alerts only run while it's running. Click the tray icon to bring the window back; right-click it to turn **Start when I sign in** on or off, open the data folder, or **Quit**. The window is drawn by Microsoft Edge WebView2, which comes with Windows 10 and 11; on a PC without it, DropCatch tells you and opens in the web browser instead. The program isn't code-signed, so Windows SmartScreen may warn the first time: choose **More info → Run anyway**.

### Updating

From version 0.9.0 the app updates itself. It looks for a new release on GitHub every few hours; when there is one, an **Update** button appears at the top. Read what's new, press **Install and restart**, and DropCatch downloads it, checks it against the SHA-256 that GitHub lists, backs up your database, closes for a few seconds and opens again in the new version. If the new version doesn't start, the old one is put back. It never starts while a race or window is running or about to. Under **Settings → Updates** you can let it install updates by itself when nothing is about to drop. Accounts, settings, history and a `sales` folder are kept. Copies run from Python or on a VPS are told about new versions and updated the way they were installed.

For the command line, use `dropcatch-cli.exe` from the same folder (same data), e.g. `dropcatch-cli reset-admin --username admin`.

New releases are built by GitHub Actions (`.github/workflows/release.yml`) whenever a release is published. To build by hand on Windows: `pip install .[desktop] pyinstaller==6.22.3`, `python packaging/windows/build.py`, then compile `packaging/windows/DropCatch.iss` with Inno Setup 6.

## Install from source (Windows, Mac, Linux)

Needs Python 3.11+.

```bash
pip install -e .
dropcatch serve                 # http://127.0.0.1:3000
```

Open the console in your browser, create the admin login, then:

1. **Registrar accounts**: add your API keys, then press **Go-live check** on each.
2. **Settings**: add your registrant contact and SMTP details, and send a test email. For alerts on your phone, add a Telegram bot token, press **Find my chat ID**, and send a test message.
3. Queue your first drop: race a list, schedule a window, or watch the registry.

On a VPS, keep it running with systemd or `tmux`. The console listens on
localhost by default. To reach it remotely, use an SSH tunnel
(`ssh -L 3000:localhost:3000 your-vps`) or put HTTPS in front of it. Don't
expose plain HTTP.

Forgot the password? Run `dropcatch reset-admin` on the server.

### Command line

```bash
dropcatch check example.com                         # stage, drop estimate, confidence
dropcatch watch -f pending-delete.txt --registrar dynadot --every 15
dropcatch watch coolname.com --mode notify          # email only, don't buy
dropcatch list                                      # watched names + upcoming windows
dropcatch race a.com b.com -r dynadot -r spaceship --interval 300 --seconds 120
dropcatch account set dynadot api_key=XXXX          # set up accounts without the browser
dropcatch account list
dropcatch score -f drops.zip --min 60 --top 200 > shortlist.csv   # best names from a drop list
dropcatch daily --min 75 --top 100 > today.csv                     # today's GoDaddy expired auctions, best first
dropcatch score --explain carinsurance.com          # every parameter that counted
dropcatch score --sales keyword-stats.csv --sales tld-stats.csv   # load sales statistics once
dropcatch watch -f shortlist.csv --registrar dynadot --min-score 95
```

## How drops work

| Stage | Typical length (.com/.net) | Owner can still save it? |
|---|---|---|
| Active | until expiry | yes |
| Grace | 0–45 days | yes, renew |
| Redemption | 30 days | yes, restore for a fee |
| **Pending delete** | **5 days** | **no: the drop date is fixed** |
| Dropped | in the registry's daily delete batch (~12:00 UTC for Verisign .com/.net) | first to register wins |

The checker's confidence label follows from that: **HIGH** once pending delete
has started, **MEDIUM** in redemption, **LOW** in grace, **PROJECTED** before
expiry. Per-TLD timings are in `dropcatch/lifecycle.py`.

## Good to know

- On Windows, registrar keys and other secrets are encrypted with Windows' own protection, tied to your Windows account. After restoring a backup on another PC, enter them again. Backups made before version 0.14 still hold them unencrypted.
- **Rate limits.** Each registrar's published limit is shown on its tab. Going over it just gets you `rate limited` answers, or a blocked key. A VPS near the registrar's API can sustain a shorter interval than a home connection.
- **Double catches.** If several registrars are racing, requests already in flight can each succeed. You could pay twice for the same domain.
- **Hand registration.** A name on the *Free to register now* list really is unregistered when it's checked, but anyone can take it at any moment. Press *Recheck* if the list is a few hours old.
- **No guarantees.** For contested names, the big backorder services (DropCatch.com, SnapNames, NameJet) usually win, because they have hundreds of registrar connections. This tool works best on names nobody else is chasing. For a name that matters, place a backorder with one of those services as well: the **Backorders** screen helps with that.
- **Your data.** Everything lives in `dropcatch.db` next to where you run it, including your API keys, so the file is created readable by your user only. A daily backup is made beside it; choose a second folder on another disk under Settings. Backups hold your keys too, so keep them private. The folder `lists` beside it holds the lists downloaded today, so that every tab can use one download; it clears itself after two days and you can delete it at any time.

## Development

```bash
pip install -e ".[dev]"
pytest -q
```

The built console is committed, so Node is only needed to change it:

```bash
cd frontend && npm ci && npm run dev   # live reload, talks to a DropCatch running on port 3000
npm run build                          # writes dropcatch/web/static; commit the result
```

A new page, sheet or button needs nothing for Original and the 74 themes as long as it takes its colours from `frontend/src/index.css`. A
check opens the whole app in every theme and window size, presses every button, and says what is cut off, overlaps or can't be
read. GitHub runs it on every push. Here it runs with made-up names (`tools/looks/demo.py`), and only for what you changed:

```bash
cd frontend && npx playwright install --only-shell chromium   # once
npm run looks -- --page /sales         # one page and all it opens, in every theme; without --page: everything
```

```
dropcatch/
  registrars/     one adapter per registrar (base.py defines the interface)
  engine.py       registrar pool + the racer
  lanes.py        one queue per registrar account, shared by everything that registers
  jobs.py         manual races, scheduled windows, auto-register watcher
  prices.py       price sources and alerts
  lifecycle.py    stage classification, drop estimate, confidence, timeline
  rdap.py whois.py  registry lookups
  known.py        where each name stands, the same on every list
  notify.py       alerts: SMTP email and Telegram
  clock.py        internet time, and the correction every timer uses
  books.py        names, costs and prices from Atom's portfolio file
  whole.py        every name of a daily list, for the tiles and filters
  follow.py       follows the day's .com/.net deletions while they run
  money.py        spending limits, purchases, portfolio and renewal reminders
  droptimes.py    when each name should drop, learned from every day's run
  learning.py     daily learning: follows names and corrects the scoring weights
  advice.py       suggested asking prices, renew or let go (the price model is scoring/price.py)
  telegram_bot.py  the buttons under Telegram alerts
  results.py      registrar report, lost names, later look-ups
  plan.py         the day plan and its morning message
  offers.py       who asked about your names, reply drafts and reminders
  precheck.py     the check before the drop
  pace.py         the request pace learned for each account
  calm.py         frees memory at quiet moments only, never in a race, and lets list runs wait for one
  tidy.py         packs old request lines and forgets old list scores, at quiet moments
  aside.py        lets background reading pause while a page is being answered
  shelf.py        each list is downloaded once and shared by every tab
  catchers.py     who catches the day's names
  salesreport.py  the sales you add and the ones it reads, checked against the estimates
  namehot.py      reads the new sales on NameHot.com's public pages once a day
  shortlist.py    starred names, and what they have in common
  blocklist.py pastuse.py comps.py  phishing list, Wayback Machine, closest sales
  report.py weekly.py               profit report, Monday summary
  speed.py        network distance to each registrar
  updates.py      in-app updates (download, helper, swap, roll back)
  scoring/        offline domain scoring: factors.py, investor.py, industry.py and fit/ (the 666 parameters), engine.py, text.py (word
                  splitting, pronounceability), lexicon.py (word lists), service.py (app glue), data/
  auth.py db.py   admin login, SQLite storage
  web/            FastAPI app; static/ holds the built console
  cli.py
frontend/         the console's source (React, TypeScript, Tailwind)
tools/            what writes the themes and the scoring docs; looks/ checks every page in every theme
```

## License

MIT. The bundled word-frequency data (`dropcatch/scoring/data/words_*.tsv`) comes from wordfreq and is
CC BY-SA 4.0; the phrase counts come from wordsegment (Apache 2.0); the city data comes from GeoNames and is
CC BY 4.0. The console bundles open-source libraries and the Geist fonts; their licences are in `dropcatch/web/static/assets/licenses.md`. The themes' fonts and their licences are in `dropcatch/web/static/themes` (see `FONT-LICENSES.txt`); the themes are written by `tools/gen_themes.py`. No sales data is bundled. See `dropcatch/scoring/data/NOTICE.md`.
