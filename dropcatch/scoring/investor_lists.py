"""Hand-curated lists for the investor parameters (docs/domain-scoring.md, sources S20-S31).

Judgement calls drawn from the research; edit freely. Point values live in investor.py.
"""
from __future__ import annotations

# --------------------------------------------------------------------------- meaning
# WordNet noun classes that name things you can see or hold (concrete) or ideas (abstract).
CONCRETE_LEX = {"artifact", "food", "animal", "plant", "object", "substance", "body", "location", "person"}
PRODUCT_LEX = {"artifact", "food", "animal", "plant", "substance", "object"}
ABSTRACT_LEX = {"attribute", "cognition", "feeling", "state", "relation", "motive", "time", "communication", "act"}

POWER_WORDS = {"titan", "summit", "apex", "empire", "atlas", "prime", "royal", "crown", "vertex", "legend", "elite",
               "alpha", "iron", "steel", "peak", "giant", "pillar", "fortress", "monarch", "noble", "zenith",
               "pinnacle", "sovereign", "majestic", "imperial", "mighty", "bold", "force", "power", "summit", "king",
               "kings", "lion", "eagle", "rock", "granite", "titanium", "victory", "triumph", "valor"}
HIGH_AROUSAL_NEG = {"panic", "rage", "chaos", "crash", "frantic", "scream", "havoc", "riot", "terror", "frenzy",
                    "mayhem", "hysteria", "outrage", "fury", "doom"}

# Words that end commercial names and recur in sold names (head nouns).
CATEGORY_HEADS_TOP = {"hub", "labs", "pay", "ai", "bank", "health", "capital", "group", "home", "homes", "cloud",
                      "data", "tech", "media", "care", "finance", "fund", "insurance", "realty", "law"}
CATEGORY_HEADS = CATEGORY_HEADS_TOP | {"lab", "works", "studio", "studios", "foods", "store", "shop", "market",
                                       "systems", "solutions", "partners", "ventures", "network", "clinic", "academy",
                                       "school", "travel", "tours", "energy", "power", "motors", "auto", "loans",
                                       "credit", "wealth", "invest", "trade", "games", "app", "apps", "bio", "med",
                                       "pharma", "legal", "dental", "pets", "kitchen", "garden", "fit", "life"}

# Afternic / Atom sold-keyword charts (S20): in all 12 monthly top-20 lists, and other recurring roots.
PROVEN_ROOTS_ALWAYS = {"home", "group", "bet", "ai"}
PROVEN_ROOTS = {"health", "fund", "one", "hub", "agent", "the", "my", "pay", "capital", "solar", "car", "cars",
                "shop", "law", "data", "tech", "cloud", "go", "life", "smart", "global", "box", "lab", "labs",
                "bio", "energy", "money", "crypto", "game", "games", "studio", "media", "food", "travel", "art",
                "design", "auto", "loan", "loans", "real", "estate", "invest", "trade", "market", "credit"}

AGENTIC = {"agent", "agents", "agentic", "copilot", "copilots", "workflow", "workflows", "mcp", "llm", "llms",
           "inference", "autonomous", "orchestrate", "orchestration", "rag", "vector", "embedding", "embeddings",
           "prompt", "prompts", "finetune", "multimodal", "reasoning", "assistant", "assistants"}
VOLATILE_ROOTS = {"bet", "crypto", "nft", "meta", "web3", "dao", "token", "tokens", "defi", "coin", "coins",
                  "blockchain", "metaverse", "doge", "memecoin", "staking", "mint", "minting"}
AD_RESTRICTED = {"pharma", "pharmacy", "casino", "casinos", "loans", "loan", "payday", "crypto", "cbd", "hemp",
                 "supplements", "supplement", "vape", "vapes", "kratom", "rehab", "bail", "bailbonds", "dating",
                 "pills", "rx", "weightloss", "diet", "keto", "debt", "credit", "bitcoin", "forex", "betting"}

