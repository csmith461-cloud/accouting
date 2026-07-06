"""Keyword-based transaction categorization.

Rules are case-insensitive substring matches against the transaction
description. User-defined rules (stored in the DB) always win over the
built-in defaults below.
"""

import re

CATEGORIES = [
    "Income",
    "Groceries",
    "Dining",
    "Coffee",
    "Shopping",
    "Transport",
    "Auto & Gas",
    "Travel",
    "Bills & Utilities",
    "Subscriptions",
    "Entertainment",
    "Health",
    "Fitness",
    "Insurance",
    "Housing",
    "Home",
    "Personal Care",
    "Pets",
    "Kids",
    "Education",
    "Gifts & Donations",
    "Fees & Interest",
    "Taxes",
    "Cash & ATM",
    "Transfers",
    "Credit Card Payment",
    "Uncategorized",
]

# (keyword, category) — checked in order, first match wins.
DEFAULT_RULES = [
    # Disambiguations that must run before broader keywords below
    ("T-MOBILE", "Bills & Utilities"),          # before "MOBIL" (gas)
    ("PAYMENT - THANK YOU", "Credit Card Payment"),  # Amex payment credit
    # Income
    ("PAYROLL", "Income"), ("DIRECT DEP", "Income"), ("DIRECTDEP", "Income"),
    ("SALARY", "Income"), ("PAYCHECK", "Income"), ("TAX REF", "Income"),
    ("IRS TREAS", "Income"), ("INTEREST PAID", "Income"), ("INTEREST PAYMENT", "Income"),
    # Transfers / CC payments
    ("ZELLE", "Transfers"), ("VENMO", "Transfers"), ("PAYPAL TRANSFER", "Transfers"),
    ("ONLINE TRANSFER", "Transfers"), ("WIRE TRANSFER", "Transfers"),
    ("CHASE CREDIT CRD", "Credit Card Payment"), ("CREDIT CARD PMT", "Credit Card Payment"),
    ("AUTOPAY PAYMENT", "Credit Card Payment"), ("CARDMEMBER SERV", "Credit Card Payment"),
    ("PAYMENT THANK YOU", "Credit Card Payment"), ("AMEX EPAYMENT", "Credit Card Payment"),
    ("CAPITAL ONE PMT", "Credit Card Payment"), ("DISCOVER PAYMENT", "Credit Card Payment"),
    # Cash
    ("ATM WITHDRAW", "Cash & ATM"), ("ATM CASH", "Cash & ATM"), ("CASH WITHDRAW", "Cash & ATM"),
    # Groceries
    ("WHOLE FOODS", "Groceries"), ("TRADER JOE", "Groceries"), ("SAFEWAY", "Groceries"),
    ("KROGER", "Groceries"), ("ALDI", "Groceries"), ("PUBLIX", "Groceries"),
    ("WEGMANS", "Groceries"), ("H-E-B", "Groceries"), ("HEB ", "Groceries"),
    ("ALBERTSONS", "Groceries"), ("FOOD LION", "Groceries"), ("GIANT ", "Groceries"),
    ("SPROUTS", "Groceries"), ("MEIJER", "Groceries"), ("WINCO", "Groceries"),
    ("GROCERY", "Groceries"), ("MARKET BASKET", "Groceries"), ("STOP & SHOP", "Groceries"),
    ("INSTACART", "Groceries"), ("COSTCO WHSE", "Groceries"), ("SAMS CLUB", "Groceries"),
    # Coffee
    ("STARBUCKS", "Coffee"), ("DUNKIN", "Coffee"), ("PEET", "Coffee"),
    ("DUTCH BROS", "Coffee"), ("COFFEE", "Coffee"), ("CAFFE", "Coffee"),
    # Dining
    ("MCDONALD", "Dining"), ("CHIPOTLE", "Dining"), ("CHICK-FIL-A", "Dining"),
    ("TACO BELL", "Dining"), ("WENDY", "Dining"), ("BURGER", "Dining"),
    ("PIZZA", "Dining"), ("DOMINO", "Dining"), ("PANERA", "Dining"),
    ("SUBWAY", "Dining"), ("KFC", "Dining"), ("POPEYES", "Dining"),
    ("DOORDASH", "Dining"), ("GRUBHUB", "Dining"), ("UBER EATS", "Dining"),
    ("UBEREATS", "Dining"), ("POSTMATES", "Dining"), ("SEAMLESS", "Dining"),
    ("RESTAURANT", "Dining"), ("GRILL", "Dining"), ("SUSHI", "Dining"),
    ("SHAKE SHACK", "Dining"), ("RAMEN", "Dining"), ("FIVE GUYS", "Dining"),
    ("IN-N-OUT", "Dining"), ("NOODLE", "Dining"), ("THAI ", "Dining"),
    ("PHO ", "Dining"), ("BISTRO", "Dining"), ("KITCHEN", "Dining"),
    ("STEAKHOUSE", "Dining"), ("BBQ", "Dining"), ("WINGSTOP", "Dining"),
    ("OLIVE GARDEN", "Dining"), ("CHEESECAKE FACTORY", "Dining"),
    ("APPLEBEE", "Dining"), ("IHOP", "Dining"), ("DENNY'S", "Dining"),
    ("JERSEY MIKE", "Dining"), ("JIMMY JOHN", "Dining"), ("RAISING CANE", "Dining"),
    ("TAQUERIA", "Dining"), ("DINER", "Dining"), ("BAKERY", "Dining"),
    ("BREWING", "Dining"), ("BAR & ", "Dining"), ("CANTINA", "Dining"),
    # Transport
    ("UBER", "Transport"), ("LYFT", "Transport"), ("MTA ", "Transport"),
    ("TRANSIT", "Transport"), ("METRO", "Transport"), ("PARKING", "Transport"),
    ("TOLL", "Transport"), ("AMTRAK", "Transport"), ("BIRD APP", "Transport"), ("LIME", "Transport"),
    # Auto & Gas
    ("SHELL", "Auto & Gas"), ("CHEVRON", "Auto & Gas"), ("EXXON", "Auto & Gas"),
    ("MOBIL", "Auto & Gas"), ("BP#", "Auto & Gas"), ("BP ", "Auto & Gas"),
    ("VALERO", "Auto & Gas"), ("SUNOCO", "Auto & Gas"), ("MARATHON", "Auto & Gas"),
    ("CIRCLE K", "Auto & Gas"), ("76 -", "Auto & Gas"), ("ARCO", "Auto & Gas"),
    ("SPEEDWAY", "Auto & Gas"), ("WAWA", "Auto & Gas"), ("QUIKTRIP", "Auto & Gas"),
    ("AUTOZONE", "Auto & Gas"), ("JIFFY LUBE", "Auto & Gas"), ("O'REILLY", "Auto & Gas"),
    ("CAR WASH", "Auto & Gas"), ("DMV", "Auto & Gas"), ("TESLA SUPERCHARGER", "Auto & Gas"),
    # Travel
    ("AIRLINE", "Travel"), ("AIRLINES", "Travel"), ("DELTA AIR", "Travel"),
    ("UNITED AIR", "Travel"), ("SOUTHWEST", "Travel"), ("AMERICAN AIR", "Travel"),
    ("JETBLUE", "Travel"), ("ALASKA AIR", "Travel"), ("EXPEDIA", "Travel"),
    ("AIRBNB", "Travel"), ("VRBO", "Travel"), ("MARRIOTT", "Travel"),
    ("HILTON", "Travel"), ("HYATT", "Travel"), ("HOTEL", "Travel"),
    ("BOOKING.COM", "Travel"), ("HERTZ", "Travel"), ("ENTERPRISE RENT", "Travel"), ("AVIS", "Travel"),
    # Bills & Utilities
    ("COMCAST", "Bills & Utilities"), ("XFINITY", "Bills & Utilities"),
    ("VERIZON", "Bills & Utilities"), ("T-MOBILE", "Bills & Utilities"),
    ("AT&T", "Bills & Utilities"), ("SPECTRUM", "Bills & Utilities"),
    ("COX COMM", "Bills & Utilities"), ("CENTURYLINK", "Bills & Utilities"),
    ("ELECTRIC", "Bills & Utilities"), ("POWER & LIGHT", "Bills & Utilities"),
    ("PG&E", "Bills & Utilities"), ("PGANDE", "Bills & Utilities"),
    ("CON EDISON", "Bills & Utilities"), ("CONED", "Bills & Utilities"),
    ("DUKE ENERGY", "Bills & Utilities"), ("NATIONAL GRID", "Bills & Utilities"),
    ("WATER BILL", "Bills & Utilities"), ("UTILITY", "Bills & Utilities"),
    ("UTILITIES", "Bills & Utilities"), ("WASTE MGMT", "Bills & Utilities"),
    ("WASTE MANAGEMENT", "Bills & Utilities"), ("GAS COMPANY", "Bills & Utilities"),
    # Subscriptions
    ("NETFLIX", "Subscriptions"), ("SPOTIFY", "Subscriptions"), ("HULU", "Subscriptions"),
    ("DISNEY PLUS", "Subscriptions"), ("DISNEYPLUS", "Subscriptions"),
    ("HBO", "Subscriptions"), ("MAX.COM", "Subscriptions"), ("PARAMOUNT", "Subscriptions"),
    ("PEACOCK", "Subscriptions"), ("APPLE.COM/BILL", "Subscriptions"),
    ("APPLE MUSIC", "Subscriptions"), ("ICLOUD", "Subscriptions"),
    ("AMAZON PRIME", "Subscriptions"), ("PRIME VIDEO", "Subscriptions"),
    ("YOUTUBE PREMIUM", "Subscriptions"), ("YOUTUBETV", "Subscriptions"),
    ("YOUTUBE TV", "Subscriptions"), ("AUDIBLE", "Subscriptions"),
    ("KINDLE", "Subscriptions"), ("DROPBOX", "Subscriptions"),
    ("GOOGLE STORAGE", "Subscriptions"), ("GOOGLE ONE", "Subscriptions"),
    ("ADOBE", "Subscriptions"), ("MICROSOFT 365", "Subscriptions"),
    ("CHATGPT", "Subscriptions"), ("OPENAI", "Subscriptions"), ("CLAUDE.AI", "Subscriptions"),
    ("ANTHROPIC", "Subscriptions"), ("PATREON", "Subscriptions"), ("SUBSTACK", "Subscriptions"),
    ("NYTIMES", "Subscriptions"), ("WSJ", "Subscriptions"), ("WASH POST", "Subscriptions"),
    # Entertainment
    ("AMC ", "Entertainment"), ("CINEMARK", "Entertainment"), ("REGAL", "Entertainment"),
    ("TICKETMASTER", "Entertainment"), ("STUBHUB", "Entertainment"),
    ("STEAM GAMES", "Entertainment"), ("STEAMGAMES", "Entertainment"),
    ("PLAYSTATION", "Entertainment"), ("NINTENDO", "Entertainment"),
    ("XBOX", "Entertainment"), ("TWITCH", "Entertainment"), ("EVENTBRITE", "Entertainment"),
    ("MUSEUM", "Entertainment"), ("BOWLING", "Entertainment"), ("GOLF", "Entertainment"),
    # Health
    ("PHARMACY", "Health"), ("CVS", "Health"), ("WALGREENS", "Health"),
    ("RITE AID", "Health"), ("DENTAL", "Health"), ("DENTIST", "Health"),
    ("MEDICAL", "Health"), ("CLINIC", "Health"), ("HOSPITAL", "Health"),
    ("URGENT CARE", "Health"), ("OPTOMETR", "Health"), ("VISION", "Health"),
    ("LABCORP", "Health"), ("QUEST DIAG", "Health"),
    # Fitness
    ("PLANET FITNESS", "Fitness"), ("LA FITNESS", "Fitness"), ("EQUINOX", "Fitness"),
    ("24 HOUR FITNESS", "Fitness"), ("CRUNCH", "Fitness"), ("YMCA", "Fitness"),
    ("GYM", "Fitness"), ("PELOTON", "Fitness"), ("CLASSPASS", "Fitness"),
    ("ORANGETHEORY", "Fitness"), ("CROSSFIT", "Fitness"), ("YOGA", "Fitness"),
    ("STRAVA", "Fitness"),
    # Insurance
    ("GEICO", "Insurance"), ("PROGRESSIVE", "Insurance"), ("STATE FARM", "Insurance"),
    ("ALLSTATE", "Insurance"), ("USAA INSURANCE", "Insurance"), ("LIBERTY MUT", "Insurance"),
    ("FARMERS INS", "Insurance"), ("INSURANCE", "Insurance"), ("AETNA", "Insurance"),
    ("CIGNA", "Insurance"), ("BLUE CROSS", "Insurance"), ("BLUE SHIELD", "Insurance"),
    ("KAISER", "Insurance"), ("METLIFE", "Insurance"),
    # Housing
    ("MORTGAGE", "Housing"), ("RENT PAYMENT", "Housing"), ("PROPERTY MGMT", "Housing"),
    ("APARTMENT", "Housing"), ("HOA ", "Housing"), ("LANDLORD", "Housing"),
    # Home
    ("HOME DEPOT", "Home"), ("LOWE'S", "Home"), ("LOWES", "Home"),
    ("ACE HARDWARE", "Home"), ("IKEA", "Home"), ("WAYFAIR", "Home"),
    ("BED BATH", "Home"), ("POTTERY BARN", "Home"), ("CRATE & BARREL", "Home"),
    # Shopping
    ("AMAZON", "Shopping"), ("AMZN", "Shopping"), ("TARGET", "Shopping"),
    ("WALMART", "Shopping"), ("WAL-MART", "Shopping"), ("COSTCO", "Shopping"),
    ("BEST BUY", "Shopping"), ("EBAY", "Shopping"), ("ETSY", "Shopping"),
    ("MACY", "Shopping"), ("NORDSTROM", "Shopping"), ("KOHL", "Shopping"),
    ("TJ MAXX", "Shopping"), ("TJMAXX", "Shopping"), ("MARSHALLS", "Shopping"),
    ("ROSS ", "Shopping"), ("OLD NAVY", "Shopping"), ("GAP ", "Shopping"),
    ("H&M", "Shopping"), ("ZARA", "Shopping"), ("UNIQLO", "Shopping"),
    ("NIKE", "Shopping"), ("ADIDAS", "Shopping"), ("LULULEMON", "Shopping"),
    ("REI ", "Shopping"), ("DICK'S SPORTING", "Shopping"), ("SEPHORA", "Shopping"),
    ("ULTA", "Shopping"), ("DOLLAR TREE", "Shopping"), ("DOLLAR GENERAL", "Shopping"),
    ("FIVE BELOW", "Shopping"), ("TEMU", "Shopping"), ("SHEIN", "Shopping"),
    ("APPLE STORE", "Shopping"), ("BARNES & NOBLE", "Shopping"),
    # Personal care
    ("SALON", "Personal Care"), ("BARBER", "Personal Care"), ("NAILS", "Personal Care"),
    ("SPA ", "Personal Care"), ("HAIRCUT", "Personal Care"), ("GREAT CLIPS", "Personal Care"),
    # Pets
    ("PETCO", "Pets"), ("PETSMART", "Pets"), ("CHEWY", "Pets"),
    ("VETERINAR", "Pets"), ("VET CLINIC", "Pets"), ("ANIMAL HOSPITAL", "Pets"),
    ("ROVER.COM", "Pets"), ("WAG!", "Pets"),
    # Kids
    ("DAYCARE", "Kids"), ("CHILDCARE", "Kids"), ("PRESCHOOL", "Kids"),
    ("TOYS R US", "Kids"), ("BABIES R US", "Kids"), ("CARTERS", "Kids"),
    # Education
    ("TUITION", "Education"), ("UNIVERSITY", "Education"), ("COLLEGE", "Education"),
    ("UDEMY", "Education"), ("COURSERA", "Education"), ("SKILLSHARE", "Education"),
    ("DUOLINGO", "Education"), ("STUDENT LN", "Education"), ("STUDENT LOAN", "Education"),
    ("NAVIENT", "Education"), ("NELNET", "Education"), ("MOHELA", "Education"),
    # Gifts & Donations
    ("GOFUNDME", "Gifts & Donations"), ("DONATION", "Gifts & Donations"),
    ("RED CROSS", "Gifts & Donations"), ("CHARITY", "Gifts & Donations"),
    ("CHURCH", "Gifts & Donations"), ("TITHE", "Gifts & Donations"),
    # Fees & Interest
    ("OVERDRAFT", "Fees & Interest"), ("SERVICE FEE", "Fees & Interest"),
    ("MONTHLY FEE", "Fees & Interest"), ("MAINTENANCE FEE", "Fees & Interest"),
    ("LATE FEE", "Fees & Interest"), ("INTEREST CHARGE", "Fees & Interest"),
    ("FOREIGN TRANS", "Fees & Interest"), ("ANNUAL FEE", "Fees & Interest"),
    ("FINANCE CHARGE", "Fees & Interest"),
    # Taxes
    ("IRS USATAXPYMT", "Taxes"), ("TAX PAYMENT", "Taxes"), ("FRANCHISE TAX", "Taxes"),
    ("TURBOTAX", "Taxes"), ("H&R BLOCK", "Taxes"),
]

