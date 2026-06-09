import asyncio
import websockets
import json

async def test_session():
    uri = "ws://localhost:8000/ws/session/test_session_123"
    print(f"Connecting to {uri}...")
    try:
        async with websockets.connect(uri) as websocket:
            print("Connected successfully!")
            
            # Send an OCR context update
            ocr_payload = {
                "type": "ocr",
                "text": "class Solution:\n    def twoSum(self, nums: List[int], target: int) -> List[int]:"
            }
            print(f"Sending OCR context: {ocr_payload['text'][:30]}...")
            await websocket.send(json.dumps(ocr_payload))
            await asyncio.sleep(0.5)

            # Send a question segment
            transcript_payload = {
                "type": "transcript",
                "text": "How can you optimize this solution to run in O(N) time complexity?",
                "speaker": "interviewer"
            }
            print(f"Sending transcript: '{transcript_payload['text']}'")
            await websocket.send(json.dumps(transcript_payload))

            # Receive the streamed response
            print("\n--- Receiving AI Streamed Answer ---")
            while True:
                try:
                    # Set a timeout in case stream finishes
                    msg = await asyncio.wait_for(websocket.recv(), timeout=5.0)
                    response = json.loads(msg)
                    msg_type = response.get("type")
                    
                    if msg_type == "llm_chunk":
                        print(response.get("chunk"), end="", flush=True)
                    elif msg_type == "llm_end":
                        print("\n\n--- Stream Completed ---")
                        break
                    elif msg_type == "llm_error":
                        print(f"\nError received: {response.get('message')}")
                        break
                except asyncio.TimeoutError:
                    print("\nTimeout: No data received for 5 seconds.")
                    break
    except Exception as e:
        print(f"Connection failed: {e}")

if __name__ == "__main__":
    asyncio.run(test_session())
