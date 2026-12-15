import pytest

from data_platform.common.storage import LocalObjectStore


@pytest.fixture
def store(tmp_path):
    """ObjectStore em disco: nenhum teste fala com o S3."""
    return LocalObjectStore(tmp_path / "s3")
