import json
import mimetypes
import os
from typing import Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/drive.file"]
DEFAULT_CREDENTIALS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "google_credentials.json",
)
DEFAULT_TOKEN_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "google_drive_token.json",
)
DEFAULT_STATE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "google_drive_state.json",
)
DEFAULT_ROOT_FOLDER_NAME = "PocketFM Script Scraper"


def _load_state(state_path: str = DEFAULT_STATE_PATH) -> dict:
    if not os.path.exists(state_path):
        return {}
    with open(state_path, encoding="utf-8") as handle:
        return json.load(handle)


def _save_state(state: dict, state_path: str = DEFAULT_STATE_PATH) -> None:
    with open(state_path, "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=2)


def _get_credentials(
    credentials_path: str = DEFAULT_CREDENTIALS_PATH,
    token_path: str = DEFAULT_TOKEN_PATH,
) -> Credentials:
    if not os.path.exists(credentials_path):
        raise FileNotFoundError(
            "Google credentials file not found. "
            f"Place OAuth client JSON at: {credentials_path}\n"
            "See docs/google_drive_setup.md for setup steps."
        )

    creds: Optional[Credentials] = None
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(credentials_path, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(token_path, "w", encoding="utf-8") as token_file:
            token_file.write(creds.to_json())

    return creds


def get_drive_service(
    credentials_path: str = DEFAULT_CREDENTIALS_PATH,
    token_path: str = DEFAULT_TOKEN_PATH,
):
    creds = _get_credentials(credentials_path, token_path)
    return build("drive", "v3", credentials=creds)


def _find_folder(service, name: str, parent_id: Optional[str] = None) -> Optional[str]:
    safe_name = name.replace("'", "\\'")
    query = (
        f"mimeType='application/vnd.google-apps.folder' and trashed=false and name='{safe_name}'"
    )
    if parent_id:
        query += f" and '{parent_id}' in parents"
    result = service.files().list(q=query, fields="files(id,name)", pageSize=1).execute()
    files = result.get("files", [])
    return files[0]["id"] if files else None


def get_or_create_folder(
    service,
    name: str,
    parent_id: Optional[str] = None,
) -> str:
    existing_id = _find_folder(service, name, parent_id)
    if existing_id:
        return existing_id

    metadata = {
        "name": name,
        "mimeType": "application/vnd.google-apps.folder",
    }
    if parent_id:
        metadata["parents"] = [parent_id]

    created = service.files().create(body=metadata, fields="id").execute()
    return created["id"]


def get_or_create_root_folder(
    service,
    root_folder_name: str = DEFAULT_ROOT_FOLDER_NAME,
    root_folder_id: Optional[str] = None,
    state_path: str = DEFAULT_STATE_PATH,
) -> str:
    if root_folder_id:
        return root_folder_id

    state = _load_state(state_path)
    cached_id = state.get("root_folder_id")
    if cached_id:
        return cached_id

    folder_id = get_or_create_folder(service, root_folder_name)
    state["root_folder_id"] = folder_id
    state["root_folder_name"] = root_folder_name
    _save_state(state, state_path)
    return folder_id


def upload_and_share_docx(
    file_path: str,
    folder_id: Optional[str] = None,
    credentials_path: str = DEFAULT_CREDENTIALS_PATH,
    token_path: str = DEFAULT_TOKEN_PATH,
) -> str:
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    service = get_drive_service(credentials_path, token_path)
    file_name = os.path.basename(file_path)
    mime_type = mimetypes.guess_type(file_path)[0] or (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )

    metadata = {"name": file_name}
    if folder_id:
        metadata["parents"] = [folder_id]

    media = MediaFileUpload(file_path, mimetype=mime_type, resumable=True)
    uploaded = (
        service.files()
        .create(body=metadata, media_body=media, fields="id, webViewLink")
        .execute()
    )

    file_id = uploaded["id"]
    service.permissions().create(
        fileId=file_id,
        body={"type": "anyone", "role": "writer"},
    ).execute()

    file_record = service.files().get(fileId=file_id, fields="webViewLink").execute()
    link = file_record.get("webViewLink") or uploaded.get("webViewLink")
    if not link:
        raise RuntimeError("Upload succeeded but no share link was returned.")
    return link


def upload_docx_to_series_folder(
    file_path: str,
    series_name: str,
    root_folder_id: Optional[str] = None,
    credentials_path: str = DEFAULT_CREDENTIALS_PATH,
    token_path: str = DEFAULT_TOKEN_PATH,
    state_path: str = DEFAULT_STATE_PATH,
) -> str:
    service = get_drive_service(credentials_path, token_path)
    root_id = get_or_create_root_folder(
        service,
        root_folder_id=root_folder_id,
        state_path=state_path,
    )
    series_folder_id = get_or_create_folder(service, series_name, parent_id=root_id)
    return upload_and_share_docx(
        file_path,
        folder_id=series_folder_id,
        credentials_path=credentials_path,
        token_path=token_path,
    )