# Cost per lead tiers for local services (S21): A expensive leads, B mid, C cheap.
LEAD_A = {"roofing", "roofer", "roofers", "solar", "injury", "lawyer", "lawyers", "attorney", "attorneys",
          "mesothelioma", "dui", "mortgage", "mortgages", "hvac", "foundation", "basement", "waterproofing",
          "insulation", "siding", "windows", "remodel", "remodeling", "bankruptcy", "divorce", "rehab"}
LEAD_B = {"plumbing", "plumber", "plumbers", "pest", "electrician", "electricians", "dentist", "dentists",
          "dental", "implants", "movers", "moving", "locksmith", "locksmiths", "garage", "fencing", "flooring",
          "gutters", "concrete", "paving", "pool", "pools", "chiropractor", "orthodontist", "towing", "septic"}
LEAD_C = {"cleaning", "cleaners", "maid", "maids", "lawn", "landscaping", "handyman", "painting", "painters",
          "painter", "tree", "trees", "junk", "carpet", "carpets", "windowcleaning", "pressure", "washing",
          "detailing", "tutoring", "tutor", "dogwalking", "grooming"}
SERVICE_WORDS = LEAD_A | LEAD_B | LEAD_C | {"repair", "service", "services", "contractor", "contractors",
                                           "installation", "install", "removal", "restoration", "inspection"}
EMERGENCY = {"emergency", "urgent", "sameday", "lockout", "rapid", "nightly", "allnight", "anytime"}
LEADGEN_INTENT = {"quotes", "quote", "estimate", "estimates", "cost", "costs", "nearme", "prices", "price",
                  "rates", "compare", "pros", "experts", "near"}
PORTAL_WORDS = {"portal", "compare", "comparison", "finder", "directory", "deals", "reviews", "guide", "guides",
                "list", "listings", "search", "match", "locator", "network", "index"}
HIGH_TICKET = {"mortgage", "mortgages", "insurance", "yacht", "yachts", "jet", "jets", "implants", "realty",
               "wealth", "luxury", "villa", "villas", "diamond", "diamonds", "watches", "condos", "estate",
               "estates", "aviation", "surgery", "cosmetic", "annuity", "annuities", "lawyer", "attorney",
               "boats", "rv", "solar", "homes", "mansion", "mansions", "gold", "jewelry", "rolex", "ferrari"}
B2B = {"switchgear", "valves", "valve", "forklift", "forklifts", "freight", "pumps", "bearings", "hydraulics",
       "logistics", "cnc", "machining", "fasteners", "welding", "pallets", "packaging", "conveyor", "conveyors",
       "compressors", "industrial", "manufacturing", "wholesale", "supply", "supplies", "parts", "equipment",
       "tools", "steel", "plastics", "chemicals", "sensors", "robotics", "warehouse", "shipping", "cargo",
       "fleet", "trucking", "printing", "labels", "signs", "uniforms", "staffing", "payroll", "procurement"}
WELLNESS = {"health", "wellness", "calm", "therapy", "sleep", "mindful", "mindfulness", "fit", "fitness", "yoga",
            "vital", "care", "clinic", "heal", "healing", "nutrition", "meditation", "spa", "relax", "zen",
            "balance", "breathe", "vitality", "glow", "pure", "natural"}
FAMILY = {"kids", "kid", "baby", "babies", "family", "toys", "toy", "learn", "mom", "moms", "parenting", "tots",
          "toddler", "toddlers", "nursery", "playground", "children", "child"}
ECO = {"eco", "green", "carbon", "clean", "renew", "renewable", "recycle", "recycling", "sustainable", "organic",
       "zero", "earth", "planet", "climate", "solar", "wind", "electric", "ev"}
EVENTS = {"worldcup", "olympics", "olympic", "election", "elections", "superbowl", "euro", "expo", "worldexpo",
          "paralympics", "commonwealth", "midterms", "census", "jubilee", "coronation"}
REG_OPENING = {"sportsbook", "sportsbooks", "psilocybin", "telehealth", "stablecoin", "stablecoins", "cannabis",
               "dispensary", "dispensaries", "hemp", "psychedelic", "psychedelics", "ketamine", "telemedicine",
               "ebike", "ebikes", "evcharging", "drone", "drones", "esports"}

