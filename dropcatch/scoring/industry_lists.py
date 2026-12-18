"""Hand-made lists for the domain-industry parameters (docs/domain-scoring.md, sources S34-S40).

Kept short on purpose: each list holds the clear cases, so a miss costs nothing and a hit means what it says.
"""

# ---- buyer fit ---------------------------------------------------------------------------------------------------
# Words small businesses put in front of their trade (PrecisionRoofing, SummitPlumbing).
TRADE_DESCRIPTORS = {
    "summit", "premier", "precision", "elite", "pro", "quality", "reliable", "trusted", "superior", "allstar",
    "allpro", "advanced", "affordable", "american", "pioneer", "patriot", "liberty", "eagle", "pinnacle", "apex",
    "keystone", "cornerstone", "benchmark", "classic", "complete", "custom", "dependable", "express", "first",
    "five", "golden", "heritage", "honest", "integrity", "legacy", "master", "metro", "midwest", "modern",
    "national", "northern", "southern", "eastern", "western", "coastal", "valley", "mountain", "river", "lakeside",
    "pacific", "atlantic", "prime", "pristine", "proven", "rapid", "royal", "select", "signature", "skyline",
    "sterling", "superb", "supreme", "titan", "total", "true", "ultimate", "united", "victory", "vision", "worthy",
    "accurate", "ace", "alpha", "anchor", "arrow", "bluesky", "bright", "budget", "capital", "champion", "citywide",
    "clearview", "crown", "diamond", "direct", "dynamic", "evergreen", "excel", "family", "freedom", "frontier",
    "gold", "guardian", "hometown", "landmark", "lone", "neighborhood", "oak", "pinecrest", "platinum", "redline",
    "rocky", "safeguard", "shield", "silver", "solid", "star", "sunrise", "sunset", "swift", "tristate", "trinity",
}
# Local trades and practices: the businesses that name themselves that way.
LOCAL_TRADES = {
    "roofing", "plumbing", "electric", "electrical", "hvac", "heating", "cooling", "painting", "painters",
    "landscaping", "lawn", "fencing", "concrete", "paving", "masonry", "construction", "builders", "remodeling",
    "renovation", "flooring", "carpet", "cabinets", "countertops", "windows", "doors", "siding", "gutters",
    "insulation", "drywall", "excavation", "demolition", "towing", "auto", "autobody", "collision", "tire", "tires",
    "glass", "locksmith", "moving", "movers", "storage", "cleaning", "janitorial", "maids", "pest", "termite",
    "pools", "spa", "irrigation", "tree", "septic", "drain", "restoration", "waterproofing", "solar", "garage",
    "appliance", "handyman", "dental", "dentistry", "orthodontics", "chiropractic", "physicaltherapy", "vet",
    "veterinary", "optometry", "dermatology", "pediatrics", "law", "legal", "accounting", "tax", "insurance",
    "realty", "homes", "properties", "mortgage", "salon", "barber", "nails", "fitness", "yoga", "martialarts",
    "catering", "bakery", "florist", "photography", "printing", "signs", "welding", "machining", "trucking",
    "logistics", "staffing", "security", "alarm", "pharmacy", "clinic", "surgery", "medical", "eyecare",
}
# City + one of these has neither a local buyer nor a lead-gen buyer.
NONLOCAL_TERMS = {
    "crypto", "bitcoin", "btc", "ethereum", "nft", "nfts", "token", "coin", "coins", "blockchain", "software",
    "app", "apps", "saas", "api", "cloud", "recipes", "recipe", "games", "gaming", "memes", "meme", "ai",
    "chatbot", "wallpaper", "wallpapers", "lyrics", "quotes", "emoji", "font", "fonts", "ebook", "ebooks",
    "podcast", "vpn", "hosting", "domains", "seo", "forex", "stocks", "trading", "metaverse", "web3",
}
# Dead product categories: nobody is left to buy (distinct from the fads in lexicon.FADING).
OBSOLETE_TECH = {
    "dvd", "dvds", "vhs", "fax", "faxes", "pager", "pagers", "mp3", "mp3s", "ipod", "ipods", "netbook", "netbooks",
    "dialup", "modem", "modems", "floppy", "diskette", "cdrom", "camcorder", "camcorders", "walkman", "minidisc",
    "palmpilot", "blackberry", "myspace", "geocities", "napster", "kazaa", "limewire", "winamp", "betamax",
    "laserdisc", "cassette", "cassettes", "rolodex", "typewriter", "typewriters", "telex", "beeper", "beepers",
    "flashplayer", "realplayer", "dvdrental", "videorental", "photocd", "zipdrive", "wap", "isdn", "palmtop",
    "pda", "pdas", "smartwatch3g", "3g", "2g", "netscape", "aol", "icq", "msn", "friendster", "orkut", "vine",
}
# Common first names and surnames (US census and SSA lists, plus frequent Hispanic, Indian and pinyin forms).
FIRST_NAMES = set("""
james john robert michael william david richard joseph thomas charles christopher daniel matthew anthony mark donald
steven paul andrew joshua kenneth kevin brian george timothy ronald edward jason jeffrey ryan jacob gary nicholas
eric jonathan stephen larry justin scott brandon benjamin samuel gregory alexander frank patrick raymond jack dennis
jerry tyler aaron jose adam nathan henry douglas zachary peter kyle noah ethan jeremy walter christian keith roger
terry austin sean gerald carl harold dylan arthur lawrence jordan jesse bryan billy bruce gabriel joe logan alan
juan albert willie elijah wayne randy vincent mason roy ralph bobby russell bradley philip eugene mary patricia
jennifer linda elizabeth barbara susan jessica sarah karen lisa nancy betty sandra margaret ashley kimberly emily
donna michelle carol amanda melissa deborah stephanie dorothy rebecca sharon laura cynthia amy kathleen angela
shirley brenda emma anna pamela nicole samantha katherine christine helen debra rachel carolyn janet maria catherine
heather diane olivia julie joyce victoria ruth virginia lauren kelly christina joan evelyn judith andrea hannah
megan cheryl jacqueline martha madison teresa gloria sara janice ann kathryn abigail sophia frances jean alice judy
isabella julia grace amber denise danielle marilyn beverly charlotte natalie theresa diana brittany doris kayla
alexis lori marie carlos luis miguel jorge pedro manuel ricardo fernando javier alejandro rafael sergio diego
francisco eduardo roberto mario raul andres ana carmen rosa sofia lucia valentina camila gabriela daniela paula
raj rahul amit priya anita sunil vijay ravi arjun rohan neha pooja deepak sanjay anil suresh ramesh kumar ajay
wei li ming hui jun xin yan lei jing fang hong ying ling chen hao yu tao
""".split())
SURNAMES = set("""
smith johnson williams brown jones garcia miller davis rodriguez martinez hernandez lopez gonzalez wilson anderson
thomas taylor moore jackson martin lee perez thompson white harris sanchez clark ramirez lewis robinson walker
young allen king wright scott torres nguyen hill flores green adams nelson baker hall rivera campbell mitchell
carter roberts gomez phillips evans turner diaz parker cruz edwards collins reyes stewart morris morales murphy
cook rogers gutierrez ortiz morgan cooper peterson bailey reed kelly howard ramos kim cox ward richardson watson
brooks chavez wood james bennett gray mendoza ruiz hughes price alvarez castillo sanders patel myers long ross
foster jimenez powell jenkins perry russell sullivan bell coleman butler henderson barnes gonzales fisher vasquez
simmons romero jordan patterson alexander hamilton graham reynolds griffin wallace moreno west cole hayes bryant
herrera gibson ellis tran medina aguilar stevens murray ford castro marshall owens harrison fernandez mcdonald
woods washington kennedy wells vargas henry chen freeman webb tucker guzman burns crawford olson simpson porter
hunter gordon mendez silva shaw snyder mason dixon munoz hunt hicks holmes palmer wagner black robertson boyd rose
stone salazar fox warren mills meyer rice schmidt garza daniels ferguson nichols stephens soto weaver ryan gardner
payne grant dunn kelley spencer hawkins arnold pierce vazquez hansen peters santos hart bradley knight elliott
cunningham duncan armstrong hudson carroll lane riley andrews alvarado ray delgado berry perkins hoffman johnston
matthews pena richards contreras willis carpenter lawrence sandoval guerrero george chapman rios estrada ortega
watkins greene nunez wheeler valdez harper burke larson santiago maldonado morrison franklin carlson austin
singh sharma gupta kumar shah mehta reddy rao iyer nair joshi agarwal wang zhang liu yang huang zhao wu zhou xu sun
ma zhu hu guo he lin luo gao zheng liang xie song tang
""".split())
# Surnames that are also ordinary words: not treated as personal names.
SURNAME_WORDS = {"king", "baker", "young", "hill", "green", "hall", "white", "black", "brown", "wood", "woods",
                 "stone", "rose", "price", "long", "rice", "fox", "hunt", "hunter", "bell", "cook", "carpenter",
                 "gardner", "porter", "mason", "ward", "reed", "grant", "west", "cole", "ray", "lane", "knight",
                 "sun", "ma", "he", "hu", "lin", "song", "mills", "banks", "page", "major", "golden", "berry",
                 "fisher", "burns", "parker", "carter", "walker", "turner", "cooper", "miller", "foster", "harper",
                 "snyder", "shaw", "power", "powell", "gray", "palmer", "marshall", "ford", "wells", "hart", "pierce",
                 "ross", "may", "rich", "wise", "moody", "best", "law", "chase", "bush", "rush", "jordan", "henry",
                 "james", "thomas", "george", "lee", "martin", "kelly", "spencer", "austin", "dixon", "boyd", "lawrence"}
