"""Hand-curated word lists and extension facts used by the scoring factors.

Everything here is a judgement call drawn from the research in docs/domain-scoring.md.
Edit freely: the lists are plain Python sets/dicts.
"""
from __future__ import annotations

# --------------------------------------------------------------------------- extensions
# tier points (0-20), typical yearly renewal in USD (approximate; check your registrar),
# aftermarket liquidity (0-3), and whether registration is restricted (residency/presence).
TLDS: dict[str, dict] = {
    "com": {"pts": 20, "renew": 11, "liquidity": 3, "restricted": False},
    "ai": {"pts": 13, "renew": 80, "liquidity": 3, "restricted": False},
    "io": {"pts": 11, "renew": 50, "liquidity": 2, "restricted": False},
    "net": {"pts": 10, "renew": 14, "liquidity": 2, "restricted": False},
    "org": {"pts": 10, "renew": 12, "liquidity": 2, "restricted": False},
    "co": {"pts": 9, "renew": 30, "liquidity": 2, "restricted": False},
    "app": {"pts": 7, "renew": 16, "liquidity": 1, "restricted": False},
    "xyz": {"pts": 5, "renew": 14, "liquidity": 1, "restricted": False},
    "dev": {"pts": 6, "renew": 16, "liquidity": 1, "restricted": False},
    "me": {"pts": 6, "renew": 20, "liquidity": 1, "restricted": False},
    "gg": {"pts": 6, "renew": 70, "liquidity": 1, "restricted": False},
    "us": {"pts": 5, "renew": 10, "liquidity": 1, "restricted": True},
    "ca": {"pts": 6, "renew": 15, "liquidity": 1, "restricted": True},
    "de": {"pts": 6, "renew": 9, "liquidity": 1, "restricted": True},
    "uk": {"pts": 6, "renew": 9, "liquidity": 1, "restricted": False},
    "co.uk": {"pts": 6, "renew": 9, "liquidity": 1, "restricted": False},
    "eu": {"pts": 5, "renew": 10, "liquidity": 1, "restricted": True},
    "info": {"pts": 3, "renew": 22, "liquidity": 0, "restricted": False},
    "biz": {"pts": 2, "renew": 20, "liquidity": 0, "restricted": False},
    "tv": {"pts": 5, "renew": 35, "liquidity": 1, "restricted": False},
    "cc": {"pts": 4, "renew": 12, "liquidity": 1, "restricted": False},
    "in": {"pts": 4, "renew": 10, "liquidity": 1, "restricted": False},
    "online": {"pts": 2, "renew": 35, "liquidity": 0, "restricted": False},
    "store": {"pts": 2, "renew": 55, "liquidity": 0, "restricted": False},
    "shop": {"pts": 3, "renew": 35, "liquidity": 0, "restricted": False},
    "site": {"pts": 1, "renew": 30, "liquidity": 0, "restricted": False},
    "club": {"pts": 2, "renew": 18, "liquidity": 0, "restricted": False},
}
OTHER_TLD = {"pts": 3, "renew": 25, "liquidity": 0, "restricted": False}
CCTLD_HINT = 2  # two-letter TLDs not listed above
CHECK_TLDS = ["com", "net", "org", "io", "ai", "co", "info", "biz", "us", "app"]  # "taken elsewhere" lookup

