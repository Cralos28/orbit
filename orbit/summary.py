"""What the web page says without the model."""

from orbit import config


def hello(now):
    """Greet the user, by name if it is in the settings."""
    if 6 <= now.hour < 13:
        words = "Bom dia"
    elif 13 <= now.hour < 20:
        words = "Boa tarde"
    else:
        words = "Boa noite"
    return f"{words}, {config.USER_NAME}." if config.USER_NAME else f"{words}."