COMPANY_WORDS = {"law", "legal", "attorney", "attorneys", "lawyer", "lawyers", "group", "consulting", "dental",
                 "realty", "homes", "insurance", "plumbing", "roofing", "construction", "electric", "motors",
                 "auto", "cpa", "accounting", "associates", "partners", "inc", "llc", "co", "company", "and", "sons",
                 "studio", "design", "photography", "builders", "landscaping", "clinic", "md", "dds", "pc"}

# ---- spelling and sound ------------------------------------------------------------------------------------------
SILENT_PATTERNS = (r"^kn", r"^gn", r"^wr", r"^ps", r"^pn", r"mb$", r"mn$", r"(?<![aeiou])gh", r"lk$", r"ough",
                   r"isl", r"^rh", r"^wh(?=o)", r"stle$", r"gue$", r"bt$")
ABSTRACT_SUFFIXES = ("ness", "ity", "tion", "sion", "ment", "ism", "ance", "ence", "hood", "ship", "dom")
LEXICALISED_PLURALS = {"sports", "news", "sales", "kids", "mens", "pets", "arts", "goods", "games", "jobs", "cars",
                       "homes", "deals", "tours", "foods", "toys", "books", "tools", "parts", "shoes", "clothes",
                       "glasses", "jeans", "pants", "physics", "economics", "athletics", "mathematics", "graphics",
                       "electronics", "ethics", "logistics", "analytics", "politics", "series", "species", "means",
                       "headquarters", "savings", "earnings", "lyrics", "outdoors", "wheels", "pros", "experts",
                       "friends", "people", "women", "men", "children", "teens", "boys", "girls", "ladies"}