# Junk prefixes/tokens banks prepend to merchant names.
_PREFIX_RE = re.compile(
    r"^(SQ \*|SQ\*|TST\*|TST\* |PAYPAL \*|PP\*|PY \*|GOOGLE \*|GOOG \*|APL\* |"
    r"AMZN MKTP |POS |DEBIT CARD PURCHASE |CHECKCARD |PURCHASE AUTHORIZED ON |"
    r"RECURRING PAYMENT AUTHORIZED ON |WEB AUTHORIZED PMT |ACH DEBIT |ACH CREDIT )",
    re.IGNORECASE,
)
_DATE_TOKEN_RE = re.compile(r"\b\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?\b")
_LONG_NUM_RE = re.compile(r"[#*]?\d{4,}")
_CARD_TAIL_RE = re.compile(r"\b(CARD|XXXX|X{2,})\s*\d*\b.*$", re.IGNORECASE)
_MULTISPACE_RE = re.compile(r"\s{2,}")


def normalize_merchant(description):
    """Collapse a raw bank description into a stable merchant name."""
    s = description.strip().upper()
    s = _PREFIX_RE.sub("", s)
    s = _DATE_TOKEN_RE.sub("", s)
    s = _CARD_TAIL_RE.sub("", s)
    s = _LONG_NUM_RE.sub("", s)
    s = s.replace("*", " ").replace("#", " ")
    s = _MULTISPACE_RE.sub(" ", s).strip(" -.,")
    return s or description.strip().upper()


def categorize(description, user_rules=None, amount=None):
    """Return a category for a description. user_rules: list of (pattern, category)."""
    desc = description.upper()
    for pattern, category in (user_rules or []):
        if pattern.upper() in desc:
            return category
    for pattern, category in DEFAULT_RULES:
        if pattern in desc:
            return category
    # Large unmatched credits are probably income.
    if amount is not None and amount > 500:
        return "Income"
    return "Uncategorized"
