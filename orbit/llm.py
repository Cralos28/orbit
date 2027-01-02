"""The local model that writes. All requests go through here, because they need the same settings:
with different ones, Ollama would load the model again, which takes about 10 seconds.
"""

import httpx
from ollama import ResponseError

from orbit import config

ALL_LAYERS = 99  # More than any small model has, so all of it goes to the graphics card.
# Without anything from Ollama for this long, the request is dropped. Loading the model takes about 10 s.
SECONDS = 120


class NotAnswering(ConnectionError):
    """Ollama took too long."""


def write(client, messages, options, schema=None):
    """Yield the model's text as it is written. Closing it early makes Ollama stop too.

    The pieces may be empty, so that the caller can check if it should stop.
    """
    while True:
        whole, started = config.FULL_GPU, False
        stream = client.chat(
            messages=messages,
            format=schema,
            think=False,
            stream=True,
            **_settings(options),
        )
        try:
            for part in stream:
                started = True
                yield part.message.content or ""
            return
        except ResponseError as error:
            if started or not whole or error.status_code < 500:
                raise
            config.FULL_GPU = False  # It does not fit. Ollama decides from now on, until Orbit restarts.
        except httpx.TimeoutException as error:
            raise NotAnswering(str(error)) from None
        except httpx.TransportError as error:
            # When streaming, the Ollama library does not turn this into a ConnectionError.
            raise ConnectionError(str(error)) from None
        finally:
            stream.close()


def load(client):
    """Load the model before it is needed, or keep it loaded for longer."""
    client.generate(**_settings({}))


def _settings(options):
    options = {**options, "num_ctx": config.CONTEXT_TOKENS}
    if config.FULL_GPU:
        # Ollama leaves part of the model in the processor, to be safe. That is 3 times slower.
        options["num_gpu"] = ALL_LAYERS
    return {"model": config.MODEL, "options": options, "keep_alive": config.KEEP_LOADED}
