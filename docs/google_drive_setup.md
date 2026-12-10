# Google Drive setup (optional)

Use this if you want the pipeline to upload DOCX files to Google Drive and write share links into the output sheet.

## 1. Create OAuth credentials

1. Open [Google Cloud Console](https://console.cloud.google.com/)
2. Create or select a project
3. Enable **Google Drive API**
4. Go to **APIs & Services → Credentials**
5. Configure the OAuth consent screen if prompted
6. Create **OAuth client ID → Desktop app**
7. Download the JSON file
8. Save it as:

```text
google_credentials.json
```

Save it in the repository root.

## 2. First login

Run the pipeline **without** `--no-drive`. On first upload, a browser window opens for Google sign-in.

After approval, a token is saved to:

```text
google_drive_token.json
```

The token is saved next to the credentials, in the repository root.

Future runs reuse this token automatically.

## 3. Optional: upload into a specific Drive folder

1. Create a folder in Google Drive
2. Copy its ID from the URL:

```text
https://drive.google.com/drive/folders/FOLDER_ID_HERE
```

3. Pass it when running:

```bash
uv run python -m script_scraper \
  --excel "examples/input_template.xlsx" \
  --drive-folder-id FOLDER_ID_HERE
```

## 4. Sharing behavior

Each uploaded DOCX is shared as **anyone with the link → editor**.  
The share link is written into the output Excel sheet.

## 5. Security

- Do **not** commit `google_credentials.json` or `google_drive_token.json`
- Both files are gitignored
- If a Workspace account blocks third-party OAuth apps, ask IT to allow your Cloud project
