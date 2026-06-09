import json
import logging
from typing import Dict, Set
from fastapi import WebSocket
from app.services.llm_router import llm_router
from app.services.ocr_service import ocr_service

logger = logging.getLogger("websocket_manager")

class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, Set[WebSocket]] = {}
        self.session_context: Dict[str, Dict[str, any]] = {}

    async def connect(self, websocket: WebSocket, session_id: str):
        await websocket.accept()
        if session_id not in self.active_connections:
            self.active_connections[session_id] = set()
            self.session_context[session_id] = {
                "history": [],
                "ocr_context": ""
            }
        self.active_connections[session_id].add(websocket)
        logger.info(f"Client connected to session {session_id}. Active: {len(self.active_connections[session_id])}")

    def disconnect(self, websocket: WebSocket, session_id: str):
        if session_id in self.active_connections:
            self.active_connections[session_id].discard(websocket)
            if not self.active_connections[session_id]:
                del self.active_connections[session_id]
                if session_id in self.session_context:
                    del self.session_context[session_id]
        logger.info(f"Client disconnected from session {session_id}")

    async def broadcast_to_session(self, session_id: str, message: dict):
        if session_id in self.active_connections:
            for connection in self.active_connections[session_id]:
                try:
                    await connection.send_text(json.dumps(message))
                except Exception as e:
                    logger.error(f"Error sending message to connection: {e}")

    def is_question(self, text: str) -> bool:
        """Heuristics to determine if a transcript segment contains an interview question."""
        text_clean = text.strip().lower()
        if not text_clean:
            return False
            
        # 1. Ends with a question mark
        if text_clean.endswith("?"):
            return True
            
        # 2. Key phrases/words at start of the sentence
        question_starters = [
            "how do", "how can", "how would", "what is", "what are", "what do", "what can",
            "why did", "why do", "why would", "can you", "could you", "describe a", "tell me",
            "explain how", "how to", "design a", "write a", "implement a"
        ]
        for starter in question_starters:
            if text_clean.startswith(starter):
                return True
                
        # 3. Contain interview query tokens
        interview_keywords = ["your background", "your experience", "tell me about", "walk me through"]
        for kw in interview_keywords:
            if kw in text_clean:
                return True
                
        return False

    async def handle_message(self, session_id: str, raw_data: str):
        try:
            data = json.loads(raw_data)
        except json.JSONDecodeError:
            logger.error("Failed to parse websocket message as JSON")
            return

        msg_type = data.get("type")
        
        if msg_type == "transcript":
            # Real-time speech transcription segment
            text = data.get("text", "")
            logger.info(f"[{session_id}] Transcript: {text}")
            
            # Broadcast transcript back to all components
            await self.broadcast_to_session(session_id, {
                "type": "transcript_update",
                "text": text,
                "speaker": data.get("speaker", "interviewer")
            })

            # Check if this transcript looks like a question to trigger the copilot LLM automatically
            if self.is_question(text):
                logger.info(f"[{session_id}] Question detected. Triggering AI copilot.")
                await self.trigger_copilot(session_id, text)

        elif msg_type == "ocr":
            # Screen OCR screenshot payload
            base64_str = data.get("base64", "")
            
            if base64_str:
                logger.info(f"[{session_id}] Screenshot payload received. Executing OCR...")
                # Process the image to extract text
                ocr_text = ocr_service.process_screenshot(base64_str)
            else:
                # Fallback to direct text if no screenshot image provided
                ocr_text = data.get("text", "")
                
            self.session_context[session_id]["ocr_context"] = ocr_text
            logger.info(f"[{session_id}] OCR context updated: {len(ocr_text)} chars")
            
            # Broadcast OCR update back to dashboard
            await self.broadcast_to_session(session_id, {
                "type": "ocr_update",
                "text": ocr_text
            })

        elif msg_type == "trigger_llm":
            # Manual trigger request from frontend
            question = data.get("text", "")
            logger.info(f"[{session_id}] Manual copilot trigger requested: {question}")
            await self.trigger_copilot(session_id, question)

    async def trigger_copilot(self, session_id: str, question: str):
        # Retrieve context from session
        ocr_text = self.session_context.get(session_id, {}).get("ocr_context", "")
        
        # Combine question with screen OCR context if available
        full_query = question
        if ocr_text:
            full_query = f"{question}\n\nAdditional Screen/Code Context:\n{ocr_text}"

        # Broadcast that response is starting
        await self.broadcast_to_session(session_id, {
            "type": "llm_start",
            "question": question
        })

        try:
            # Stream response back
            response_buffer = []
            async for chunk in llm_router.get_response_stream(full_query):
                response_buffer.append(chunk)
                await self.broadcast_to_session(session_id, {
                    "type": "llm_chunk",
                    "chunk": chunk
                })
            
            full_response = "".join(response_buffer)
            self.session_context[session_id]["history"].append({
                "question": question,
                "answer": full_response
            })
            
            await self.broadcast_to_session(session_id, {
                "type": "llm_end",
                "full_response": full_response
            })
        except Exception as e:
            logger.error(f"Error during copilot generation: {e}")
            await self.broadcast_to_session(session_id, {
                "type": "llm_error",
                "message": str(e)
            })

manager = ConnectionManager()
