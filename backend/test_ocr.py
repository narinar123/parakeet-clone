import io
import base64
import asyncio
import websockets
import json
from PIL import Image, ImageDraw

def generate_test_image_base64() -> str:
    """Creates a simple 200x100 PNG image with sample code text and returns its base64 string."""
    # Create a new RGB image with light background
    img = Image.new('RGB', (400, 100), color=(30, 30, 30))
    d = ImageDraw.Draw(img)
    
    # Write a mock coding question line on the image (using default font)
    # We will write basic code text
    d.text((20, 20), "class Solution:", fill=(255, 255, 255))
    d.text((40, 45), "def lengthOfLongestSubstring(s: str) -> int:", fill=(160, 220, 255))
    d.text((60, 70), "    # Test comment", fill=(100, 200, 100))
    
    # Save to buffer
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    img_bytes = buffer.getvalue()
    
    # Encode to base64
    return base64.b64encode(img_bytes).decode('utf-8')

async def run_ocr_test():
    uri = "ws://localhost:8000/ws/session/ocr_test_session"
    print("Generating mock screenshot base64 image...")
    base64_img = generate_test_image_base64()
    
    print(f"Connecting to websocket session: {uri}...")
    try:
        async with websockets.connect(uri) as websocket:
            print("Connected successfully!")
            
            # Send screenshot base64 payload to websocket
            payload = {
                "type": "ocr",
                "base64": base64_img
            }
            print("Sending base64 image screenshot over socket...")
            await websocket.send(json.dumps(payload))
            await asyncio.sleep(0.5)

            # Receive the OCR extraction broadcast
            response_raw = await websocket.recv()
            response = json.loads(response_raw)
            print("\n--- Broadcasted OCR Extracted Context ---")
            print(response.get("text"))
            print("-----------------------------------------\n")
            
            # Send a question segment that triggers the LLM
            trigger_payload = {
                "type": "transcript",
                "text": "What is the time complexity of the solution visible on my screen?",
                "speaker": "interviewer"
            }
            print("Sending question segment...")
            await websocket.send(json.dumps(trigger_payload))
            
            # Stream the LLM response
            print("\n--- Receiving AI Suggestion Stream ---")
            while True:
                try:
                    msg = await asyncio.wait_for(websocket.recv(), timeout=5.0)
                    resp = json.loads(msg)
                    msg_type = resp.get("type")
                    
                    if msg_type == "llm_chunk":
                        print(resp.get("chunk"), end="", flush=True)
                    elif msg_type == "llm_end":
                        print("\n\n--- Stream Completed ---")
                        break
                    elif msg_type == "llm_error":
                        print(f"\nError: {resp.get('message')}")
                        break
                except asyncio.TimeoutError:
                    print("\nTimeout: Stream ended abruptly.")
                    break

    except Exception as e:
        print(f"OCR Test connection failed: {e}")
        print("Please make sure your FastAPI server is running locally on port 8000.")

if __name__ == "__main__":
    asyncio.run(run_ocr_test())