# --------------------------------------------------------------------------- industries
# Commercial keywords grouped by industry. Higher tiers: categories with consistently
# high advertising value and strong end-user demand.
INDUSTRIES: dict[str, tuple[int, set[str]]] = {
    "finance": (3, {"loan", "loans", "mortgage", "credit", "bank", "banking", "finance", "invest", "investing",
                    "wealth", "capital", "fund", "funds", "trading", "trade", "stock", "stocks", "money", "pay",
                    "payment", "payments", "cash", "lend", "lending", "debt", "tax", "taxes", "accounting",
                    "card", "cards", "wallet", "fintech", "equity", "asset", "assets", "budget", "retire",
                    "retirement", "pension", "forex", "broker", "savings", "income", "profit", "rich"}),
    "insurance": (3, {"insurance", "insure", "insurer", "coverage", "policy", "claims", "claim", "annuity",
                      "underwriting", "quote", "quotes"}),
    "legal": (3, {"law", "lawyer", "lawyers", "attorney", "attorneys", "legal", "injury", "accident",
                  "divorce", "court", "justice", "patent", "trademark", "lawsuit", "settlement", "bail",
                  "immigration", "visa", "visas"}),
    "health": (3, {"health", "medical", "clinic", "doctor", "doctors", "dental", "dentist", "care", "rehab",
                   "therapy", "pharmacy", "medicine", "cancer", "surgery", "surgeon", "hospital", "nurse",
                   "nursing", "diet", "fitness", "wellness", "vitamin", "vitamins", "skin", "hair", "vision",
                   "hearing", "mental", "sleep", "telehealth", "biotech", "bio", "gene", "genetics", "pet",
                   "vet", "senior", "seniors", "baby", "mom"}),
    "realestate": (3, {"realty", "estate", "homes", "home", "house", "houses", "property", "properties",
                       "rent", "rental", "rentals", "lease", "condo", "condos", "apartment", "apartments",
                       "land", "realtor", "mortgage", "housing", "villa", "villas", "loft", "storage"}),
    "ai_tech": (3, {"ai", "agent", "agents", "robot", "robots", "robotics", "data", "cloud", "cyber",
                    "security", "secure", "software", "code", "coding", "dev", "api", "app", "apps", "tech",
                    "chip", "chips", "quantum", "compute", "computing", "neural", "model", "models", "bot",
                    "bots", "automation", "automate", "vision", "voice", "chat", "gpt", "llm", "ml", "saas",
                    "digital", "smart", "labs", "lab", "network", "server", "host", "hosting", "web", "site",
                    "domain", "domains", "analytics", "insight", "insights", "search", "cam", "drone", "drones"}),
    "crypto": (2, {"crypto", "bitcoin", "btc", "eth", "ethereum", "token", "tokens", "coin", "coins", "chain",
                   "blockchain", "defi", "mint", "ledger", "stake", "staking", "swap", "exchange", "dao"}),
    "energy": (2, {"solar", "energy", "power", "battery", "batteries", "ev", "charge", "charging", "electric",
                   "wind", "oil", "gas", "fuel", "hydrogen", "nuclear", "green", "carbon", "climate"}),
    "auto": (2, {"car", "cars", "auto", "autos", "motor", "motors", "truck", "trucks", "tire", "tires",
                 "parts", "drive", "driver", "drivers", "ride", "rides", "fleet", "garage", "vehicle",
                 "vehicles", "bike", "bikes", "moto"}),
    "travel": (2, {"travel", "trip", "trips", "tour", "tours", "hotel", "hotels", "flight", "flights",
                   "cruise", "cruises", "vacation", "vacations", "resort", "resorts", "booking", "book",
                   "beach", "island", "airport", "air", "fly", "rental", "rentals", "camp", "camping"}),
    "education": (2, {"school", "schools", "college", "university", "academy", "learn", "learning", "course",
                      "courses", "tutor", "tutoring", "study", "class", "classes", "teach", "training",
                      "degree", "exam", "kids", "edu"}),
    "jobs": (2, {"jobs", "job", "career", "careers", "hire", "hiring", "recruit", "recruiting", "talent",
                 "staff", "staffing", "work", "workers", "resume", "remote", "freelance", "gig"}),
    "home_services": (2, {"roofing", "roof", "plumbing", "plumber", "hvac", "heating", "cooling", "cleaning",
                          "cleaners", "pest", "movers", "moving", "repair", "repairs", "remodeling", "remodel",
                          "landscaping", "lawn", "pool", "pools", "painting", "painter", "electrician",
                          "locksmith", "flooring", "kitchen", "bath", "windows", "doors", "solar", "garage",
                          "handyman", "construction", "builder", "builders", "contractor", "contractors"}),
    "commerce": (2, {"shop", "store", "buy", "sell", "sale", "sales", "market", "deal", "deals", "price",
                     "prices", "shopping", "outlet", "supply", "supplies", "wholesale", "retail", "brand",
                     "brands", "gift", "gifts", "order", "delivery", "ship", "shipping", "cart"}),
    "food": (1, {"food", "foods", "pizza", "coffee", "tea", "wine", "beer", "bar", "grill", "kitchen", "chef",
                 "recipe", "recipes", "burger", "sushi", "bakery", "cafe", "meal", "meals", "organic",
                 "vegan", "snack", "snacks", "drink", "drinks", "juice", "taco", "tacos"}),
    "fashion_beauty": (1, {"fashion", "style", "wear", "shoes", "shoe", "dress", "dresses", "jewelry", "watch",
                           "watches", "beauty", "makeup", "cosmetics", "spa", "salon", "nails", "lash",
                           "perfume", "bags", "luxury", "boutique"}),
    "media": (1, {"news", "media", "tv", "radio", "music", "film", "films", "movie", "movies", "video",
                  "videos", "photo", "photos", "studio", "studios", "games", "game", "gaming", "play",
                  "sports", "sport", "bet", "fan", "fans", "stream", "podcast", "events", "tickets"}),
    "business": (1, {"consulting", "agency", "marketing", "ads", "advertising", "brand", "design", "group",
                     "partners", "ventures", "solutions", "services", "global", "capital", "systems",
                     "logistics", "supply", "office", "print", "printing", "events"}),
}

