from fastapi.testclient import TestClient

from .test_views import House

GUIDE = "/api/admin/guide"


def test_the_guide_follows_the_setup(admin: TestClient) -> None:
    first = admin.get(GUIDE).json()
    assert first == {"active": True} | dict.fromkeys(first.keys() - {"active"}, False)
    house_after = House(admin)
    house_after.user({house_after.view(): True})
    now = admin.get(GUIDE).json()
    assert [name for name, done in now.items() if not done] == ["plans", "access"]
    assert admin.delete(GUIDE).status_code == 204
    assert admin.get(GUIDE).json()["active"] is False