# --------------------------------------------------------------------------- sound
SMALL_FAST = {"ai_tech", "finance", "marketing", "media", "fashion_beauty", "wellness", "family_kids", "travel"}
BIG_STRONG = {"auto", "realestate", "energy", "security", "business", "insurance", "legal", "home_services",
              "outdoors", "gaming"}

# --------------------------------------------------------------------------- structure
DATED_SUFFIXES = ("ify", "ly", "ster", "zilla", "licious", "tastic", "topia")
DATED_PREFIXES = ("e", "i", "x")
COMMAND_PREFIXES = {"get", "try", "use", "join", "go", "hey", "meet", "hello"}
FILLER_EXTRA = {"global", "central", "world", "zone", "spot", "place", "point", "247", "planet", "nation",
                "universe", "land", "city", "depot", "mart", "express", "direct", "now", "today", "online", "web",
                "net", "site", "hq"}
LATIN_ROOTS = ("bio", "terra", "lux", "nova", "opti", "vita", "aqua", "sol", "astra", "neo", "omni", "max", "gen",
               "vera", "prima", "viva", "verde", "nexa", "axi", "aero", "geo", "helio", "lumen", "lumi", "magna",
               "medi", "nano", "orbi", "pax", "quant", "sana", "spectra", "tera", "ultra", "veri", "vox", "zeta",
               "aura", "cura", "fide", "logi", "mira", "nimbus", "opus", "pura", "sapien", "theo", "uni", "via")
CLIPS = {"auto", "info", "promo", "pharm", "bio", "tech", "fab", "pro", "demo", "vet", "med", "photo", "memo",
         "limo", "condo", "deli", "gym", "lab", "math", "app", "ad", "ads", "rep", "spec", "sci", "eco", "fin",
         "gov", "ed", "edu", "hydro", "electro", "aqua", "agro", "agri", "pharma", "neuro", "cardio", "derm"}
NUMERAL_SUFFIXES = ("iii", "ii", "iv", "vi", "vii", "viii", "corp", "intl", "mgmt", "svc", "svcs", "grp", "inc",
                    "llc", "ltd", "2nd", "3rd", "1st")

# --------------------------------------------------------------------------- languages
# Every legal Mandarin pinyin syllable (without tones).
PINYIN = set("""a ai an ang ao ba bai ban bang bao bei ben beng bi bian biao bie bin bing bo bu ca cai can cang cao
ce cen ceng cha chai chan chang chao che chen cheng chi chong chou chu chua chuai chuan chuang chui chun chuo ci
cong cou cu cuan cui cun cuo da dai dan dang dao de dei den deng di dia dian diao die ding diu dong dou du duan
dui dun duo e ei en eng er fa fan fang fei fen feng fo fou fu ga gai gan gang gao ge gei gen geng gong gou gu
gua guai guan guang gui gun guo ha hai han hang hao he hei hen heng hong hou hu hua huai huan huang hui hun huo
ji jia jian jiang jiao jie jin jing jiong jiu ju juan jue jun ka kai kan kang kao ke kei ken keng kong kou ku
kua kuai kuan kuang kui kun kuo la lai lan lang lao le lei leng li lia lian liang liao lie lin ling liu lo long
lou lu luan lun luo lv lve ma mai man mang mao me mei men meng mi mian miao mie min ming miu mo mou mu na nai
nan nang nao ne nei nen neng ni nian niang niao nie nin ning niu nong nou nu nuan nuo nv nve o ou pa pai pan
pang pao pei pen peng pi pian piao pie pin ping po pou pu qi qia qian qiang qiao qie qin qing qiong qiu qu quan
que qun ran rang rao re ren reng ri rong rou ru rua ruan rui run ruo sa sai san sang sao se sen seng sha shai
shan shang shao she shei shen sheng shi shou shu shua shuai shuan shuang shui shun shuo si song sou su suan
sui sun suo ta tai tan tang tao te teng ti tian tiao tie ting tong tou tu tuan tui tun tuo wa wai wan wang wei
wen weng wo wu xi xia xian xiang xiao xie xin xing xiong xiu xu xuan xue xun ya yan yang yao ye yi yin ying yo
yong you yu yuan yue yun za zai zan zang zao ze zei zen zeng zha zhai zhan zhang zhao zhe zhei zhen zheng zhi
zhong zhou zhu zhua zhuai zhuan zhuang zhui zhun zhuo zi zong zou zu zuan zui zun zuo""".split())
PINYIN_LUCKY = {"fa", "fu", "cai", "xi", "an", "le", "jin", "long", "bao", "shun", "ji", "xing", "fu", "hao", "ai",
                "mei", "tian", "wang", "yi", "hua", "da", "le", "kang"}
