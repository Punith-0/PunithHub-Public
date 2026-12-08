"""Load private host configuration without exposing values in logs."""
import os
from pathlib import Path


def load_private_environment():
    from dotenv import load_dotenv
    explicit = os.environ.get('HUB_ENV_FILE')
    path = Path(explicit).expanduser() if explicit else Path(__file__).resolve().parent / '.env'
    if explicit and not path.is_file():
        raise RuntimeError('HUB_ENV_FILE does not point to a private configuration file.')
    # Host environment wins. Never expand secret values containing ${...}.
    if path.is_file():
        load_dotenv(path, override=False, interpolate=False)

