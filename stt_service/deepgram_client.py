import asyncio
import json
import logging
import os
import websockets
from deepgram import (
    DeepgramClient,
    LiveTranscriptionEvents,
    LiveOptions,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("deepgram_client")

# Port for receiving local audio from Tauri
PORT = 8002
FASTAPI_BACKEND_URL = "ws://localhost:8000/ws/session"

class DeepgramSTTWorker:
    def __init__(self, session_id: str):
        self.session_id = session_id
        self.backend_ws = None
        self.deepgram_api_key = os.environ.get("DEEPGRAM_API_KEY", "")
        self.dg_connection = None

    async def connect_backend(self):
        backend_uri = f"{FASTAPI_BACKEND_URL}/{self.session_id}"
        logger.info(f"Connecting to FastAPI backend: {backend_uri}")
        try:
            self.backend_ws = await websockets.connect(backend_uri)
            logger.info("Connected to backend successfully.")
        except Exception as e:
            logger.error(f"Failed to connect to backend: {e}")

    async def start_deepgram(self):
        if not self.deepgram_api_key:
            logger.error("DEEPGRAM_API_KEY is not set. Deepgram STT cannot run.")
            return False

        try:
            # Initialize Deepgram SDK
            deepgram = DeepgramClient(self.deepgram_api_key)
            self.dg_connection = deepgram.listen.live.v("1")

            # Define event listeners
            def on_message(self_dg, result, **kwargs):
                sentence = result.channel.alternatives[0].transcript
                if len(sentence) == 0:
                    return
                
                # If result is final
                is_final = result.is_final
                logger.info(f"[Deepgram Live] Text: {sentence} (final={is_final})")
                
                # Send to FastAPI backend
                if self.backend_ws and is_final:
                    payload = {
                        "type": "transcript",
                        "text": sentence,
                        "speaker": "interviewer"
                    }
                    # Send async task inside thread safe loop
                    asyncio.run_coroutine_threadsafe(
                        self.backend_ws.send(json.dumps(payload)),
                        loop
                    )

            def on_error(self_dg, error, **kwargs):
                logger.error(f"Deepgram Error: {error}")

            self.dg_connection.on(LiveTranscriptionEvents.Transcript, on_message)
            self.dg_connection.on(LiveTranscriptionEvents.Error, on_error)

            # Define connection options
            options = LiveOptions(
                model="nova-2-phonecall",
                language="en-US",
                encoding="linear16",
                channels=1,
                sample_rate=16000,
                interim_results=False,
                utterance_end_ms="1000",
                vad_events=True
            )

            logger.info("Starting Deepgram live stream connection...")
            self.dg_connection.start(options)
            return True

        except Exception as e:
            logger.error(f"Could not initialize Deepgram client: {e}")
            return False

    async def send_audio_chunk(self, chunk: bytes):
        if self.dg_connection:
            # Send binary raw audio block to Deepgram
            self.dg_connection.send(chunk)

    async def close(self):
        if self.dg_connection:
            self.dg_connection.finish()
            logger.info("Deepgram connection closed.")
        if self.backend_ws:
            await self.backend_ws.close()

async def ws_handler(websocket, path):
    parts = path.strip("/").split("/")
    if len(parts) < 2 or parts[0] != "stt":
        await websocket.close(1008, "Invalid path")
        return

    session_id = parts[1]
    logger.info(f"New Deepgram STT worker connection for session: {session_id}")
    
    worker = DeepgramSTTWorker(session_id)
    await worker.connect_backend()
    
    success = await worker.start_deepgram()
    if not success:
        await websocket.close(1011, "Deepgram initialization failed (Check API Key)")
        return

    try:
        async for message in websocket:
            if isinstance(message, bytes):
                await worker.send_audio_chunk(message)
    except websockets.exceptions.ConnectionClosed:
        logger.info(f"Deepgram connection closed for session {session_id}")
    finally:
        await worker.close()

async def main():
    global loop
    loop = asyncio.get_running_loop()
    logger.info(f"Starting Deepgram STT service on port {PORT}...")
    async with websockets.serve(ws_handler, "0.0.0.0", PORT, max_size=10*1024*1024):
        await asyncio.Future()

if __name__ == "__main__":
    asyncio.run(main())
