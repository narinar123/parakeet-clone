import io
import base64
import logging
from PIL import Image
from app.config import settings

logger = logging.getLogger("ocr_service")

class OCRService:
    def parse_base64_image(self, base64_str: str) -> Image.Image:
        """Decodes base64 string into a PIL Image."""
        # Remove data url prefix if present (e.g. "data:image/png;base64,")
        if "," in base64_str:
            base64_str = base64_str.split(",")[1]
            
        img_bytes = base64.b64decode(base64_str)
        return Image.open(io.BytesIO(img_bytes))

    def extract_text_local(self, pil_image: Image.Image) -> str:
        """Attempts to extract text using pytesseract locally."""
        try:
            import pytesseract
            # Check if tesseract binary is accessible, else throws TesseractNotFoundError
            text = pytesseract.image_to_string(pil_image)
            return text.strip()
        except Exception as e:
            logger.warning(f"Local Tesseract OCR failed (Tesseract binary may not be installed): {e}")
            raise e

    def extract_text_vision(self, base64_str: str) -> str:
        """Sends screenshot to OpenAI GPT-4o Vision API for text extraction."""
        if not settings.OPENAI_API_KEY:
            logger.warning("No OpenAI API key configured. Vision OCR fallback skipped.")
            return ""

        # Remove prefix if present before building API payload
        if "," in base64_str:
            base64_str = base64_str.split(",")[1]

        try:
            from openai import OpenAI
            client = OpenAI(api_key=settings.OPENAI_API_KEY)
            
            # Request text/code extraction from base64 screenshot
            response = client.chat.completions.create(
                model="gpt-4o",
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text", 
                                "text": "Extract all code blocks, programming questions, and technical context from this screenshot. Do not explain, just output the raw extracted code and text."
                            },
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{base64_str}"
                                }
                            }
                        ]
                    }
                ],
                max_tokens=1000
            )
            extracted_text = response.choices[0].message.content
            return extracted_text.strip() if extracted_text else ""
        except Exception as e:
            logger.error(f"OpenAI Vision OCR API call failed: {e}")
            return ""

    def process_screenshot(self, base64_str: str) -> str:
        """
        Coordinates screenshot parsing. 
        Attempts local Tesseract first, falls back to OpenAI GPT-4o Vision, 
        and returns mock code as a final fallback.
        """
        if not base64_str or len(base64_str.strip()) < 50:
            return ""

        # Decode image
        try:
            pil_image = self.parse_base64_image(base64_str)
        except Exception as e:
            logger.error(f"Failed to parse base64 image: {e}")
            return "Error: Invalid image payload"

        # 1. Try local tesseract
        try:
            logger.info("Attempting local Tesseract OCR...")
            extracted_text = self.extract_text_local(pil_image)
            if extracted_text:
                logger.info(f"Local OCR succeeded: {len(extracted_text)} chars extracted.")
                return extracted_text
        except Exception:
            # Catch all local failures and attempt fallback
            pass

        # 2. Try OpenAI Vision API
        if settings.OPENAI_API_KEY:
            logger.info("Falling back to OpenAI Vision API...")
            extracted_text = self.extract_text_vision(base64_str)
            if extracted_text:
                logger.info(f"Vision API OCR succeeded: {len(extracted_text)} chars extracted.")
                return extracted_text

        # 3. Final Mock Fallback for local testing/dev offline
        logger.warning("All OCR systems offline or keys missing. Returning sandbox mock code.")
        mock_extracted_code = (
            "// [SANDBOX OCR FALLBACK]\n"
            "// Screen capture detected LeetCode window context.\n"
            "class Solution {\n"
            "public:\n"
            "    int lengthOfLongestSubstring(string s) {\n"
            "        vector<int> m(256, -1);\n"
            "        int left = -1, res = 0;\n"
            "        for (int i = 0; i < s.length(); i++) {\n"
            "            left = max(left, m[s[i]]);\n"
            "            m[s[i]] = i;\n"
            "            res = max(res, i - left);\n"
            "        }\n"
            "        return res;\n"
            "    }\n"
            "};"
        )
        return mock_extracted_code

ocr_service = OCRService()
