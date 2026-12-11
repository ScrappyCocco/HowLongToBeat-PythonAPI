import random
import time
import pytest


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "unit: offline unit tests that mock network calls and skip rate-limit delays",
    )


@pytest.fixture(autouse=True)
def delay_between_tests(request):
    """
    This is a pytest logic to make live tests wait some seconds between one test and the next one
    Otherwise making them run too fast will return HTTP 429 Too Many Requests
    Offline unit tests marked with @pytest.mark.unit skip this delay
    """
    yield
    if request.node.get_closest_marker("unit") is None:
        time.sleep(random.uniform(3, 6))


def getMaxSimilarityElement(list_of_results):
    if list_of_results is not None and len(list_of_results) > 0:
        return max(list_of_results, key=lambda element: element.similarity)
    return None


def getSimpleNumber(time_string):
    if time_string is None:
        return 0
    if isinstance(time_string, float):
        return time_string
    if isinstance(time_string, int):
        return time_string
    return int(time_string)
