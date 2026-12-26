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
    "ai": {"pts": 15, "renew": 80, "liquidity": 3, "restricted": False},
    "io": {"pts": 10, "renew": 50, "liquidity": 2, "restricted": False},
    "org": {"pts": 11, "renew": 12, "liquidity": 2, "restricted": False},
    "net": {"pts": 10, "renew": 14, "liquidity": 2, "restricted": False},
    "top": {"pts": 3, "renew": 8, "liquidity": 1, "restricted": False},
    "vip": {"pts": 3, "renew": 15, "liquidity": 1, "restricted": False},
    "es": {"pts": 5, "renew": 10, "liquidity": 1, "restricted": False},
    "fr": {"pts": 5, "renew": 10, "liquidity": 1, "restricted": True},
    "nl": {"pts": 5, "renew": 9, "liquidity": 1, "restricted": False},
    "it": {"pts": 5, "renew": 10, "liquidity": 1, "restricted": True},
    "ch": {"pts": 5, "renew": 12, "liquidity": 1, "restricted": False},
    "tech": {"pts": 3, "renew": 50, "liquidity": 0, "restricted": False},
    "co": {"pts": 9, "renew": 30, "liquidity": 2, "restricted": False},
    "app": {"pts": 6, "renew": 16, "liquidity": 1, "restricted": False},
    "xyz": {"pts": 5, "renew": 14, "liquidity": 1, "restricted": False},
    "dev": {"pts": 6, "renew": 16, "liquidity": 1, "restricted": False},
    "me": {"pts": 6, "renew": 20, "liquidity": 1, "restricted": False},
    "gg": {"pts": 6, "renew": 70, "liquidity": 1, "restricted": False},
    "us": {"pts": 5, "renew": 10, "liquidity": 1, "restricted": True},
    "ca": {"pts": 6, "renew": 15, "liquidity": 1, "restricted": True},
    "de": {"pts": 7, "renew": 9, "liquidity": 2, "restricted": True},
    "uk": {"pts": 6, "renew": 9, "liquidity": 1, "restricted": False},
    "co.uk": {"pts": 6, "renew": 9, "liquidity": 1, "restricted": False},
    "eu": {"pts": 5, "renew": 10, "liquidity": 1, "restricted": True},
    "info": {"pts": 3, "renew": 22, "liquidity": 1, "restricted": False},
    "biz": {"pts": 2, "renew": 20, "liquidity": 0, "restricted": False},
    "tv": {"pts": 5, "renew": 35, "liquidity": 1, "restricted": False},
    "cc": {"pts": 5, "renew": 12, "liquidity": 1, "restricted": False},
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
GAMBLING_WORDS = {"casino", "casinos", "poker", "bet", "bets", "betting", "slots", "slot", "gamble", "gambling",
            "lottery", "lotto", "bingo", "jackpot", "sportsbook", "odds", "roulette", "blackjack", "baccarat"}

