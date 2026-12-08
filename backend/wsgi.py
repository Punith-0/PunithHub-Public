"""Production entry point; host must supply configuration, never demo mode."""
from runtime_env import load_private_environment

load_private_environment()
from server import create_app

application = create_app()
