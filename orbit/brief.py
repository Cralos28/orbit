"""The news of the day, prepared in the background while the page is already in use."""

import threading
import time
import traceback
from datetime import date, datetime, timedelta

from ollama import ResponseError

from orbit import config, db, news, taste
from orbit.agent import explain_error

START_HOUR = 6  # Before this it is still the day before.
PER_AREA = 2
WAIT = 0.3


def day_of(now):
    return (now - timedelta(hours=START_HOUR)).date().isoformat()


class Brief:
    """Finds and summarises the news once a day. The user's requests always go first.

    `user_waiting` tells whether the model is needed for a request.
    """

    def __init__(self, client, db_path, user_waiting):
        self.client = client
        self.db_path = db_path
        self.user_waiting = user_waiting
        self._lock = threading.Lock()
        self._working = False
        self._done = None  # The day whose news are all ready.
        self._notes = {}  # Area, or "" for all of them, to what went wrong.

    def start(self):
        """Prepare the news of today, unless it is done or being done. Do not wait for it."""
        if not config.NEWS_ENABLED:
            return
        day = day_of(datetime.now())
        with self._lock:
            if self._working or self._done == day:
                return
            self._working = True
            self._notes = {}
        threading.Thread(target=self._work, args=(day,), daemon=True).start()

    def read(self):
        """Return the news that are ready, and whether there are more to come."""
        with self._lock:  # Read first, so that the last article is not missed.
            working, notes = self._working, list(self._notes.values())
        conn = db.connect(self.db_path)
        try:
            found = db.news_of(conn, day_of(datetime.now()))
        finally:
            conn.close()
        areas = list(news.FEEDS)
        found.sort(key=lambda item: areas.index(item["area"]) if item["area"] in areas else -1)
        return {"news": found, "working": working, "notes": notes}

    def _work(self, day):
        done = False
        try:
            conn = db.connect(self.db_path)
            try:
                done = all([self._prepare(conn, area, day) for area in news.FEEDS])
            finally:
                conn.close()
        except (ConnectionError, ResponseError) as error:
            self._notes[""] = f"Não consegui resumir as notícias. {explain_error(error)}"
        except Exception:
            traceback.print_exc()
            self._notes[""] = "Ocorreu um erro ao preparar as notícias."
        finally:
            with self._lock:
                self._working = False
                self._done = day if done else None

    def _prepare(self, conn, area, day):
        """Save the news missing in an area. Return False if it is worth trying again."""
        ready = sum(item["area"] == area for item in db.news_of(conn, day))
        if ready >= PER_AREA:
            return True
        try:
            articles = news.find(area, db.seen_news(conn), datetime.now())
        except news.FeedError:
            self._notes[area] = f"{area}: não consegui ler as notícias."
            return False
        if not articles and not ready:
            self._notes[area] = f"{area}: sem novidades."
        articles = taste.choose(articles, taste.learn(conn, date.fromisoformat(day)))
        for article in articles[: PER_AREA - ready]:
            db.save_news(conn, area, article, self._summarise(article), day)
        return True

    def _summarise(self, article):
        while True:
            while self.user_waiting():
                time.sleep(WAIT)
            summary = news.summarise(self.client, article, self.user_waiting)
            if summary is not None:
                return summary