INDUSTRIES: dict[str, tuple[int, set[str]]] = {
    "finance": (3, {"loan", "loans", "mortgage", "credit", "bank", "banking", "finance", "invest", "investing",
                    "wealth", "capital", "fund", "funds", "trading", "trade", "stock", "stocks", "money", "pay",
                    "payment", "payments", "cash", "lend", "lending", "debt", "tax", "taxes", "accounting",
                    "card", "cards", "wallet", "fintech", "equity", "asset", "assets", "budget", "retire",
                    "retirement", "pension", "forex", "broker", "savings", "income", "profit", "rich",
                    "payroll", "bookkeeping", "bookkeeper", "invoice", "invoices", "invoicing", "billing", "lender",
                    "lenders", "debit", "leasing", "refinance", "escrow", "investor", "investors", "brokers", "venture",
                    "audit", "audits", "auditing", "auditor", "accountant", "accountants", "cpa", "mortgages", "factoring",
                    "treasury", "portfolio", "dividend"}),
    "insurance": (3, {"insurance", "insure", "insurer", "coverage", "policy", "claims", "claim", "annuity",
                      "underwriting", "quote", "quotes",
                      "insured", "liability", "medicare", "medicaid", "warranty", "warranties"}),
    "legal": (3, {"law", "lawyer", "lawyers", "attorney", "attorneys", "legal", "injury", "accident",
                  "divorce", "court", "justice", "patent", "trademark", "lawsuit", "settlement", "bail",
                  "immigration", "visa", "visas",
                  "compliance", "regulatory", "hipaa", "gdpr", "bankruptcy", "probate", "notary", "mediation", "mediator",
                  "arbitration", "paralegal", "litigation", "counsel", "custody", "dui", "malpractice", "trademarks",
                  "patents"}),
    "health": (3, {"health", "medical", "clinic", "doctor", "doctors", "dental", "dentist", "care", "rehab",
                   "therapy", "pharmacy", "medicine", "cancer", "surgery", "surgeon", "hospital", "nurse",
                   "nursing", "diet", "fitness", "wellness", "vitamin", "vitamins", "skin", "hair", "vision",
                   "hearing", "mental", "sleep", "telehealth", "biotech", "bio", "gene", "genetics", "pet",
                   "vet", "senior", "seniors", "baby", "mom",
                   "radiology", "imaging", "xray", "mri", "ultrasound", "biopsy", "pathology", "diagnostics", "diagnostic",
                   "screening", "vaccine", "vaccines", "clinical", "telemedicine", "hospice", "caregiver", "caregivers",
                   "therapist", "therapists", "counseling", "counselor", "psychology", "psychiatry", "psychiatrist", "autism",
                   "adhd", "dementia", "cardiology", "dermatology", "oncology", "orthopedic", "orthodontics", "orthodontist",
                   "podiatry", "urology", "fertility", "surrogacy", "midwife", "doula", "chiropractic", "chiropractor",
                   "acupuncture", "nutritionist", "homecare", "implants", "denture", "dentures", "optometry", "audiology",
                   "patient", "patients", "pharma", "detox", "recovery", "addiction", "sober", "botox", "medspa", "dna",
                   "testing"}),
    "realestate": (3, {"realty", "estate", "homes", "home", "house", "houses", "property", "properties",
                       "rent", "rental", "rentals", "lease", "condo", "condos", "apartment", "apartments",
                       "land", "realtor", "mortgage", "housing", "villa", "villas", "loft", "storage",
                       "tenant", "tenants", "landlord", "landlords", "townhomes", "townhouse", "duplex", "realtors",
                       "parking", "coworking", "offices"}),
    "ai_tech": (3, {"ai", "agent", "agents", "robot", "robots", "robotics", "data", "cloud", "cyber",
                    "security", "secure", "software", "code", "coding", "dev", "api", "app", "apps", "tech",
                    "chip", "chips", "quantum", "compute", "computing", "neural", "model", "models", "bot",
                    "bots", "automation", "automate", "vision", "voice", "chat", "gpt", "llm", "ml", "saas",
                    "digital", "smart", "labs", "lab", "network", "server", "host", "hosting", "web", "site",
                    "domain", "domains", "analytics", "insight", "insights", "search", "cam", "drone", "drones",
                    "cybersecurity", "antivirus", "backup", "backups", "database", "databases", "dashboard", "platform",
                    "devops", "helpdesk", "ticketing", "dataset", "datasets", "sensor", "sensors", "iot", "firmware",
                    "semiconductor", "semiconductors", "gpu", "gpus", "crm", "erp", "workflow", "workflows", "chatbot",
                    "chatbots", "telecom", "wireless", "broadband", "wifi"}),
    "crypto": (2, {"crypto", "bitcoin", "btc", "eth", "ethereum", "token", "tokens", "coin", "coins", "chain",
                   "blockchain", "defi", "mint", "ledger", "stake", "staking", "swap", "exchange", "dao",
                   "mining", "miner", "miners", "nft", "nfts"}),
    "energy": (2, {"solar", "energy", "power", "battery", "batteries", "ev", "charge", "charging", "electric",
                   "wind", "oil", "gas", "fuel", "hydrogen", "nuclear", "green", "carbon", "climate",
                   "petroleum", "pipeline", "utility", "utilities", "recycling", "charger", "chargers", "inverter",
                   "generator", "generators", "geothermal", "renewable", "renewables", "lithium", "turbine", "propane",
                   "electrical"}),
    "auto": (2, {"car", "cars", "auto", "autos", "motor", "motors", "truck", "trucks", "tire", "tires",
                 "parts", "drive", "driver", "drivers", "ride", "rides", "fleet", "garage", "vehicle",
                 "vehicles", "bike", "bikes", "moto",
                 "motorcycle", "motorcycles", "trailer", "trailers", "dealer", "dealers", "dealership", "detailing", "towing",
                 "mechanic", "mechanics", "collision", "scooter", "scooters", "ebike", "ebikes", "limo", "taxi", "carwash",
                 "forklift"}),
    "travel": (2, {"travel", "trip", "trips", "tour", "tours", "hotel", "hotels", "flight", "flights",
                   "cruise", "cruises", "vacation", "vacations", "resort", "resorts", "booking", "book",
                   "beach", "island", "airport", "air", "fly", "rental", "rentals", "camp", "camping",
                   "hostel", "hostels", "safari", "charter", "charters", "yacht", "yachts", "luggage", "passport"}),
    "education": (2, {"school", "schools", "college", "university", "academy", "learn", "learning", "course",
                      "courses", "tutor", "tutoring", "study", "class", "classes", "teach", "training",
                      "degree", "exam", "kids", "edu",
                      "tutors", "certification", "certifications", "exams", "bootcamp", "scholarship", "scholarships",
                      "preschool", "childcare", "montessori", "homeschool", "classroom", "lesson", "lessons"}),
    "jobs": (2, {"jobs", "job", "career", "careers", "hire", "hiring", "recruit", "recruiting", "talent",
                 "staff", "staffing", "work", "workers", "resume", "remote", "freelance", "gig",
                 "freelancer", "freelancers", "payroll", "employment", "employer", "employers", "recruiter", "recruiters",
                 "onboarding", "workforce"}),
    "home_services": (2, {"roofing", "roof", "plumbing", "plumber", "hvac", "heating", "cooling", "cleaning",
                          "cleaners", "pest", "movers", "moving", "repair", "repairs", "remodeling", "remodel",
                          "landscaping", "lawn", "pool", "pools", "painting", "painter", "electrician",
                          "locksmith", "flooring", "kitchen", "bath", "windows", "doors", "solar", "garage",
                          "handyman", "construction", "builder", "builders", "contractor", "contractors",
                          "siding", "gutter", "gutters", "insulation", "concrete", "drywall", "countertops", "electrical",
                          "septic", "dumpster", "fencing", "fence", "masonry", "paving", "welding", "scaffolding",
                          "excavation", "demolition", "restoration", "renovation", "renovations", "carpentry", "carpenter",
                          "roofers", "plumbers", "electricians", "appliance", "appliances", "blinds", "curtains",
                          "irrigation", "hauling", "janitorial", "exterminator", "mold", "waterproofing", "basement", "decks"}),
    "commerce": (2, {"shop", "store", "buy", "sell", "sale", "sales", "market", "deal", "deals", "price",
                     "prices", "shopping", "outlet", "supply", "supplies", "wholesale", "retail", "brand",
                     "brands", "gift", "gifts", "order", "delivery", "ship", "shipping", "cart",
                     "packaging", "fulfillment", "courier", "grocery", "promo", "coupon", "coupons", "labels", "signage",
                     "warehouse", "freight", "trucking", "pallet", "pallets", "distributor", "distributors", "vendor",
                     "vendors", "merchant", "merchants", "checkout"}),
    "food": (1, {"food", "foods", "pizza", "coffee", "tea", "wine", "beer", "bar", "grill", "kitchen", "chef",
                 "recipe", "recipes", "burger", "sushi", "bakery", "cafe", "meal", "meals", "organic",
                 "vegan", "snack", "snacks", "drink", "drinks", "juice", "taco", "tacos",
                 "restaurant", "restaurants", "catering", "caterer", "caterers", "bakeries", "brewery", "breweries",
                 "distillery", "winery", "bbq", "barbecue", "steakhouse", "vineyard", "seafood", "pasta", "cocktail",
                 "cocktails", "whiskey", "vodka", "tequila", "dessert", "desserts", "candy", "chocolate", "cheese", "grocery",
                 "farm", "farms", "farming"}),
    "fashion_beauty": (1, {"fashion", "style", "wear", "shoes", "shoe", "dress", "dresses", "jewelry", "watch",
                           "watches", "beauty", "makeup", "cosmetics", "spa", "salon", "nails", "lash",
                           "perfume", "bags", "luxury", "boutique",
                           "apparel", "clothing", "sneakers", "diamond", "diamonds", "handbags", "barber", "barbershop",
                           "lashes", "brows", "tattoo", "tattoos", "eyewear", "sunglasses", "lingerie", "swimwear",
                           "activewear", "boots", "leather", "wigs"}),
    "media": (1, {"news", "media", "tv", "radio", "music", "film", "films", "movie", "movies", "video",
                  "videos", "photo", "photos", "studio", "studios", "games", "game", "gaming", "play",
                  "sports", "sport", "bet", "fan", "fans", "stream", "podcast", "events", "tickets",
                  "concert", "concerts", "podcasts", "photographer", "photographers", "magazine", "broadcast"}),
    "business": (1, {"consulting", "agency", "marketing", "ads", "advertising", "brand", "design", "group",
                     "partners", "ventures", "solutions", "services", "global", "capital", "systems",
                     "logistics", "supply", "office", "print", "printing", "events",
                     "industrial", "manufacturing", "machining", "fabrication", "molding", "tooling", "steel", "metal",
                     "metals", "aluminum", "lumber", "timber", "plastic", "plastics", "chemical", "chemicals", "coating",
                     "coatings", "adhesive", "adhesives", "pump", "pumps", "valve", "valves", "pipe", "pipes", "crane",
                     "cranes", "rebar", "machinery", "equipment", "warehouse", "freight", "trucking", "branding",
                     "copywriting", "embroidery", "filtration", "waste", "disposal", "glass", "paper", "funeral", "cremation",
                     "nonprofit", "charity", "donation", "fundraising"}),
    "pets": (2, {"pet", "pets", "dog", "dogs", "cat", "cats", "puppy", "puppies", "kitten", "vet", "grooming",
                 "kennel", "petfood", "aquarium", "horse", "horses", "bird", "birds", "paws", "paw",
                 "veterinary", "veterinarian", "equine", "kennels", "breeder", "breeders"}),
    "fitness_sports": (2, {"fitness", "gym", "yoga", "pilates", "workout", "sport", "sports", "golf", "tennis",
                           "soccer", "football", "basketball", "baseball", "running", "run", "bike", "bikes",
                           "cycling", "fishing", "hunting", "ski", "surf", "boxing", "coach", "coaching", "athletic",
                           "crossfit", "skate", "skateboard", "marathon", "triathlon", "karate", "bowling", "swim",
                           "swimming", "hockey", "cricket", "rugby"}),
    "home_garden": (1, {"home", "homes", "house", "garden", "gardens", "kitchen", "decor", "furniture", "lighting",
                        "bath", "bed", "beds", "sofa", "rug", "rugs", "pool", "pools", "lawn", "patio", "tile",
                        "flooring", "windows", "doors", "cabinets", "interior", "interiors",
                        "mattress", "mattresses", "bedding", "curtains", "blinds", "appliances", "vacuum", "carpet",
                        "carpets", "hardwood", "fireplace", "nursery", "greenhouse", "seeds"}),
    "family_kids": (1, {"baby", "babies", "kids", "kid", "mom", "moms", "family", "toys", "toy", "school", "nanny",
                        "daycare", "parenting", "wedding", "weddings", "bridal", "bride"}),
    "arts_music": (1, {"music", "art", "arts", "photo", "photos", "photography", "studio", "studios", "film", "films",
                       "movie", "movies", "guitar", "piano", "band", "dance", "theater", "gallery", "books", "book"}),
    "gaming": (2, {"game", "games", "gaming", "play", "player", "players", "casual", "arcade", "esports", "quest",
                   "puzzle", "puzzles", "cards", "chess"}),
    "security": (2, {"security", "secure", "alarm", "alarms", "guard", "privacy", "vpn", "firewall", "identity",
                     "safe", "safety", "protect", "protection", "lock", "locks", "locksmith", "camera", "cameras",
                     "surveillance", "guards", "cctv", "encryption", "password", "passwords", "cybersecurity"}),
    "outdoors": (1, {"outdoor", "outdoors", "camping", "camp", "hiking", "trail", "trails", "adventure", "boat",
                     "boats", "lake", "beach", "mountain", "rv", "garden"}),
    "marketing": (2, {"seo", "leads", "lead", "growth", "funnel", "email", "social", "influencer", "content",
                      "media", "digital", "web", "website", "websites", "hosting", "domain", "domains", "analytics",
                      "branding", "copywriting", "promo", "podcasts"}),
    "gambling": (2, GAMBLING_WORDS),
    "wellness": (2, {"wellness", "spa", "massage", "skin", "skincare", "beauty", "salon", "hair", "nails",
                     "vitamins", "supplements", "nutrition", "diet", "keto", "organic", "natural", "herbal", "cbd",
                     "cannabis", "hemp", "vape", "kratom", "dispensary", "meditation", "sauna", "collagen", "probiotic",
                     "probiotics", "supplement"}),
}