# British spelling -> American (in .com the American form is the market).
BRITISH = {"colour": "color", "colours": "colors", "centre": "center", "centres": "centers", "tyre": "tire",
           "tyres": "tires", "theatre": "theater", "metre": "meter", "litre": "liter", "favour": "favor",
           "favourite": "favorite", "flavour": "flavor", "honour": "honor", "humour": "humor", "labour": "labor",
           "neighbour": "neighbor", "harbour": "harbor", "behaviour": "behavior", "organisation": "organization",
           "organise": "organize", "realise": "realize", "analyse": "analyze", "catalogue": "catalog",
           "dialogue": "dialog", "programme": "program", "jewellery": "jewelry", "aluminium": "aluminum",
           "cheque": "check", "grey": "gray", "defence": "defense", "licence": "license", "offence": "offense",
           "travelling": "traveling", "traveller": "traveler", "jewellers": "jewelers", "mould": "mold",
           "plough": "plow", "pyjamas": "pajamas", "storey": "story", "kerb": "curb", "sceptic": "skeptic",
           "manoeuvre": "maneuver", "paediatric": "pediatric", "orthopaedic": "orthopedic", "anaemia": "anemia",
           "oestrogen": "estrogen", "fibre": "fiber", "calibre": "caliber", "sombre": "somber", "spectre": "specter",
           "colourful": "colorful", "glamour": "glamor", "savour": "savor", "valour": "valor", "vapour": "vapor",
           "rumour": "rumor", "odour": "odor", "armour": "armor", "endeavour": "endeavor", "parlour": "parlor"}

