import re

from arc_api.main import app
from fastapi.testclient import TestClient


def test_docs_page_names_no_external_url():
    response = TestClient(app).get("/docs")

    assert response.status_code == 200
    assert "/static/swagger-ui/swagger-ui-bundle.js" in response.text
    assert re.findall(r"""(?:https?:)?//[\w.-]+\.\w+""", response.text) == []
