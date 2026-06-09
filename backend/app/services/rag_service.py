import io
import logging
from typing import List, Dict, Any
from PyPDF2 import PdfReader
from qdrant_client import QdrantClient
from qdrant_client.http import models
from qdrant_client.http.exceptions import UnexpectedResponse
from langchain_text_splitters import RecursiveCharacterTextSplitter
from app.config import settings

# Configure logger
logger = logging.getLogger("rag_service")
logging.basicConfig(level=logging.INFO)

class RAGService:
    def __init__(self):
        self.qdrant_client = QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)
        self.collection_name = settings.QDRANT_COLLECTION
        self.splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
        self._initialize_collection()

    def _initialize_collection(self):
        try:
            # We will use 1536 dimension for OpenAI text-embedding-3-small or text-embedding-ada-002.
            # If no API key, we will store 1536 float elements using dummy embeddings.
            self.qdrant_client.recreate_collection(
                collection_name=self.collection_name,
                vectors_config=models.VectorParams(size=1536, distance=models.Distance.COSINE),
            )
            logger.info(f"Initialized Qdrant collection: {self.collection_name}")
        except Exception as e:
            logger.error(f"Failed to initialize Qdrant collection: {e}")

    def extract_text_from_pdf(self, pdf_bytes: bytes) -> str:
        pdf_file = io.BytesIO(pdf_bytes)
        reader = PdfReader(pdf_file)
        text = ""
        for page in reader.pages:
            content = page.extract_text()
            if content:
                text += content + "\n"
        return text

    def _get_embedding(self, text: str) -> List[float]:
        # Fallback dummy embedding if OpenAI API key is missing
        if not settings.OPENAI_API_KEY:
            # Generate deterministic dummy vector based on hash or content size
            import hashlib
            h = hashlib.md5(text.encode('utf-8')).hexdigest()
            # Generate a 1536 array of floats derived from the hash
            vector = []
            for i in range(1536):
                val = int(h[i % len(h)], 16) / 15.0
                vector.append(val - 0.5)
            return vector

        try:
            from openai import OpenAI
            client = OpenAI(api_key=settings.OPENAI_API_KEY)
            response = client.embeddings.create(
                input=[text.replace("\n", " ")],
                model="text-embedding-3-small"
            )
            return response.data[0].embedding
        except Exception as e:
            logger.error(f"OpenAI embedding generation failed: {e}. Falling back to dummy vector.")
            # Fall back to dummy vector
            return [0.0] * 1536

    def ingest_document(self, text: str, doc_name: str = "resume.pdf") -> int:
        chunks = self.splitter.split_text(text)
        points = []
        for i, chunk in enumerate(chunks):
            embedding = self._get_embedding(chunk)
            points.append(
                models.PointStruct(
                    id=i,
                    vector=embedding,
                    payload={"text": chunk, "source": doc_name, "chunk_id": i}
                )
            )
        
        if points:
            self.qdrant_client.upsert(
                collection_name=self.collection_name,
                wait=True,
                points=points
            )
            logger.info(f"Ingested {len(points)} chunks from {doc_name} into Qdrant.")
        return len(points)

    def query_context(self, query: str, limit: int = 3) -> str:
        if not query.strip():
            return ""

        # Simple keyword fallback search if OpenAI key is missing to ensure context matches correctly
        if not settings.OPENAI_API_KEY:
            try:
                # Retrieve all points to do a keyword fallback scan
                scroll_res = self.qdrant_client.scroll(
                    collection_name=self.collection_name,
                    limit=100,
                    with_payload=True,
                    with_vectors=False
                )
                points = scroll_res[0]
                if not points:
                    return ""
                
                # Rank points based on simple word overlaps
                query_words = set(query.lower().split())
                matches = []
                for p in points:
                    payload = p.payload
                    if not payload or "text" not in payload:
                        continue
                    text = payload["text"]
                    overlap = len(query_words.intersection(set(text.lower().split())))
                    if overlap > 0:
                        matches.append((overlap, text))
                
                matches.sort(reverse=True, key=lambda x: x[0])
                retrieved = [m[1] for m in matches[:limit]]
                return "\n---\n".join(retrieved)
            except Exception as e:
                logger.error(f"Fallback keyword search failed: {e}")

        try:
            query_vector = self._get_embedding(query)
            search_result = self.qdrant_client.search(
                collection_name=self.collection_name,
                query_vector=query_vector,
                limit=limit
            )
            
            contexts = []
            for hit in search_result:
                if hit.payload and "text" in hit.payload:
                    contexts.append(hit.payload["text"])
            
            return "\n---\n".join(contexts)
        except Exception as e:
            logger.error(f"Qdrant search failed: {e}")
            return ""

# Initialize global instance
rag_service = RAGService()