# ---- languages, law and culture ----------------------------------------------------------------------------------
# Romanised obscenities in languages lang_foreign_vulgar (de/es/fr/it/nl/pt) does not cover: Nordic, Russian,
# Turkish, Arabic, Hindi/Urdu, Japanese, Korean, Mandarin pinyin. Whole segments only.
VULGAR_EXTRA = {
    "fitta", "kuk", "fitte", "pikk", "faen", "helvete", "jævla", "javla", "satan", "kurwa", "pizda", "huj", "khuy",
    "blyat", "blyad", "suka", "mudak", "pidor", "yebat", "orospu", "siktir", "amina", "yarrak", "gotveren",
    "sharmouta", "sharmuta", "kos", "zebbi", "zubb", "khara", "chutiya", "chutiye", "bhenchod", "madarchod",
    "behenchod", "gaandu", "gandu", "randi", "lund", "lauda", "bakayaro", "manko", "chinko", "kuso", "shibal",
    "ssibal", "gaesaekki", "byungshin", "jiba", "caonima", "shabi", "niubi", "jiji", "sb", "tmd",
}
CELEBRITIES = set("""
taylorswift beyonce rihanna drake kanyewest kimkardashian kyliejenner kendalljenner selenagomez arianagrande
justinbieber edsheeran billieeilish dualipa ladygaga katyperry brunomars theweeknd postmalone badbunny shakira
jlo jenniferlopez tomcruise bradpitt leonardodicaprio angelinajolie johnnydepp willsmith dwaynejohnson
keanureeves tomhanks morganfreeman scarlettjohansson jenniferaniston oprah oprahwinfrey ellendegeneres
kevinhart zendaya timotheechalamet margotrobbie ryanreynolds ryangosling chrishemsworth chrisevans emmawatson
danielradcliffe lionelmessi cristianoronaldo neymar kylianmbappe lebronjames stephencurry michaeljordan kobebryant
serenawilliams rogerfederer rafaelnadal novakdjokovic tigerwoods tombrady patrickmahomes travisscott elonmusk
jeffbezos billgates markzuckerberg warrenbuffett stevejobs mrbeast pewdiepie kaicenat ishowspeed loganpaul
jakepaul andrewtate joerogan snoopdogg eminem jayz nickiminaj cardib lizzo harrystyles shawnmendes oliviarodrigo
sabrinacarpenter charlixcx doja dojacat sza kendricklamar travisbarker kourtneykardashian khloekardashian
caitlynjenner parishilton britneyspears celinedion adele mileycyrus demilovato nickjonas joejonas
priyankachopra shahrukhkhan salmankhan amitabhbachchan deepikapadukone aliabhatt viratkohli msdhoni
sachintendulkar jackiechan jetli blackpink jennie lisamanoban bts jungkook
""".split())
POLITICIANS = set("""
donaldtrump trump joebiden biden kamalaharris harris barackobama obama hillaryclinton billclinton georgebush
mikepence jdvance vance rondesantis desantis gavinnewsom newsom nikkihaley berniesanders aoc alexandriaocasiocortez
nancypelosi pelosi chuckschumer mitchmcconnell tedcruz marcorubio elizabethwarren petebuttigieg robertkennedy
rfkjr vivekramaswamy tulsigabbard michelleobama vladimirputin putin xijinping zelensky volodymyrzelensky
emmanuelmacron macron borisjohnson rishisunak keirstarmer justintrudeau narendramodi modi rahulgandhi
erdogan netanyahu bolsonaro lula javiermilei milei olafscholz merz giorgiameloni melonie kimjongun
""".split())
POLITICAL_SUFFIXES = {"2028", "2032", "vote", "elect", "forpresident", "president", "campaign", "maga"}
PEJORATIVES = {"sucks", "scam", "scams", "fraud", "complaints", "complaint", "ripoff", "ripoffs", "lawsuit",
               "lawsuits", "boycott", "hate", "exposed", "truth", "victims", "classaction"}
