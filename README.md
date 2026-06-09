# ParakeetAI Clone: Real-Time AI Interview Copilot

ParakeetAI is a desktop assistant that listens to system audio, performs screen OCR, and streams AI-generated responses (tailored to your resume/context) inside an invisible, stealthy overlay.

## Project Structure

- `desktop/`: Tauri + Rust + React client (system audio tap, transparent overlay, global shortcuts).
- `backend/`: FastAPI server for RAG (Qdrant), session orchestration, and LLM streaming.
- `stt_service/`: Faster-Whisper local engine or Deepgram fallback.

## Prerequisites

1. **Rust**: Required for compiling the Tauri app. Install via `rustup`.
2. **Node.js (v18+)**: Required for running the frontend development tools.
3. **Python (3.9+)**: Required for running the backend and local STT worker.
4. **Docker**: For running PostgreSQL, Redis, and Qdrant locally.

## Setup Instructions

### 1. Launch Infrastructures (Docker)

```bash
docker-compose up -d
```

### 2. Run Backend (FastAPI)

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
# Set environment variables in .env (OpenAI/Anthropic API keys)
uvicorn app.main:app --reload --port 8000
```

### 3. Run Speech-to-Text (STT) Service

To run the local Whisper engine:
```bash
cd stt_service
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python stt_worker.py
```

### 4. Run Tauri Desktop Client

```bash
cd desktop
npm install
npm run tauri dev
```

## Features

- **Audio Capture**: Captures system loopback and mic audio natively.
- **RAG Resume Sync**: Matches candidate experience profiles to interviewer questions.
- **Stealth Overlay**: Floating click-through frame that updates dynamically as speech occurs.
