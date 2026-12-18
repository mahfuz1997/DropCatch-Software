"""Word lists for the City + service finder (dropcatch/geo.py).

DESTINATIONS: islands, regions, resort towns and parks that local-service and travel names are built on
(CaymanScubaDiving, MallorcaPrivateChef, LanzaroteLuxuryVilla) but that the city list leaves out, because it
starts at 100,000 people. Country code per place.

SERVICES: the last word of a service phrase ("scuba diving", "private chef", "car rental"), by category.
The words before it can be any real words ("luxury villa", "private guide", "boat tour").
"""
from __future__ import annotations

DESTINATIONS: dict[str, str] = {
    # Caribbean and Atlantic
    "cayman": "KY", "grandcayman": "KY", "stlucia": "LC", "aruba": "AW", "bonaire": "BQ", "curacao": "CW",
    "bahamas": "BS", "nassau": "BS", "exuma": "BS", "eleuthera": "BS", "bimini": "BS", "abaco": "BS",
    "bermuda": "BM", "jamaica": "JM", "negril": "JM", "montegobay": "JM", "ochorios": "JM", "barbados": "BB",
    "antigua": "AG", "barbuda": "AG", "stkitts": "KN", "nevis": "KN", "stmaarten": "SX", "stmartin": "MF",
    "anguilla": "AI", "stbarts": "BL", "stbarth": "BL", "stthomas": "VI", "stjohn": "VI", "stcroix": "VI",
    "tortola": "VG", "virgingorda": "VG", "bvi": "VG", "usvi": "VI", "grenada": "GD", "stvincent": "VC",
    "grenadines": "VC", "bequia": "VC", "mustique": "VC", "dominica": "DM", "martinique": "MQ",
    "guadeloupe": "GP", "tobago": "TT", "puntacana": "DO", "samana": "DO", "puertoplata": "DO",
    "turksandcaicos": "TC", "turksandcaicos": "TC", "providenciales": "TC", "roatan": "HN", "utila": "HN",
    "belize": "BZ", "ambergris": "BZ", "cozumel": "MX", "tulum": "MX", "playadelcarmen": "MX",
    "islamujeres": "MX", "holbox": "MX", "cabo": "MX", "loscabos": "MX", "cabosanlucas": "MX",
    "puertovallarta": "MX", "rivieramaya": "MX", "mazatlan": "MX", "sayulita": "MX", "oaxaca": "MX",
    "vieques": "PR", "culebra": "PR", "keywest": "US", "floridakeys": "US", "keylargo": "US",
    "islamorada": "US", "marathon": "US",
    # Europe: islands, coasts, regions
    "mallorca": "ES", "majorca": "ES", "menorca": "ES", "minorca": "ES", "ibiza": "ES", "formentera": "ES",
    "tenerife": "ES", "lanzarote": "ES", "fuerteventura": "ES", "grancanaria": "ES", "lapalma": "ES",
    "canaryislands": "ES", "canaries": "ES", "costadelsol": "ES", "costabrava": "ES", "costablanca": "ES",
    "marbella": "ES", "andalucia": "ES", "andalusia": "ES", "sansebastian": "ES", "sitges": "ES",
    "algarve": "PT", "madeira": "PT", "azores": "PT", "lagos": "PT", "cascais": "PT", "sintra": "PT",
    "santorini": "GR", "mykonos": "GR", "crete": "GR", "corfu": "GR", "rhodes": "GR", "zakynthos": "GR",
    "kefalonia": "GR", "naxos": "GR", "paros": "GR", "milos": "GR", "skiathos": "GR", "lefkada": "GR",
    "halkidiki": "GR", "kos": "GR", "sicily": "IT", "sardinia": "IT", "capri": "IT", "amalfi": "IT",
    "amalficoast": "IT", "positano": "IT", "sorrento": "IT", "tuscany": "IT", "florence": "IT",
    "lakecomo": "IT", "lakegarda": "IT", "cinqueterre": "IT", "dolomites": "IT", "puglia": "IT",
    "tuscan": "IT", "portofino": "IT", "taormina": "IT", "venezia": "IT", "provence": "FR", "riviera": "FR",
    "frenchriviera": "FR", "cotedazur": "FR", "stmoritz": "CH", "sttropez": "FR", "cannes": "FR",
    "corsica": "FR", "normandy": "FR", "brittany": "FR", "chamonix": "FR", "courchevel": "FR",
    "megeve": "FR", "zermatt": "CH", "verbier": "CH", "interlaken": "CH", "davos": "CH", "gstaad": "CH",
    "tyrol": "AT", "innsbruck": "AT", "salzburg": "AT", "kitzbuhel": "AT", "bavaria": "DE",
    "dubrovnik": "HR", "hvar": "HR", "split": "HR", "istria": "HR", "dalmatia": "HR", "montenegro": "ME",
    "kotor": "ME", "budva": "ME", "malta": "MT", "gozo": "MT", "cyprus": "CY", "paphos": "CY",
    "ayianapa": "CY", "bodrum": "TR", "antalya": "TR", "cappadocia": "TR", "fethiye": "TR", "marmaris": "TR",
    "alanya": "TR", "iceland": "IS", "reykjavik": "IS", "lofoten": "NO", "tromso": "NO", "lapland": "FI",
    "faroe": "FO", "scottishhighlands": "GB", "highlands": "GB", "cornwall": "GB", "devon": "GB",
    "cotswolds": "GB", "lakedistrict": "GB", "isleofwight": "GB", "jersey": "JE", "guernsey": "GG",
    "edinburgh": "GB", "galway": "IE", "killarney": "IE", "kerry": "IE", "connemara": "IE",
    # Indian Ocean, Africa, Middle East
    "seychelles": "SC", "mauritius": "MU", "maldives": "MV", "zanzibar": "TZ", "kilimanjaro": "TZ",
    "serengeti": "TZ", "masaimara": "KE", "madagascar": "MG", "reunion": "RE", "capetown": "ZA",
    "krugerpark": "ZA", "kruger": "ZA", "victoriafalls": "ZW", "okavango": "BW", "marrakech": "MA",
    "marrakesh": "MA", "essaouira": "MA", "agadir": "MA", "sharm": "EG", "sharmelsheikh": "EG",
    "hurghada": "EG", "dahab": "EG", "luxor": "EG", "petra": "JO", "aqaba": "JO", "eilat": "IL",
    "dubai": "AE", "abudhabi": "AE", "oman": "OM", "muscat": "OM", "doha": "QA", "bahrain": "BH",
    # Asia and Pacific
    "bali": "ID", "lombok": "ID", "gili": "ID", "komodo": "ID", "ubud": "ID", "seminyak": "ID",
    "canggu": "ID", "rajaampat": "ID", "phuket": "TH", "kohsamui": "TH", "samui": "TH", "krabi": "TH",
    "kophangan": "TH", "kohtao": "TH", "kohlanta": "TH", "kohchang": "TH", "huahin": "TH", "pattaya": "TH",
    "chiangmai": "TH", "langkawi": "MY", "penang": "MY", "borneo": "MY", "sabah": "MY", "boracay": "PH",
    "palawan": "PH", "elnido": "PH", "coron": "PH", "siargao": "PH", "bohol": "PH", "cebu": "PH",
    "halong": "VN", "halongbay": "VN", "hoian": "VN", "danang": "VN", "nhatrang": "VN", "phuquoc": "VN",
    "siemreap": "KH", "angkor": "KH", "luangprabang": "LA", "goa": "IN", "kerala": "IN", "rajasthan": "IN",
    "kashmir": "IN", "ladakh": "IN", "darjeeling": "IN", "rishikesh": "IN", "srilanka": "LK",
    "nepal": "NP", "everest": "NP", "pokhara": "NP", "bhutan": "BT", "okinawa": "JP", "hokkaido": "JP",
    "niseko": "JP", "kyoto": "JP", "jeju": "KR", "fiji": "FJ", "tahiti": "PF", "borabora": "PF",
    "moorea": "PF", "samoa": "WS", "tonga": "TO", "vanuatu": "VU", "cookislands": "CK", "rarotonga": "CK",
    "palau": "PW", "guam": "GU", "saipan": "MP", "newcaledonia": "NC", "queenstown": "NZ",
    "rotorua": "NZ", "wanaka": "NZ", "waiheke": "NZ", "goldcoast": "AU", "sunshinecoast": "AU",
    "byronbay": "AU", "cairns": "AU", "whitsundays": "AU", "greatbarrierreef": "AU", "tasmania": "AU",
    "noosa": "AU", "uluru": "AU",
    # North America
    "hawaii": "US", "maui": "US", "oahu": "US", "kauai": "US", "kona": "US", "honolulu": "US",
    "waikiki": "US", "lanai": "US", "molokai": "US", "napa": "US", "napavalley": "US", "sonoma": "US",
    "tahoe": "US", "laketahoe": "US", "aspen": "US", "vail": "US", "breckenridge": "US", "telluride": "US",
    "parkcity": "US", "jacksonhole": "US", "bigsky": "US", "sedona": "US", "yosemite": "US",
    "yellowstone": "US", "grandcanyon": "US", "zion": "US", "moab": "US", "bigsur": "US", "catalina": "US",
    "malibu": "US", "palmsprings": "US", "carmel": "US", "monterey": "US", "santacruz": "US",
    "outerbanks": "US", "obx": "US", "myrtlebeach": "US", "hiltonhead": "US", "savannah": "US",
    "charleston": "US", "destin": "US", "panamacity": "US", "clearwater": "US", "naples": "US",
    "sanibel": "US", "capecod": "US", "nantucket": "US", "marthasvineyard": "US", "hamptons": "US",
    "montauk": "US", "barharbor": "US", "acadia": "US", "poconos": "US", "catskills": "US",
    "adirondacks": "US", "smokymountains": "US", "gatlinburg": "US", "pigeonforge": "US", "branson": "US",
    "lakegeorge": "US", "sanjuanislands": "US", "whistler": "CA", "banff": "CA", "jasper": "CA",
    "niagara": "CA", "niagarafalls": "CA", "muskoka": "CA", "tofino": "CA", "mounttremblant": "CA",
    "alaska": "US", "juneau": "US", "ketchikan": "US",
    # Latin America
    "galapagos": "EC", "patagonia": "AR", "machupicchu": "PE", "cusco": "PE", "cuzco": "PE",
    "atacama": "CL", "easterisland": "CL", "cartagena": "CO", "medellin": "CO", "costarica": "CR",
    "tamarindo": "CR", "guanacaste": "CR", "arenal": "CR", "manuelantonio": "CR", "panama": "PA",
    "bocasdeltoro": "PA", "riodejaneiro": "BR", "buzios": "BR", "florianopolis": "BR", "ipanema": "BR",
    "copacabana": "BR", "fernandodenoronha": "BR", "iguazu": "AR", "mendoza": "AR", "bariloche": "AR",
    "uyuni": "BO",
}

