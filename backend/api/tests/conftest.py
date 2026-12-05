import pytest
from django.test import Client

from api.tests.helpers import start_session


@pytest.fixture
def browser(client: Client) -> Client:
    """A browser that has started its session, as the website does on load."""
    start_session(client)
    return client


@pytest.fixture
def data_dir(tmp_path, settings):
    """An empty /data for job files, so tests never touch the real volume."""
    settings.SCRIBEAR_DATA_DIR = tmp_path.resolve()
    return tmp_path.resolve()
