# AI MCQ Question Paper Automation System

A production-ready document automation system that accepts DOCX uploads, extracts serial-wise questions, converts them into the required MCQ format, generates a final DOCX, exports a final PDF, and returns download links through FastAPI and n8n.

## What It Does

Workflow:

```text
User Upload DOCX
        ↓
n8n Webhook Trigger
        ↓
Send DOCX to FastAPI Backend
        ↓
Read DOCX
        ↓
Extract Questions Serial-wise
        ↓
Convert Into MCQ Format
        ↓
Generate Final DOCX
        ↓
Convert DOCX → PDF
        ↓
Return Download Links
        ↓
n8n Sends Final Files
```

Every extracted question is rendered as:

```text
Question

<actual question here>

Type multiple_choice

Option incorrect
Option correct
Option incorrect
Option incorrect

Solution

Marks 4
```

## Folder Structure

```text
project/
├── backend/
│   ├── __init__.py
│   ├── main.py
│   ├── extractor.py
│   ├── formatter.py
│   ├── exporter.py
│   ├── utils.py
│   └── requirements.txt
├── n8n/
│   └── workflow.json
├── uploads/
├── outputs/
├── logs/
├── Dockerfile
├── docker-compose.yml
├── .dockerignore
└── README.md
```

## Features

- FastAPI endpoint for DOCX upload and processing
- n8n webhook workflow JSON export
- Unicode-safe DOCX reading for Hindi and English
- Serial-wise extraction for `1.`, `2.`, `Q1.`, `Q2.`, `Question 1`, `प्रश्न 1`
- Multiline question preservation
- Duplicate question removal
- Option, answer, instruction, and empty-line cleanup
- Final DOCX generation at `outputs/final_mcq_question_paper.docx`
- Final PDF generation at `outputs/final_mcq_question_paper.pdf`
- Per-job output directories for concurrent uploads
- Download endpoints for latest or specific job files
- Rotating logs at `logs/app.log`
- Docker image with LibreOffice headless for reliable PDF conversion

## API Endpoints

### Health Check

```http
GET /health
```

### Upload DOCX

```http
POST /upload
Content-Type: multipart/form-data
Field name: file
```

Successful response:

```json
{
  "status": "success",
  "job_id": "8d4e1d36ec2a49d1b6fb015f26c0ab7a",
  "question_count": 10,
  "files": {
    "docx": {
      "filename": "final_mcq_question_paper.docx",
      "download_url": "http://localhost:8000/download/docx?job_id=8d4e1d36ec2a49d1b6fb015f26c0ab7a"
    },
    "pdf": {
      "filename": "final_mcq_question_paper.pdf",
      "download_url": "http://localhost:8000/download/pdf?job_id=8d4e1d36ec2a49d1b6fb015f26c0ab7a"
    }
  }
}
```

### Download Latest Files

```http
GET /download/docx
GET /download/pdf
```

### Download Specific Job Files

```http
GET /download/docx?job_id=8d4e1d36ec2a49d1b6fb015f26c0ab7a
GET /download/pdf?job_id=8d4e1d36ec2a49d1b6fb015f26c0ab7a
```

## Local Python Setup

Use Python 3.11 or newer.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r backend\requirements.txt
uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

Open:

```text
http://localhost:8000/docs
```

PowerShell upload test:

```powershell
Invoke-RestMethod -Uri "http://localhost:8000/upload" -Method Post -Form @{ file = Get-Item ".\sample.docx" }
```

curl upload test:

```bash
curl -F "file=@sample.docx" http://localhost:8000/upload
```

## PDF Export Requirements

The backend tries PDF conversion in this order:

1. LibreOffice headless through `soffice`, `libreoffice`, or `LIBREOFFICE_BIN`
2. `docx2pdf` on Windows or macOS

For the most stable production path, use Docker. The provided image installs LibreOffice and Noto fonts.

Windows local option:

