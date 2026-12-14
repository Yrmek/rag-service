import os
import sys
from dotenv import find_dotenv, load_dotenv
from loguru import logger


def setup_logging():
    load_dotenv(find_dotenv())

    retention = os.getenv("MICROSERVICE_RETENTION", "7 days")
    rotation = os.getenv("MICROSERVICE_ROTATION", "10 MB")
    info_level = os.getenv("MICROSERVICE_INFO_LOGGER_LEVEL", "INFO")
    debug_level = os.getenv("MICROSERVICE_DEBUG_LOGGER_LEVEL", "DEBUG")

    logger.remove()
    logger.add(
        sys.stdout,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
        level=debug_level,
        colorize=True,
    )
    logger.add(
        "logs/agent_{time:YYYY-MM-DD}.log",
        rotation=rotation,
        retention=retention,
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
        level=info_level,
    )


__all__ = ["logger", "setup_logging"]