# Everyday words that buyers keep paying for in brand names (blue, star, one, life, box...): they don't name an
# industry, but a name built on one has buyers. Chosen with the help of keyword sales statistics.
BRANDABLE_WORDS = {
    "life", "club", "one", "direct", "live", "mobile", "service", "box", "easy", "love", "center", "plus", "guide",
    "open", "local", "gold", "blue", "star", "link", "good", "blog", "team", "space", "forum", "fit", "american",
    "first", "time", "express", "management", "connect", "company", "project", "click", "med", "internet",
    "living", "daily", "red", "line", "international", "happy", "water", "bit", "big", "day", "portal", "mail",
    "max", "find", "black", "check", "sky", "point", "fast", "planet", "virtual", "spot", "phone", "list", "fun",
    "eco", "help", "source", "party", "financial", "community", "plan", "next", "hot", "dream", "better", "win",
    "future", "pure", "people", "talk", "meta", "share", "room", "technology", "soft", "clean", "test", "america",
    "factory", "way", "united", "trust", "mind", "call", "discount", "rock", "park", "tube", "master", "light",
    "fresh", "creative", "magic", "body", "sun", "products", "cool", "custom", "urban", "place", "street",
    "modern", "finder", "core", "support", "expert", "key", "earth", "man", "vip", "science", "pop", "view",
    "prime", "tools", "today", "system", "reviews", "post", "simple", "show", "review", "euro", "elite", "total",
    "farm", "event", "private", "choice", "brain", "nation", "joy", "smart", "green", "world", "pro", "net",
    "zone", "hub", "lab", "labs", "go", "now", "top", "best", "new", "true", "real", "super", "mega", "power",
    "rise", "bright", "wise", "nova", "nest", "spark", "wave", "peak", "bloom", "bold", "swift", "zen"}