# Service words that pair well with a city (geo + service).
GEO_SERVICES = INDUSTRIES["home_services"][1] | INDUSTRIES["legal"][1] | {
    "dentist", "dental", "realty", "homes", "movers", "storage", "towing", "limo", "taxi", "cab", "tours",
    "hotels", "restaurants", "pizza", "florist", "flowers", "insurance", "doctor", "clinic", "rehab",
    "wedding", "weddings", "events", "jobs", "rentals", "apartments", "condos", "cars", "auto", "news",
    "weather", "realestate", "homesforsale", "carpet", "spa", "salon", "gym", "yoga", "vet", "pets"}

TRENDING = {"ai", "agent", "agents", "agentic", "robot", "robotics", "humanoid", "quantum", "solar", "ev",
            "battery", "drone", "drones", "space", "orbit", "satellite", "longevity", "biotech", "gene",
            "neuro", "brain", "cyber", "climate", "carbon", "hydrogen", "nuclear", "chip", "chips", "gpu",
            "compute", "llm", "gpt", "vision", "voice", "copilot", "autonomous", "smart", "health", "pet"}

FADING = {"nft", "nfts", "metaverse", "covid", "corona", "coronavirus", "pandemic", "web3", "dotcom",
          "myspace", "blackberry", "dvd", "mp3", "ipod", "fax", "pager", "vr", "hoverboard", "fidget", "y2k",
          "clubhouse", "vine"}

# --------------------------------------------------------------------------- risk
# Distinctive brands: a domain containing one (or a near-miss spelling) invites a UDRP.
# Brands that are also ordinary words (apple, amazon, shell, target, zoom, visa...) are left out.
# Brands of 4 letters or fewer only count as a whole word, so "nba" doesn't flag "unbalanced".
BRANDS = {
    "google", "gmail", "youtube", "facebook", "instagram", "whatsapp", "tiktok", "twitter", "snapchat",
    "linkedin", "pinterest", "reddit", "netflix", "spotify", "paypal", "ebay", "microsoft", 
    "xbox", "playstation", "nintendo", "iphone", "ipad", "macbook", "airpods", "samsung", "huawei", "xiaomi",
    "nike", "adidas", "reebok", "gucci", "prada", "chanel", "louisvuitton", "rolex", "versace", 
    "cocacola", "pepsi", "mcdonalds", "starbucks", "burgerking", "kfc", "dominos", "walmart", "costco",
    "ikea", "toyota", "honda", "nissan", "hyundai", "volkswagen", "bmw", "mercedes", "porsche", "ferrari",
    "lamborghini", "tesla", "chevrolet", "chevy", "cadillac", "harleydavidson", "boeing", "airbus", "intel",
    "nvidia", "qualcomm", "salesforce", "adobe", "photoshop", "dropbox", 
    "lyft", "airbnb", "expedia", "tripadvisor", "mastercard", "amex", "americanexpress",
    "wellsfargo", "citibank", "hsbc", "barclays", "goldmansachs", "jpmorgan", "fedex", "dhl",
    "disney", "pixar", "hbo", "hulu", "espn", "cnn", "bbc", "nasdaq", "coinbase",
    "binance", "openai", "chatgpt", "anthropic", "midjourney", "nfl", "nba",
    "fifa", "lego", "barbie", "pokemon", "minecraft", "fortnite", "roblox", "verizon", "tmobile",
    "xfinity", "sony", "panasonic", "lenovo", "dell", "hewlettpackard", "nikon",
    "gopro", "fitbit", "garmin", "bose", "skype", "yahoo", "bing", "wikipedia", "craigslist",
    "etsy", "shopify", "wordpress", "godaddy", "namecheap", "aliexpress", "alibaba", "temu", "shein",
    "zara", "uniqlo", "sephora", "loreal", "maybelline", "colgate", "gillette", "pampers", "viagra",
    "cialis", "zillow", "ozempic", "wegovy", "pfizer", "moderna", "redbull", "heineken", "budweiser", "marlboro",
}

# Famous brands that are also ordinary words: fine as the word ("apple pie"), risky next to the
# brand's own trade ("amazonshop", "appleiphone"). Scored as a smaller, non-fatal risk.
BRAND_WORDS = {"amazon", "apple", "shell", "target", "zoom", "visa", "chase", "oracle", "uber", "slack",
               "canon", "subway", "jaguar", "puma", "corona", "dove", "gap", "kindle", "alexa",
               "android", "windows", "office", "outlook", "excel", "prime", "fanta", "sprite", "orbit",
               "mars", "tide", "ford", "lincoln", "delta", "united", "sprint", "virgin", "monster", "safari"}