FINANCE_TOKENS = {"bank", "banking", "insurance", "wallet", "account", "accounts", "creditunion", "credit",
                  "paypal", "payment", "payments", "card", "cards", "loan", "loans", "mortgage", "tax", "irs",
                  "crypto", "exchange"}
PHISH_TOKENS = {"login", "signin", "logon", "verify", "verification", "secure", "security", "update", "unlock",
                "recovery", "recover", "support", "helpdesk", "confirm", "validate", "reset", "auth", "access"}
CREDENTIAL_TITLES = {"university", "polytechnic", "accredited", "accreditation", "college"}
PROFESSIONS = {"doctor", "doctors", "nurse", "nurses", "lawyer", "lawyers", "attorney", "cpa", "pharmacist",
               "dentist", "surgeon", "physician", "engineer", "architect", "therapist", "psychologist"}
CREDENTIAL_PAPERS = {"degree", "degrees", "diploma", "diplomas", "licence", "license", "licenses", "certificate",
                     "certificates", "certification", "transcript", "transcripts"}
MILL_WORDS = {"buy", "fast", "online", "fake", "instant", "quick", "cheap", "easy", "get", "order", "novelty"}
EMBLEMS = {"olympic", "olympics", "paralympic", "paralympics", "redcross", "redcrescent", "unicef", "unesco",
           "interpol", "unitednations", "nato"}
CHILD_TERMS = {"teen", "teens", "preteen", "preteens", "schoolgirl", "schoolgirls", "underage", "loli", "lolita",
               "jailbait", "child", "children", "kid", "kids", "minor", "minors", "tween", "tweens", "pedo"}
CHILD_HARD = {"jailbait", "lolicon", "pedo", "pedophile", "childporn", "preteensex", "underagesex", "cp"}
EXTREMIST = {"alqaeda", "alqaida", "hezbollah", "hizbollah", "taliban", "kkk", "kukluxklan", "nazi", "nazis",
             "neonazi", "siegheil", "heilhitler", "1488", "heil88", "whitepower", "isil", "daesh", "hamas",
             "bokoharam", "alshabaab", "jihad", "jihadi"}
SACRED = {"allah", "jesus", "christ", "buddha", "quran", "koran", "bible", "torah", "mecca", "makkah", "ganesh",
          "krishna", "shiva", "vishnu", "muhammad", "mohammed", "prophet", "moses", "yahweh", "jehovah", "vatican",
          "pope", "guru", "sikh", "talmud"}
ALCOHOL_PORK = {"beer", "vodka", "whiskey", "whisky", "wine", "booze", "drunk", "bar", "pub", "pork", "bacon",
                "ham", "pig", "pigs", "casino"}

# Names whose demand comes one season a year
SEASONAL = {"christmas", "xmas", "halloween", "easter", "valentine", "valentines", "thanksgiving", "santa", "ski",
            "skiing", "snowboard", "pool", "pools", "tax", "taxes", "wedding", "weddings", "prom", "summer", "winter",
            "spring", "autumn", "holiday", "holidays", "newyear", "blackfriday", "cybermonday", "graduation"}