# Grammar words: real and frequent, but a name made of them has no subject to sell.
FUNCTION_WORDS = {"the", "a", "an", "and", "or", "but", "if", "of", "to", "in", "on", "at", "by", "for", "with",
                  "from", "as", "is", "are", "was", "were", "be", "been", "being", "am", "has", "have", "had",
                  "do", "does", "did", "not", "no", "yes", "this", "that", "these", "those", "there", "their",
                  "they", "them", "then", "than", "he", "she", "him", "her", "his", "hers", "its", "it", "we",
                  "us", "our", "ours", "you", "your", "yours", "i", "me", "my", "mine", "who", "whom", "whose",
                  "which", "what", "when", "where", "why", "how", "would", "could", "should", "might", "must",
                  "shall", "will", "can", "may", "quite", "very", "rather", "just", "also", "too", "so", "such",
                  "some", "any", "each", "every", "either", "neither", "both", "few", "many", "much", "more",
                  "most", "other", "another", "into", "onto", "upon", "about", "above", "below", "under",
                  "over", "again", "once", "here", "while", "though", "although", "because", "since", "until",
                  "unless", "whether", "yet", "still", "already", "almost", "even", "ever", "never", "always",
                  "often", "perhaps", "maybe", "got", "get", "gets", "getting", "went", "gone", "said", "says",
                  "meant", "seem", "seems", "seemed", "thus", "hence", "whereas", "towards", "toward", "within",
                  "without", "across", "among", "between", "through", "during", "before", "after", "around"}

