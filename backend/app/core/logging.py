import logging
import sys

def configure_logging():
    logging.basicConfig(stream=sys.stdout, level=logging.INFO, format='{"time":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","message":"%(message)s"}')