# Last word of a service phrase -> category. Plurals are added below.
SERVICES: dict[str, set[str]] = {
    "Travel & activities": {
        "diving", "dive", "divers", "scuba", "snorkeling", "snorkel", "snorkelling", "surfing", "surf",
        "kitesurfing", "kiting", "windsurfing", "sailing", "kayaking", "kayak", "paddleboard", "rafting",
        "fishing", "charter", "charters", "cruise", "cruises", "yacht", "yachts", "boat", "boats", "catamaran",
        "tour", "tours", "touring", "excursion", "excursions", "safari", "safaris", "trek", "trekking",
        "hiking", "hike", "climbing", "skiing", "ski", "snowboarding", "heliskiing", "golf", "golfing",
        "guide", "guides", "guided", "travel", "travels", "trip", "trips", "vacation", "vacations", "holiday",
        "holidays", "getaway", "getaways", "honeymoon", "retreat", "retreats", "adventure", "adventures",
        "expedition", "expeditions", "transfer", "transfers", "shuttle", "rental", "rentals", "hire",
        "villa", "villas", "hotel", "hotels", "resort", "resorts", "lodge", "lodges", "inn", "cabin",
        "cabins", "cottage", "cottages", "chalet", "chalets", "apartment", "apartments", "condo", "condos",
        "hostel", "bnb", "camping", "glamping", "campground", "accommodation", "lodging", "stays",
        "concierge", "chef", "chefs", "butler", "nanny", "babysitter", "photographer", "photographers",
        "photography", "photo", "photos", "videographer", "drone", "wedding", "weddings", "elopement",
        "elopements", "nightlife", "tickets", "attractions", "sightseeing", "jeep", "atv", "buggy",
        "segway", "helicopter", "balloon", "parasailing", "ziplining", "zipline", "spa", "massage", "yoga",
    },
    "Home services": {
        "plumber", "plumbing", "electrician", "electrical", "roofing", "roofer", "roof", "hvac", "heating",
        "cooling", "aircon", "locksmith", "movers", "moving", "removals", "storage", "cleaning", "cleaners",
        "cleaner", "maid", "maids", "janitorial", "landscaping", "landscaper", "lawn", "gardener",
        "gardening", "tree", "arborist", "pest", "exterminator", "handyman", "painter", "painters",
        "painting", "remodeling", "remodel", "renovation", "renovations", "builder", "builders",
        "construction", "contractor", "contractors", "flooring", "carpet", "tile", "kitchen", "kitchens",
        "bath", "bathrooms", "windows", "doors", "fencing", "fence", "decks", "concrete", "paving",
        "masonry", "drywall", "insulation", "gutters", "siding", "solar", "pool", "pools", "septic",
        "towing", "junk", "dumpster", "hauling", "restoration", "mold", "garage", "appliance", "repair",
        "repairs", "glass", "security", "alarm", "alarms", "blinds", "shutters", "upholstery", "laundry",
    },
    "Legal": {
        "lawyer", "lawyers", "attorney", "attorneys", "law", "legal", "injury", "accident", "divorce",
        "immigration", "dui", "dwi", "bail", "bankruptcy", "probate", "notary", "solicitor", "solicitors",
        "paralegal", "trademark", "patent", "visa", "visas", "court",
    },
    "Health & beauty": {
        "dentist", "dentists", "dental", "orthodontist", "orthodontics", "doctor", "doctors", "clinic",
        "clinics", "chiropractor", "chiropractic", "physio", "physiotherapy", "therapy", "therapist",
        "counseling", "psychologist", "rehab", "detox", "pharmacy", "optometrist", "dermatologist",
        "surgeon", "surgery", "lasik", "medspa", "botox", "urgentcare", "hospital", "nursing", "homecare",
        "salon", "barber", "barbers", "hair", "nails", "tattoo", "tattoos", "gym", "fitness", "trainer",
        "pilates", "crossfit", "boxing", "karate", "nutritionist", "acupuncture", "vet", "vets",
        "veterinarian", "grooming", "kennel", "petsitter",
    },
    "Real estate": {
        "realty", "realtor", "realtors", "realestate", "homes", "homesforsale", "houses", "property",
        "properties", "estates", "land", "lots", "mortgage", "mortgages", "loans", "lettings", "leasing",
        "housing", "lofts", "offices", "coworking",
    },
    "Food & events": {
        "catering", "caterer", "caterers", "restaurant", "restaurants", "dining", "diner", "cafe",
        "bakery", "bakeries", "cakes", "pizza", "sushi", "tacos", "bbq", "brewery", "winery", "wineries",
        "wine", "vineyard", "vineyards", "bar", "bars", "pub", "pubs", "food", "eats", "delivery",
        "events", "venue", "venues", "party", "parties", "dj", "djs", "band", "florist", "flowers",
        "planner", "planners",
    },
    "Auto & transport": {
        "auto", "autos", "car", "cars", "mechanic", "tires", "tyres", "carwash", "detailing", "bodyshop",
        "dealer", "dealers", "motors", "trucks", "taxi", "taxis", "cab", "cabs", "limo", "limos",
        "limousine", "chauffeur", "driver", "drivers", "bus", "coach", "scooter", "scooters", "bike",
        "bikes", "motorbike", "ebike", "parking", "courier", "freight", "trucking", "logistics", "airport",
    },
    "Business & local": {
        "insurance", "accountant", "accountants", "accounting", "bookkeeping", "tax", "cpa", "payroll",
        "bank", "jobs", "careers", "recruiting", "staffing", "news", "weather", "directory", "guide",
        "marketing", "seo", "webdesign", "printing", "signs", "tutor", "tutoring", "tutors", "school",
        "schools", "academy", "lessons", "classes", "daycare", "preschool", "church", "funeral",
        "translation", "translator", "interpreter", "jewelry", "furniture", "shop", "store", "market",
    },
}

