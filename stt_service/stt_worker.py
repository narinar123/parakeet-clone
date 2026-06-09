import asyncio
import json
import logging
import numpy as np
import websockets
from faster_whisper import WhisperModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("stt_worker")

# Configuration
PORT = 8001
FASTAPI_BACKEND_URL = "ws://localhost:8000/ws/session"

# Initialize faster-whisper model
# Using 'small' or 'tiny' to balance accuracy, speed, and CPU/GPU memory footprint
logger.info("Loading Whisper Model...")
try:
    # Set CPU thread limit to avoid resource choking
    whisper_model = WhisperModel("tiny.en", device="cpu", compute_type="int8", cpu_threads=4)
    logger.info("Whisper model loaded successfully.")
except Exception as e:
    logger.error(f"Failed to load Whisper Model: {e}")
    whisper_model = None

class STTSession:
    def __init__(self, session_id: str):
        self.session_id = session_id
        self.audio_buffer = bytearray()
        self.sample_rate = 16000  # 16kHz standard
        self.channels = 1         # Mono
        self.bytes_per_sample = 2  # 16-bit PCM (int16)
        self.backend_ws = None
        self.silence_threshold = 500  # RMS value below which audio is considered silence
        self.silence_counter = 0
        self.speech_started = False
        self.speech_buffer = bytearray()

    async def connect_backend(self):
        backend_uri = f"{FASTAPI_BACKEND_URL}/{self.session_id}"
        logger.info(f"Connecting to FastAPI backend: {backend_uri}")
        try:
            self.backend_ws = await websockets.connect(backend_uri)
            logger.info("Connected to backend successfully.")
        except Exception as e:
            logger.error(f"Failed to connect to backend: {e}")

    async def process_audio_chunk(self, chunk: bytes):
        if not whisper_model:
            logger.error("Whisper model not initialized. Skipping transcription.")
            return

        self.audio_buffer.extend(chunk)
        
        # We need enough data to inspect RMS (at least 3200 bytes or 100ms)
        if len(self.audio_buffer) >= 3200:
            # Convert to numpy array to calculate volume/energy
            audio_np = np.frombuffer(self.audio_buffer, dtype=np.int16)
            rms = np.sqrt(np.mean(audio_np.astype(float)**2))
            
            # Simple volume activity detection (VAD)
            if rms > self.silence_threshold:
                if not self.speech_started:
                    logger.info("Speech detected, starting recording chunk...")
                    self.speech_started = True
                self.speech_buffer.extend(self.audio_buffer)
                self.silence_counter = 0
            else:
                if self.speech_started:
                    self.silence_counter += 1
                    # If silence is longer than ~1 second (10 chunks of 100ms)
                    if self.silence_counter > 10:
                        logger.info("Silence detected. Transcribing speech segment...")
                        await self.transcribe_segment()
                        self.speech_started = False
                        self.speech_buffer.clear()
            
            # Reset audio buffer
            self.audio_buffer.clear()

    async def transcribe_segment(self):
        if len(self.speech_buffer) < 16000: # Less than 0.5s of audio
            return
            
        try:
            # Convert speech buffer to float32 normalized for whisper
            audio_np = np.frombuffer(self.speech_buffer, dtype=np.int16).astype(np.float32) / 32768.0
            
            # Transcribe audio segment
            segments, info = whisper_model.transcribe(audio_np, beam_size=5)
            transcribed_text = " ".join([segment.text for segment in segments]).strip()
            
            if transcribed_text:
                logger.info(f"Transcribed: '{transcribed_text}' (probability: {info.language_probability:.2f})")
                
                # Send to FastAPI Backend
                if self.backend_ws:
                    payload = {
                        "type": "transcript",
                        "text": transcribed_text,
                        "speaker": "interviewer"
                    }
                    await self.backend_ws.send(json.dumps(payload))
            
        except Exception as e:
            logger.error(f"Error during Whisper transcription: {e}")

    async def close(self):
        if self.backend_ws:
            await self.backend_ws.close()

async def ws_handler(websocket, path):
    # Path is expected to be /ws/stt/{session_id}
    parts = path.strip("/").split("/")
    if len(parts) < 2 or parts[0] != "stt":
        logger.error(f"Invalid path requested: {path}")
        await websocket.close(1008, "Invalid path")
        return

    session_id = parts[1]
    logger.info(f"New STT worker connection for session: {session_id}")
    
    session = STTSession(session_id)
    await session.connect_backend()

    try:
        async for message in websocket:
            if isinstance(message, bytes):
                await session.process_audio_chunk(message)
            else:
                # Handle settings or manual signals
                try:
                    data = json.loads(message)
                    if data.get("type") == "flush":
                        await session.transcribe_segment()
                        session.speech_started = False
                        session.speech_buffer.clear()
                except Exception as e:
                    logger.error(f"Error handling text message in STT worker: {e}")
    except websockets.exceptions.ConnectionClosed:
        logger.info(f"STT connection closed for session {session_id}")
    finally:
        await session.close()

async def main():
    logger.info(f"Starting STT WebSocket service on port {PORT}...")
    async with websockets.serve(ws_handler, "0.0.0.0", PORT, max_size=10*1024*1024):
        await asyncio.Future()  # run forever

if __name__ == "__main__":
    asyncio.run(main())