```powershell
$env:LIBREOFFICE_BIN="C:\Program Files\LibreOffice\program\soffice.exe"
uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

Ubuntu local option:

```bash
sudo apt-get update
sudo apt-get install -y libreoffice-writer fonts-noto-core fontconfig
uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

## Docker Deployment

Start FastAPI and n8n:

```bash
docker compose up -d --build
```

Services:

```text
FastAPI: http://localhost:8000
n8n:     http://localhost:5678
```

Default n8n login in `docker-compose.yml`:

```text
Username: admin
Password: admin123456789
```

For production, set strong values for:

```text
N8N_BASIC_AUTH_USER
N8N_BASIC_AUTH_PASSWORD
N8N_ENCRYPTION_KEY
WEBHOOK_URL
API_PUBLIC_BASE_URL
```

Generate a strong n8n encryption key:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

View logs:

```bash
docker compose logs -f fastapi
docker compose logs -f n8n
```

Stop:

```bash
docker compose down
```

## n8n Setup

The workflow export is at:

```text
n8n/workflow.json
```

Import through the n8n UI:

1. Open `http://localhost:5678`
2. Go to Workflows
3. Import from file
4. Select `n8n/workflow.json`
5. Save and activate the workflow

Import through CLI inside Docker:

```bash
docker compose exec n8n n8n import:workflow --input=/workflows/workflow.json
```

The workflow expects multipart uploads with binary field name:

```text
file
```

Webhook URLs:

```text
Test mode:       http://localhost:5678/webhook-test/ai-mcq-question-paper
Production mode: http://localhost:5678/webhook/ai-mcq-question-paper
```

Test the active webhook:

```bash
curl -F "file=@sample.docx" http://localhost:5678/webhook/ai-mcq-question-paper
```

The n8n HTTP Request node calls:

```text
FASTAPI_BASE_URL/upload
```

In Docker Compose, `FASTAPI_BASE_URL` is already set to:

```text
http://fastapi:8000
```

## Environment Variables

FastAPI:

| Variable | Default | Purpose |
|---|---:|---|
| `APP_BASE_DIR` | project root | Base directory for runtime folders |
| `UPLOAD_DIR` | `uploads/` | Uploaded DOCX storage |
| `OUTPUT_DIR` | `outputs/` | Generated DOCX/PDF storage |
| `LOG_DIR` | `logs/` | Application logs |
| `MAX_UPLOAD_MB` | `50` | Upload size limit |
| `API_PUBLIC_BASE_URL` | request base URL | Public URL used in returned download links |
| `DOCUMENT_FONT` | `Noto Sans Devanagari` | DOCX font for Unicode output |
| `PDF_TIMEOUT_SECONDS` | `120` | PDF conversion timeout |
| `LIBREOFFICE_BIN` | auto-detected | Explicit LibreOffice binary path |
| `ALLOWED_ORIGINS` | `*` | CORS origins |

n8n:

| Variable | Purpose |
|---|---|
| `FASTAPI_BASE_URL` | Internal or public FastAPI base URL |
| `WEBHOOK_URL` | Public webhook base URL |
| `GENERIC_TIMEZONE` | Workflow timezone |
| `N8N_BASIC_AUTH_ACTIVE` | Enables basic auth |
| `N8N_BASIC_AUTH_USER` | n8n username |
| `N8N_BASIC_AUTH_PASSWORD` | n8n password |
| `N8N_ENCRYPTION_KEY` | Credential encryption key |

## Deployment: Railway

Recommended layout:

1. Create one Railway service for the FastAPI backend from this repository.
2. Use the provided `Dockerfile`.
3. Set `PORT=8000` or let Railway inject `PORT`; the Docker command supports either.
4. Set `API_PUBLIC_BASE_URL` to the public FastAPI service URL.
5. Add persistent storage if generated files must survive redeployments.
6. Create a second Railway service for n8n using the `n8nio/n8n:latest` image.
7. Set n8n `FASTAPI_BASE_URL` to the FastAPI public URL or Railway private service URL.
8. Import `n8n/workflow.json`, activate the workflow, and set `WEBHOOK_URL` to the n8n public URL.

