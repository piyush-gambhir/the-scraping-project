import os

from dotenv import load_dotenv

from utils.logger import setup_logger

logger = setup_logger(__name__)

load_dotenv()


def get_zenrows_proxy():
    logger.info("Getting ZenRows proxy")
    proxy = {
        "server": f"http://{os.getenv('ZENROWS_PROXY_SERVER_DOMAIN')}:{os.getenv('ZENROWS_PROXY_SERVER_PORT')}",
        "username": os.getenv("ZENROWS_PROXY_USERNAME"),
        "password": os.getenv("ZENROWS_PROXY_PASSWORD"),
    }
    logger.debug(
        "ZenRows proxy configured for %s (auth=%s)",
        proxy["server"],
        bool(proxy["username"] and proxy["password"]),
    )
    return proxy