SERVICE_CATEGORY: dict[str, str] = {}
for _cat, _words in SERVICES.items():
    for _w in _words:
        SERVICE_CATEGORY.setdefault(_w, _cat)
        if not _w.endswith(("s", "ing", "y", "ics", "ery")) and len(_w) > 3:
            SERVICE_CATEGORY.setdefault(_w + "s", _cat)

# Ready-made service lists for the generator, by category: phrases, written with spaces.
PRESETS: dict[str, list[str]] = {
    "Travel": ["diving", "scuba diving", "snorkeling", "car rental", "boat tour", "boat tours", "boat rental",
               "yacht charter", "fishing charter", "private chef", "private guide", "private tours", "tours",
               "luxury villa", "villas", "photographer", "wedding photographer", "airport transfer", "excursions",
               "surf school", "kitesurfing", "sailing", "golf", "spa", "weddings", "dinner cruise"],
    "Home services": ["plumber", "electrician", "roofing", "hvac", "locksmith", "movers", "pest control",
                      "cleaning", "landscaping", "painters", "towing", "handyman", "garage doors", "pool service",
                      "junk removal", "tree service", "pressure washing", "carpet cleaning"],
    "Legal": ["lawyer", "attorney", "injury lawyer", "divorce lawyer", "dui lawyer", "immigration lawyer",
              "criminal lawyer", "bail bonds"],
    "Health & beauty": ["dentist", "orthodontist", "chiropractor", "med spa", "physical therapy", "urgent care",
                        "plastic surgeon", "hair salon", "barber", "tattoo", "yoga", "personal trainer"],
    "Real estate": ["realtor", "real estate", "homes", "condos", "property management", "apartments",
                    "homes for sale", "luxury homes"],
    "Food & events": ["catering", "wedding venue", "dj", "florist", "bakery", "food tours", "wine tours"],
    "Auto": ["auto repair", "car wash", "tires", "auto glass", "limo", "taxi", "car service", "scooter rental"],
}