# Service words that pair well with a city (geo + service).
# Real cities whose name a buyer reads as an everyday word or a first name: Malé, Pest, Ha'il, Oral (Kazakhstan), Hub
# (Pakistan), Salé. "legalmale" and "pestlook" are not local-business names. Cities known by the word itself (phoenix,
# buffalo, orlando, jackson) stay cities.
NOT_A_CITY = frozenset("""
aba alain alexandra americana angeles ann aba bama banda barking bath batman bello bender brits bush centennial
centurion chas chia chu commonwealth concordia constantine coo corona cypress enterprise erode elizabeth fuji gao gent
george hagen hail hassan hitachi hub hue independence international jos kara kennedy kira latina leon mage male man
mango marino mary mascara mau metro mobile muse nada nancy natal nice nigel norman oral orange paradise perm pest pueblo
queens reading rodriguez rosetta ruse saga sakura sale samba samson san santana santos sari sector shaping split springs
surprise tours toyota universal van virginia vista vladimir
""".split())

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
    "valium", "xanax", "adderall", "percocet", "vicodin", "levitra", "oxycontin", "klonopin", "propecia",
    "zara", "uniqlo", "sephora", "loreal", "maybelline", "colgate", "gillette", "pampers", "viagra",
    "cialis", "zillow", "mclaren", "spacex", "ozempic", "bestbuy", "homedepot", "wholefoods", "bankofamerica", "foxnews",
    "nytimes", "washingtonpost", "footlocker", "victoriassecret", "dollartree", "autozone", "walgreens",
    "nordstrom", "tjmaxx", "ralphlauren", "calvinklein", "underarmour", "newbalance", "northface", "levis",
    "kohls", "macys", "lowes", "jcpenney", "amazonprime", "primevideo", "doordash",
    "grubhub", "ubereats", "instacart", "venmo", "cashapp", "squarespace", "wix",
    "mailchimp", "hubspot", "zendesk", "atlassian", "github", "gitlab", "stackoverflow", "duolingo", "peloton",
    "chipotle", "dunkin", "wendys", "tacobell", "pizzahut", "krispykreme", "wegovy", "pfizer", "moderna", "redbull", "heineken", "budweiser", "marlboro",
    "cybertruck", "cybercab", "starlink", "neuralink", "yeezy", "airjordan", "mounjaro", "zepbound", "powerball",
    "megamillions", "labubu", "deepseek",
}
# Brands whose one-letter-off spellings are ordinary names (cybercat, startlink, neuralinc, eezy): the
# brand itself still counts, but near misses are not treated as typosquats.
BRAND_NO_TYPO = {"cybercab", "starlink", "neuralink", "yeezy", "valium", "xanax", "adderall", "percocet", "vicodin", "levitra", "oxycontin", "klonopin", "propecia"}

