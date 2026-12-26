import re
from utils.logger import setup_logger

logger = setup_logger(__name__)


MAKES = [
    "Acura",
    "Alfa Romeo",
    "Aston Martin",
    "Audi",
    "Bentley",
    "BMW",
    "Buick",
    "Cadillac",
    "Chevrolet",
    "Chrysler",
    "Citroën",
    "Dacia",
    "Daewoo",
    "Daihatsu",
    "Dodge",
    "Ferrari",
    "Fiat",
    "Ford",
    "Genesis",
    "GMC",
    "Honda",
    "Hyundai",
    "Infiniti",
    "Isuzu",
    "Jaguar",
    "Jeep",
    "Kia",
    "Lamborghini",
    "Lancia",
    "Land Rover",
    "Lexus",
    "Lincoln",
    "Lotus",
    "Maserati",
    "Mazda",
    "McLaren",
    "Mercedes-Benz",
    "MINI",
    "Mitsubishi",
    "Nissan",
    "Pagani",
    "Peugeot",
    "Porsche",
    "Ram",
    "Renault",
    "Rolls-Royce",
    "Saab",
    "SEAT",
    "Skoda",
    "Smart",
    "SsangYong",
    "Subaru",
    "Suzuki",
    "Tesla",
    "Toyota",
    "Volkswagen",
    "Volvo",
    "Hummer",
    "Bugatti",
    "Koenigsegg",
    "Rivian",
    "Lucid",
    "Fisker",
    "Polestar",
    "Proton",
    "Perodua",
    "Mahindra",
    "Tata",
    "Maruti",
    "Geely",
    "BYD",
    "Changan",
    "Chery",
    "Great Wall",
    "Nio",
    "Wuling",
    "Baojun",
    "FAW",
    "Zotye",
    "Haval",
    "Datsun",
    "Holden",
    "Opel",
    "Vauxhall",
    "Scion",
    "Pontiac",
    "Oldsmobile",
    "Mercury",
    "Plymouth",
    "Saturn",
    "DeLorean",
    "Morgan",
    "TVR",
    "MG",
    "Rover",
    "Alpine",
    "Lada",
    "Moskvitch",
    "UAZ",
    "ZAZ",
    "GAZ",
    "Dongfeng",
    "JAC",
    "SAIC",
    "Zhongtong",
    "Tatra",
    "Spyker",
    "Vector",
    "Wiesmann",
    "Gumpert",
    "Sin Cars",
]

MODELS = [
    "Accord",
    "Alto",
    "Altima",
    "A4",
    "A6",
    "Avalon",
    "Beetle",
    "Blazer",
    "Bolt",
    "Bronco",
    "Camaro",
    "Camry",
    "Canyon",
    "Captiva",
    "Carnival",
    "Cayenne",
    "Civic",
    "Cherokee",
    "Charger",
    "Challenger",
    "Compass",
    "Corolla",
    "Cruze",
    "CX-5",
    "CX-9",
    "Defender",
    "Discovery",
    "Durango",
    "E-Class",
    "E-Pace",
    "Edge",
    "Elantra",
    "Enclave",
    "Encore",
    "Endeavor",
    "Escalade",
    "Escape",
    "Expedition",
    "Explorer",
    "F-150",
    "Fiesta",
    "Focus",
    "Forester",
    "Fusion",
    "Genesis G70",
    "Genesis G80",
    "Golf",
    "Grand Cherokee",
    "HR-V",
    "Highlander",
    "Hilux",
    "Impreza",
    "Insight",
    "Jetta",
    "Kicks",
    "Kona",
    "Land Cruiser",
    "Legacy",
    "Macan",
    "Malibu",
    "Mazda3",
    "Mazda6",
    "Model 3",
    "Model S",
    "Model X",
    "Model Y",
    "Mustang",
    "Navigator",
    "Odyssey",
    "Outback",
    "Outlander",
    "Palisade",
    "Passat",
    "Pathfinder",
    "Patrol",
    "Pilot",
    "Prius",
    "Q3",
    "Q5",
    "Q7",
    "Qashqai",
    "Range Rover",
    "Ranger",
    "RAV4",
    "Renegade",
    "Rogue",
    "Santa Fe",
    "Sentra",
    "Silverado",
    "Sonata",
    "Sorento",
    "Soul",
    "Sportage",
    "Supra",
    "Swift",
    "Tacoma",
    "Tahoe",
    "Taurus",
    "Taycan",
    "Telluride",
    "Terrain",
    "Tiguan",
    "Titan",
    "Touareg",
    "Trailblazer",
    "Traverse",
    "Tucson",
    "Tundra",
    "Velar",
    "Versa",
    "Veyron",
    "Vitara",
    "Voyager",
    "Wrangler",
    "XC40",
    "XC60",
    "XC90",
    "X5",
    "Yaris",
    "Z4",
    "Zafira",
    "Cybertruck",
    "Lucid Air",
    "Rivian R1T",
    "Rivian R1S",
    "Fisker Ocean",
    "Polestar 2",
    "Polestar 3",
    "Hummer EV",
    "Mustang Mach-E",
    "Chevy Bolt EUV",
    "Nissan Leaf",
    "Audi e-tron",
    "BMW i3",
    "Porsche Taycan",
    "Mazda MX-30",
    "Hyundai Ioniq 5",
    "Kia EV6",
    "Volkswagen ID.4",
    "Tesla Roadster",
    "Jaguar I-PACE",
    "Mercedes EQC",
    "Ford Maverick",
    "Ford Bronco Sport",
    "Ford Puma",
    "Renault Zoe",
    "Peugeot 208",
    "Skoda Octavia",
    "Fiat 500",
    "Alfa Romeo Giulia",
    "Ferrari Portofino",
    "Lamborghini Huracan",
    "McLaren 720S",
    "Pagani Huayra",
    "Rolls-Royce Phantom",
    "Bentley Bentayga",
    "Aston Martin DBX",
    "Genesis GV80",
]


