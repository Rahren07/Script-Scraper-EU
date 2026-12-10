import pytest

from script_scraper.reporting import google_drive as gd


class FakeRequest:
    def __init__(self, value):
        self.value = value

    def execute(self):
        return self.value


class FakeFiles:
    def __init__(self, state, log):
        self.state = state
        self.log = log

    def list(self, q, fields, pageSize):
        self.log.append(("list", q))
        return FakeRequest({"files": self.state.get("list", [])})

    def create(self, body=None, media_body=None, fields=None):
        self.log.append(("create", body, media_body, fields))
        return FakeRequest(self.state["created"])

    def get(self, fileId, fields):
        self.log.append(("get", fileId))
        return FakeRequest(self.state["get"])


class FakePermissions:
    def __init__(self, log):
        self.log = log

    def create(self, fileId, body):
        self.log.append(("permission", fileId, body))
        return FakeRequest({})


class FakeService:
    def __init__(self, state):
        self.state = state
        self.log = []
        self._files = FakeFiles(state, self.log)
        self._permissions = FakePermissions(self.log)

    def files(self):
        return self._files

    def permissions(self):
        return self._permissions


def test_state_round_trip(tmp_path):
    path = tmp_path / "state.json"
    assert gd._load_state(str(path)) == {}

    gd._save_state({"root_folder_id": "abc"}, str(path))

    assert gd._load_state(str(path)) == {"root_folder_id": "abc"}


def test_get_credentials_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError, match="Google credentials file not found"):
        gd._get_credentials(str(tmp_path / "missing.json"), str(tmp_path / "token.json"))


def test_get_credentials_reuses_valid_token(monkeypatch, tmp_path):
    credentials_path = tmp_path / "creds.json"
    credentials_path.write_text("{}")
    token_path = tmp_path / "token.json"
    token_path.write_text("{}")

    class FakeCredentials:
        valid = True

        @classmethod
        def from_authorized_user_file(cls, path, scopes):
            return cls()

    monkeypatch.setattr(gd.Credentials, "from_authorized_user_file", FakeCredentials.from_authorized_user_file)

    assert isinstance(gd._get_credentials(str(credentials_path), str(token_path)), FakeCredentials)


def test_get_or_create_folder_returns_existing():
    service = FakeService({"list": [{"id": "existing"}]})

    assert gd.get_or_create_folder(service, "Folder") == "existing"
    assert not any(entry[0] == "create" for entry in service.log)


def test_get_or_create_folder_creates_with_parent():
    service = FakeService({"list": [], "created": {"id": "new"}})

    assert gd.get_or_create_folder(service, "Folder", parent_id="parent") == "new"
    create = next(entry for entry in service.log if entry[0] == "create")
    assert create[1] == {
        "name": "Folder",
        "mimeType": "application/vnd.google-apps.folder",
        "parents": ["parent"],
    }


def test_get_or_create_root_folder_uses_state(tmp_path, monkeypatch):
    path = tmp_path / "state.json"
    calls = []
    monkeypatch.setattr(gd, "get_or_create_folder", lambda service, name: calls.append(name) or "root-id")

    assert gd.get_or_create_root_folder(FakeService({}), state_path=str(path)) == "root-id"
    assert gd.get_or_create_root_folder(FakeService({}), state_path=str(path)) == "root-id"
    assert calls == ["PocketFM Script Scraper"]


def test_get_or_create_root_folder_honours_explicit_id(tmp_path):
    assert gd.get_or_create_root_folder(FakeService({}), root_folder_id="given") == "given"


def test_upload_and_share_uploads_permissions_and_returns_link(tmp_path):
    file_path = tmp_path / "book.docx"
    file_path.write_bytes(b"docx")
    service = FakeService(
        {
            "created": {"id": "file-id", "webViewLink": "https://fallback"},
            "get": {"webViewLink": "https://final"},
        }
    )

    link = gd._upload_and_share(service, str(file_path), "folder-id")

    assert link == "https://final"
    assert ("permission", "file-id", {"type": "anyone", "role": "writer"}) in service.log


def test_upload_and_share_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        gd._upload_and_share(FakeService({}), str(tmp_path / "missing.docx"), None)


def test_upload_and_share_docx_uses_service(monkeypatch, tmp_path):
    file_path = tmp_path / "book.docx"
    file_path.write_bytes(b"docx")
    service = FakeService({"created": {"id": "id"}, "get": {"webViewLink": "https://link"}})
    monkeypatch.setattr(gd, "get_drive_service", lambda *a, **k: service)

    assert gd.upload_and_share_docx(str(file_path)) == "https://link"


def test_upload_docx_to_series_folder_creates_folders(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(gd, "get_drive_service", lambda *a, **k: "service")
    monkeypatch.setattr(gd, "get_or_create_root_folder", lambda *a, **k: "root")
    monkeypatch.setattr(
        gd, "get_or_create_folder", lambda service, name, parent_id=None: calls.append((name, parent_id)) or "series"
    )
    monkeypatch.setattr(gd, "_upload_and_share", lambda service, path, folder: "https://link")

    assert gd.upload_docx_to_series_folder(str(tmp_path / "book.docx"), "Series") == "https://link"
    assert calls == [("Series", "root")]