# Famous brands that are also ordinary words: fine as the word ("apple pie"), risky next to the
# brand's own trade ("amazonshop", "appleiphone"). Scored as a smaller, non-fatal risk.
BRAND_WORDS = {"amazon", "apple", "shell", "target", "zoom", "visa", "chase", "oracle", "uber", "slack",
               "canon", "subway", "jaguar", "puma", "corona", "dove", "gap", "kindle", "alexa",
               "android", "windows", "office", "outlook", "excel", "prime", "fanta", "sprite", "orbit",
               "mars", "tide", "stripe", "robinhood", "ford", "lincoln", "delta", "united", "sprint", "virgin", "monster", "safari"}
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
            "abuse", "porno", "slave", "junk", "trash", "garbage", "worst", "boring", "sad", "pain", "rip",
            "horrible", "horribly", "terrible", "terribly", "awful", "obnoxious", "foul", "nasty", "disgusting",
            "gross", "idiot", "moron", "dirty", "filthy", "creepy", "hostile", "violent", "violence", "cruel",
            "angry", "rage", "hell", "damn", "cursed", "curse", "doom", "fear", "scary", "panic", "chaos",
            "chaotic", "disaster", "tragedy", "tragic", "misery", "miserable", "lonely", "useless", "worthless",
            "loser", "losers", "poorer", "poverty", "debt", "lawsuit", "sued", "corrupt", "corruption", "stolen",
            "theft", "thief", "crime", "criminal", "prison", "jail", "cancer", "tumor", "infection", "vomit"}

