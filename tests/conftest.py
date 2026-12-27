import pytest

from orbit import db


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "orbit.db")
    yield connection
    connection.close()