NEGATIVE_KEYWORDS_PATTERN = re.compile(
    r"\b(?:logo|icon|banner|background|floor|widget|placeholder|google|yelp)\b",
    re.IGNORECASE,
)

VEHICLE_KEYWORDS_PATTERN = re.compile(
    r"\b(?:vehicle|car|inventory|used|new|certified|stock|vin|detail|specs|photos?|images|360|assets|inv|auto|sedan|suv|hybrid|electric|luxury|exterior|interior)\b",
    re.IGNORECASE,
)


STOCK_IMAGE_PATTERN = re.compile(
    r"(?:stock_images|inventory_images|vehicle_images|inventory|generic|oem)/.*?\.(?:jpg|jpeg|png|webp|gif)",
    re.IGNORECASE,
)
DEALER_DOMAIN_PATTERN = re.compile(r"pictures\.dealer\.com", re.IGNORECASE)

VEHICLE_IMAGE_PATTERN = re.compile(
    r"(?:/|^)(images|inventory|vehicles|cars|used|new|stock|vin|OEM|certified|photos?|gallery|exterior|interior|models?)/[^/?]*\.(?:jpg|jpeg|png|webp|tiff|gif)(?:\?.*)?$",
    re.IGNORECASE,
)

VIN_PATTERN = re.compile(r"/[A-HJ-NPR-Z0-9]{17}/", re.IGNORECASE)

WEIGHTS = {
    "vehicle_keywords": 1.0,
    "common_vehicle_image_patterns": 1.0,
    "id_pattern": 0.8,
    "negative_keywords": -2.0,
    "dealer_domain_bonus": 1.2,
    "inventory_or_vehicle_ids": 0.8,
    "stock_image_bonus": 1.0,
    "make_keywords": 0.6,
    "model_keywords": 0.6,
}


def matches_vehicle_keywords(url: str) -> bool:
    """
    Check if the URL contains any vehicle-related keywords.
    """
    return VEHICLE_KEYWORDS_PATTERN.search(url.lower()) is not None


def matches_negative_keywords(url: str) -> bool:
    """
    Check if the URL contains any negative keywords.
    """
    return NEGATIVE_KEYWORDS_PATTERN.search(url.lower()) is not None


def matches_vehicle_image_pattern(url: str) -> bool:
    """
    Check if the URL matches typical vehicle image patterns.
    """
    return VEHICLE_IMAGE_PATTERN.search(url.lower()) is not None


def matches_stock_image_pattern(url: str) -> bool:
    """
    Check if the URL matches patterns associated with stock images.
    """
    return STOCK_IMAGE_PATTERN.search(url.lower()) is not None


def matches_non_vehicle_context(url: str) -> bool:
    """
    Check if the URL is part of a non-vehicle context (like headers, banners, etc.)
    """
    return bool(re.search(r"/(header|footer|ads?|promotions?)/", url))


def matches_make_or_model_keywords(url: str) -> bool:
    """
    Check if the URL contains make or model keywords from the predefined lists.
    Ensures whole word matching and considers specific URL components.
    """
    url_lower = url.lower()
    path_components = re.split(r"[/?]", url_lower)
    for component in path_components:
        for make in MAKES:
            if make.lower() == component:
                return True
        for model in MODELS:
            if model.lower() == component:
                return True
    return False


def has_vin_pattern(url: str) -> bool:
    """
    Detects if the URL contains a Vehicle Identification Number (VIN) pattern.
    """
    return bool(VIN_PATTERN.search(url))


def score_url(url: str) -> float:
    """
    Calculate a raw score indicating the likelihood that the URL is a vehicle image.
    """
    try:
        score = 0.0
        url_lower = url.lower()

        if DEALER_DOMAIN_PATTERN.search(url_lower):
            score += WEIGHTS["dealer_domain_bonus"]
            logger.debug("Dealer domain bonus applied.")

        if matches_negative_keywords(url):
            score += WEIGHTS["negative_keywords"]
            logger.debug("Negative keywords penalty applied.")

        if matches_vehicle_keywords(url):
            score += WEIGHTS["vehicle_keywords"]
            logger.debug("Vehicle keywords bonus applied.")

        if matches_make_or_model_keywords(url):
            score += WEIGHTS["make_keywords"] + WEIGHTS["model_keywords"]
            logger.debug("Make/model keywords bonus applied.")

        if matches_vehicle_image_pattern(url):
            score += WEIGHTS["common_vehicle_image_patterns"]
            logger.debug("Vehicle image pattern bonus applied.")

        if matches_stock_image_pattern(url):
            score += WEIGHTS["stock_image_bonus"]
            logger.debug("Stock image pattern bonus applied.")

        if has_vin_pattern(url):
            score += WEIGHTS["id_pattern"]
            logger.debug("VIN pattern bonus applied.")

        if matches_non_vehicle_context(url):
            score += -0.5
            logger.debug("Non-vehicle context penalty applied.")

        logger.debug(f"Final score for URL '{url}': {score}")
        return score

    except Exception as e:
        logger.error(f"Error scoring URL '{url}': {e}")
        return 0.0


def is_vehicle_image_url(url: str, threshold: float = 0.5) -> bool:
    """
    Determines whether the given URL is likely to be a vehicle image URL.
    """
    try:
        score = score_url(url)
        logger.debug(
            f"Vehicle image detection for URL '{url}': Raw Score={score}, Threshold={threshold}"
        )
        return score >= threshold

    except Exception as e:
        logger.error(f"Error checking if URL '{url}' is a vehicle image: {e}")
        return False