ADULT = {"sex", "porn", "porno", "xxx", "nude", "nudes", "naked", "milf", "escort", "escorts", "fetish",
         "erotic", "cam", "cams", "hentai", "boobs", "dick", "pussy", "fuck", "shit", "bitch", "cock", "pussy", "cock", "dick", "tits", "boobs", "fuck", "fucking", "shit", "cum", "anal", "horny", "slut",
         "whore", "hooker", "camgirl", "camgirls", "onlyfans", "hentai", "erotic", "erotica", "orgy", "bdsm"}

GRIM = frozenset(ADULT | NEGATIVE)

# Swear words: unlike adult terms (a real niche), almost nobody resells them. NameBio all-time: "fuck" 34
# sales, "shit" 11, "bitch" 6, against hundreds for "sex" or ordinary words.
PROFANITY = {"fuck", "fucking", "fucker", "shit", "shitty", "bitch", "bitches", "cunt", "asshole", "bastard",
             "motherfucker", "dickhead", "piss", "wanker", "twat", "fart", "farts",
             "shite", "crap", "crappy", "bullshit", "arse", "arsehole"}

REGULATED = {"casino", "casinos", "poker", "bet", "bets", "betting", "slots", "gamble", "gambling", "lottery",
             "cbd", "cannabis", "weed", "marijuana", "vape", "vapes", "kratom", "pills", "rx", "steroids",
             "pharmacy", "viagra", "cialis", "tobacco", "cigar", "cigars", "firearms", "ammo"}

# Prescription drugs sold by spam pharmacies: brand names are trademarks, all face ad bans and pharmacy licensing.
RX_DRUGS = {"valium", "xanax", "adderall", "ambien", "percocet", "vicodin", "levitra", "oxycontin", "klonopin",
            "tramadol", "oxycodone", "hydrocodone", "alprazolam", "diazepam", "lorazepam", "clonazepam",
            "phentermine", "propecia", "kamagra", "zolpidem"}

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