FastAPI environment:

```text
APP_BASE_DIR=/app
API_PUBLIC_BASE_URL=https://api.example.com
DOCUMENT_FONT=Noto Sans Devanagari
MAX_UPLOAD_MB=50
PDF_TIMEOUT_SECONDS=120
```

n8n environment:

```text
FASTAPI_BASE_URL=https://api.example.com
WEBHOOK_URL=https://automation.example.com/
N8N_BASIC_AUTH_ACTIVE=true
N8N_BASIC_AUTH_USER=admin
N8N_BASIC_AUTH_PASSWORD=UseAUniquePasswordOfAtLeast32Chars123!
N8N_ENCRYPTION_KEY=GenerateThisWithPythonSecretsTokenUrlsafe32
GENERIC_TIMEZONE=Asia/Kolkata
```

## Deployment: Render

Recommended layout:

1. Create a Render Web Service for FastAPI from this repository.
2. Select Docker runtime so Render builds the provided `Dockerfile`.
3. Set `API_PUBLIC_BASE_URL` to the FastAPI Render URL.
4. Add a Render disk if generated files and logs must persist across deploys.
5. Create a second Render service for n8n using the official n8n Docker image.
6. Set n8n `FASTAPI_BASE_URL` to the FastAPI service URL.
7. Import and activate `n8n/workflow.json`.

FastAPI start command is already defined in the Dockerfile:

```bash
uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}
```

## Deployment: VPS Ubuntu

Install Docker:

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl gnupg
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

Deploy:

```bash
cd /opt/ai-mcq-automation
docker compose up -d --build
```

Production reverse proxy with Nginx:

```nginx
server {
    server_name api.example.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}

server {
    server_name n8n.example.com;

    location / {
        proxy_pass http://127.0.0.1:5678;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Set:

```text
API_PUBLIC_BASE_URL=https://api.example.com
WEBHOOK_URL=https://n8n.example.com/
FASTAPI_BASE_URL=https://api.example.com
```

## Production Notes

- The API writes each job to `outputs/{job_id}/` and also updates `outputs/final_mcq_question_paper.docx` and `outputs/final_mcq_question_paper.pdf` as the latest successful files.
- For multiple FastAPI replicas, use shared persistent storage for `uploads/`, `outputs/`, and `logs/`, or replace those directories with object storage.
- Put FastAPI and n8n behind HTTPS in production.
- Keep n8n credentials and encryption key in environment variables or a secret manager.
- Restrict `ALLOWED_ORIGINS` to trusted domains when a browser frontend calls the API.
- Use platform logs plus `logs/app.log` for audit and troubleshooting.

## Troubleshooting

### n8n says no file was uploaded

Use multipart field name `file`.

```bash
curl -F "file=@sample.docx" http://localhost:5678/webhook/ai-mcq-question-paper
```

### API returns 422 no questions found

Use supported numbering:

```text
1. What is Python?
2. पाइथन क्या है?
Q3. Which keyword defines a function?
Question 4 What is automation?
```

### PDF generation fails

Use Docker, or install LibreOffice and set `LIBREOFFICE_BIN`.

```bash
libreoffice --headless --version
```

### Hindi text does not render correctly in PDF

Install Noto fonts and set:

```text
DOCUMENT_FONT=Noto Sans Devanagari
```

### Download URL points to an internal host

Set:

```text
API_PUBLIC_BASE_URL=https://api.example.com
```

### Logs

Application logs:

```text
logs/app.log
```

Docker logs:

```bash
docker compose logs -f fastapi
docker compose logs -f n8n
```

## Official References

- Railway deployment docs: https://docs.railway.com/
- Render Docker deployment docs: https://render.com/docs/docker
- n8n workflow import docs: https://docs.n8n.io/workflows/export-import/
- FastAPI file upload docs: https://fastapi.tiangolo.com/tutorial/request-files/
- python-docx docs: https://python-docx.readthedocs.io/
