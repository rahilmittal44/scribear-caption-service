import pytest


@pytest.fixture(autouse=True)
def data_dir(tmp_path, settings):
    """An empty /data for job files, so tests never touch the real volume."""
    settings.SCRIBEAR_DATA_DIR = tmp_path
    return tmp_path