CN_LUCKY_SEQ = ("168", "518", "520", "1314", "888", "666", "999", "668", "588", "818")
CN_UNLUCKY_SEQ = ("14", "74", "4444", "250")

EURO_COMMERCIAL = {"ferienhaus", "ferienwohnung", "versicherung", "versicherungen", "immobilien", "reisen",
                   "kredit", "kredite", "autohaus", "anwalt", "rechtsanwalt", "zahnarzt", "handwerker", "umzug",
                   "jobs", "stellen", "wohnung", "wohnungen", "hotel", "hotels", "urlaub", "gesundheit", "apotheke",
                   "assurance", "voyage", "voyages", "immobilier", "credit", "avocat", "location", "maison",
                   "emploi", "sante", "pharmacie", "banque", "voiture", "voitures", "seguros", "seguro", "viagem",
                   "viagens", "imoveis", "casa", "casas", "credito", "advogado", "saude", "farmacia", "emprego",
                   "carro", "carros", "assicurazioni", "viaggi", "immobiliare", "avvocato", "lavoro", "salute",
                   "auto", "verzekering", "verzekeringen", "reizen", "makelaar", "advocaat", "vacatures", "woning",
                   "huis", "zorg", "lening", "hypotheek", "tandarts", "vakantie", "korting", "aanbieding"}

# --------------------------------------------------------------------------- risk and policy
BRAND_COMMERCE = {"login", "signin", "shop", "pay", "official", "wallet", "verify", "support", "account",
                  "secure", "help", "billing", "refund", "store", "app", "download", "update", "recovery"}
AUTHORITY_WORDS = {"gov", "government", "police", "passport", "ministry", "embassy", "official", "federal",
                   "sheriff", "interpol", "courts", "court", "customs", "treasury", "statedept", "senate",
                   "congress", "parliament", "consulate", "immigration"}
AUTHORITY_ACRONYMS = {"irs", "fbi", "cia", "dmv", "ssa", "uscis", "nhs", "hmrc", "dhs", "fema", "usps", "cdc",
                      "fda", "sec", "ftc", "nsa", "ice", "atf", "dea", "doj", "hud"}
CRYPTO_SCAM = {"airdrop", "airdrops", "doubler", "giveaway", "giveaways", "walletconnect", "recover", "recovery",
               "claim", "claims", "unlock", "validate", "rectify", "sync", "dapp", "dapps", "bonus", "free"}
CRYPTO_CONTEXT = {"crypto", "wallet", "coin", "coins", "token", "tokens", "bitcoin", "btc", "eth", "ethereum",
                  "usdt", "nft", "defi", "binance", "coinbase", "metamask", "trust", "ledger", "exchange"}
HIGH_ABUSE_TLDS = {"top", "xyz", "cn", "shop", "online", "site", "live", "icu", "cyou", "buzz", "sbs", "cfd",
                   "bond", "click", "rest", "quest", "monster", "lol", "beauty", "hair", "skin", "makeup", "autos",
                   "boats", "homes", "motorcycles", "yachts", "mom", "pics", "zip", "mov", "tk", "ml", "ga", "cf", "gq"}
SANCTIONED = {"crimea", "donetsk", "luhansk", "sevastopol", "northkorea", "pyongyang", "dprk", "iran", "tehran",
              "syria", "damascus", "cuba", "havana", "belarus", "minsk", "zaporizhzhia", "kherson"}