# Well-known acronyms that make three/four-letter names easy to sell to end users.
ACRONYMS = {"ceo", "seo", "crm", "erp", "api", "vpn", "ssl", "cpa", "cfo", "cto", "hr", "pr", "ai", "vr",
            "ar", "ev", "usa", "nyc", "atm", "faq", "diy", "bbq", "gps", "rv", "suv", "llc", "mba", "phd",
            "ipo", "nft", "dna", "rx", "md", "dds", "cbd", "hvac", "saas", "b2b", "b2c", "roi", "kpi",
            "pdf", "app", "abc", "xyz", "tv", "dj", "pc", "iot", "ml", "llm", "gpu", "cpu", "ssd", "usb"}
CCTLD_COUNTRY = {"us": "US", "uk": "GB", "co.uk": "GB", "ca": "CA", "de": "DE", "in": "IN", "au": "AU",
                 "com.au": "AU", "fr": "FR", "es": "ES", "it": "IT", "nl": "NL", "mx": "MX", "br": "BR",
                 "com.br": "BR", "jp": "JP", "cn": "CN", "nz": "NZ", "co.nz": "NZ", "za": "ZA", "co.za": "ZA"}

NEGATIVE = {"death", "dead", "die", "dying", "kill", "killer", "murder", "hate", "scam", "scams", "fraud",
            "fake", "ugly", "stupid", "dumb", "loser", "fail", "failure", "sick", "disease", "virus",
            "toxic", "poison", "crash", "broke", "bankrupt", "cheat", "cheater", "liar", "lie", "evil",
            "terror", "terrorist", "bomb", "war", "weapon", "gun", "guns", "racist", "nazi", "suicide",
            "abuse", "porno", "slave", "junk", "trash", "garbage", "worst", "boring", "sad", "pain", "rip"}

ADULT = {"sex", "porn", "porno", "xxx", "nude", "nudes", "naked", "milf", "escort", "escorts", "fetish",
         "erotic", "cam", "cams", "hentai", "boobs", "dick", "pussy", "fuck", "shit", "bitch", "cock"}

REGULATED = {"casino", "casinos", "poker", "bet", "bets", "betting", "slots", "gamble", "gambling", "lottery",
             "cbd", "cannabis", "weed", "marijuana", "vape", "vapes", "kratom", "pills", "rx", "steroids",
             "pharmacy", "viagra", "cialis", "tobacco", "cigar", "cigars", "firearms", "ammo"}

# --------------------------------------------------------------------------- shape
PREFIXES_GOOD = {"get", "try", "go", "my", "the", "hey", "join", "use", "hello", "meet"}
PREFIXES_WEAK = {"i", "e", "best", "top", "cheap", "free", "buy", "your", "our", "all", "pro", "super",
                 "mega", "ultra", "the1", "new", "real", "true"}
SUFFIXES_GOOD = {"hq", "app", "labs", "hub", "ai", "io", "ly", "ify", "co", "now", "pro", "go", "base",
                 "stack", "works", "kit", "flow", "verse", "x", "ify"}
SUFFIXES_WEAK = {"online", "web", "site", "net", "inc", "llc", "ltd", "corp", "biz", "info", "4u", "4you",
                 "usa", "123", "247", "world", "zone", "central", "depot", "guru", "king", "city"}
FILLER = {"online", "web", "website", "site", "internet", "www", "http", "dotcom", "com", "net", "org"}
TIME_BOUND = {str(y) for y in range(1990, 2041)}
SLANG_SPELLINGS = {"kwik", "xpress", "lite", "nite", "thru", "kool", "kandy", "boyz", "girlz", "gurl",
                   "luv", "fone", "foto", "kidz", "toyz", "cheez", "tek", "teck", "skool", "brite",
                   "rite", "wurld", "kuts", "trax", "4ever", "2day", "2nite", "4u", "u", "ur", "r"}
# letter-for-word and digit-for-word swaps that fail the "radio test"
SOUNDALIKE_DIGITS = {"2": "to/two", "4": "for/four", "8": "ate/eight", "1": "one/won"}

# Letters for short (LL/LLL/LLLL) names.
WESTERN_PREMIUM = set("abcdefghilmnoprst")
WEAK_LETTERS = set("jkqvwxyz")
CHINESE_PREMIUM = set("bcdfghjklmnpqrstwxyz")  # no vowels, no v ("chips")
VOWELS = set("aeiou")

PARKING_NS = ("sedoparking.com", "bodis.com", "parkingcrew.net", "above.com", "dan.com", "afternic.com",
              "undeveloped.com", "parklogic.com", "voodoo.com", "smartname.com", "domainparking", "parked",
              "uniregistrymarket", "namebrightdns.com", "dsredirection.com", "efty.com", "atom.com")
# Registrars that usually auction their expired names before they would reach pending delete.
AUCTIONING_REGISTRARS = ("godaddy",)
