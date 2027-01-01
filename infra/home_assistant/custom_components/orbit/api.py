"""Talk to the web server of Orbit."""

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

CHECK_SECONDS = 10
ANSWER_SECONDS = 150  # The first answer of the day also loads the model.


class Refused(Exception):
    """The token is wrong."""


class Unavailable(Exception):
    """Orbit is off, or does not let Home Assistant in."""


async def check(hass: HomeAssistant, url: str, token: str) -> None:
    """Fail if Orbit cannot be used with this address and token."""
    status, _ = await _request(hass, "GET", url, token, CHECK_SECONDS)
    if status != 200:
        raise Unavailable


async def ask(hass: HomeAssistant, url: str, token: str, text: str, conversation: str) -> tuple[str, bool]:
    """Return the answer, and whether it is a question that waits for a yes or a no."""
    body = {"text": text, "conversation": conversation}
    status, answer = await _request(hass, "POST", url, token, ANSWER_SECONDS, body)
    if status == 200:
        return answer["answer"], answer["asks"]
    if "error" in answer and status != 404:
        return answer["error"], False
    raise Unavailable


async def _request(hass, method, url, token, seconds, body=None):
    try:
        async with async_get_clientsession(hass).request(
            method,
            f"{url}/api/assist",
            json=body,
            headers={"Authorization": f"Bearer {token}"},
            timeout=aiohttp.ClientTimeout(total=seconds),
            allow_redirects=False,  # The token goes only to Orbit.
        ) as response:
            if response.status == 401:
                raise Refused
            return response.status, await response.json()
    except (aiohttp.ClientError, TimeoutError, ValueError) as error:
        raise Unavailable from error