GEO_INDICATIONS = {"champagne", "cognac", "feta", "parmigiano", "parmesan", "roquefort", "scotch", "tequila",
                   "mezcal", "prosecco", "bordeaux", "burgundy", "rioja", "chianti", "darjeeling", "gorgonzola",
                   "camembert", "kobe", "basmati", "grappa", "ouzo", "porto", "sherry", "armagnac", "calvados",
                   "chablis", "beaujolais", "manchego", "gruyere", "asiago", "pecorino", "prosciutto", "kalamata"}
MEDICAL_CLAIMS = {"noprescription", "withoutprescription", "cure", "cures", "miracle", "guaranteed",
                  "nodoctor", "rxfree", "cheapviagra", "cheapcialis", "cancercure"}
FIREARMS = {"guns", "gun", "firearms", "firearm", "ammo", "ammunition", "rifle", "rifles", "pistol", "pistols",
            "ar15", "silencer", "suppressor", "suppressors"}
PROHIBITED_GAMBLING_PLACES = {"usa", "us", "texas", "california", "china", "india", "utah", "hawaii", "turkey",
                              "singapore", "uae", "dubai", "indonesia", "vietnam"}
# Extensions whose registries have raised prices or face policy uncertainty (S31).
REGISTRY_PRICE_RISK = {"io": (-3, ".io's future is tied to the Chagos sovereignty deal"),
                       "xyz": (-2, ".xyz raised its price in 2025 and has no price cap"),
                       "top": (-1, "uncapped new extension"), "online": (-2, "uncapped new extension with past hikes"),
                       "site": (-2, "uncapped new extension with past hikes"),
                       "store": (-2, "uncapped new extension with past hikes"),
                       "tech": (-2, "uncapped new extension with past hikes"),
                       "vip": (-1, "uncapped new extension"), "shop": (-1, "uncapped new extension"),
                       "app": (-1, "uncapped new extension"), "dev": (-1, "uncapped new extension")}
LOW_RETENTION_TLDS = {"xyz", "online", "top", "site", "store", "shop", "vip", "icu", "buzz", "cyou", "sbs", "cfd",
                      "bond", "click", "work", "live", "club", "fun", "space", "website", "tech", "life", "world",
                      "today", "store", "info"}
LEGACY_TLDS = {"com", "net", "org", "info", "biz", "edu", "gov"}

# --------------------------------------------------------------------------- registry and DNS
INVESTOR_REGISTRARS = ("dynadot", "namesilo", "epik", "namecheap", "porkbun", "dropcatch", "snapnames",
                       "namejet", "pheenix", "sav.com", "spaceship", "gname", "west263", "22net")
CORPORATE_REGISTRARS = ("markmonitor", "csc corporate", "cscdbs", "com laude", "safenames", "brandsight",
                        "corporation service company", "nom-iq", "lexsynergy", "ebrand")
HOSTING_NS = ("cloudflare", "awsdns", "azure-dns", "googledomains", "google.com", "shopify", "wixdns", "wix.com",
              "squarespace", "vercel", "netlify", "digitalocean", "linode", "hetzner", "ovh", "bluehost",
              "hostgator", "siteground", "dreamhost", "domaincontrol")  # domaincontrol = GoDaddy hosting/DNS
EXPIRY_PARKING_NS = ("expired", "pendingrenewaldeletion", "afternic", "parking", "sedo", "bodis", "dan.com")

# --------------------------------------------------------------------------- liquid .com floors (S26, estimates)
# Wholesale floor (USD) by pattern: roughly what investors pay each other. LLLL, premium LLLL and CVCV follow the
# 2025-26 figures in S26 (CVCV at ~20% of its $7.5k+ retail); NNNN is set well below the ~$10k claim found there,
# which could not be dated; LLL, NNN and NNNNN are our own estimates. Edit them to match current market data.
COM_FLOORS = {"NNN": 3000, "LLL": 2000, "NNNN": 2000, "CVCV": 1500, "LLLL_chips": 250, "LLLL": 100, "NNNNN": 60}
