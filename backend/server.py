import os
from fastapi import FastAPI, HTTPException, Depends, BackgroundTasks, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from typing import Dict, List, Optional, Any, Union
from datetime import datetime, timedelta
import asyncio
import json
import re
import logging
from motor.motor_asyncio import AsyncIOMotorClient
from emergentintegrations.llm.chat import LlmChat, UserMessage
import httpx
from langchain.text_splitter import RecursiveCharacterTextSplitter
import uuid

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# MongoDB client
client = None
database = None

# Global HTTP client for API requests
http_client = httpx.AsyncClient()

# API configurations
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
SERPAPI_API_KEY = os.getenv("SERPAPI_API_KEY")
BRAVE_API_KEY = os.getenv("BRAVE_API_KEY")

# Pydantic Models
class TextInput(BaseModel):
    text: str = Field(..., min_length=1, max_length=5000, description="Text content to fact-check")
    title: str = Field(default="", max_length=200, description="Optional title for the content")

class FactCheckResult(BaseModel):
    id: str
    original_text: str
    title: str
    facts: List[Dict[str, Any]]
    overall_confidence: float
    processing_time: float
    timestamp: datetime
    sources_count: int

class SearchResult(BaseModel):
    title: str
    url: str
    snippet: str
    source: str
    relevance_score: float = 0.0

class FactAnalysis(BaseModel):
    sentence: str
    status: str  # "verified", "inaccurate", "outdated", "unverifiable"
    confidence: float
    evidence: List[SearchResult]
    contradictory_evidence: List[SearchResult]
    explanation: str

# FastAPI app initialization
app = FastAPI(
    title="FactProof - Real-Time Fact Checker",
    description="AI-powered fact-checking for content creators",
    version="1.0.0"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(GZipMiddleware, minimum_size=1000)

# Database connection
@app.on_event("startup")
async def startup_db_client():
    global client, database
    try:
        mongo_url = os.getenv("MONGO_URL", "mongodb://mongo:27017/app_db")
        client = AsyncIOMotorClient(mongo_url)
        database = client.factproof_db
        await database.command("ping")
        logger.info("Successfully connected to MongoDB")
    except Exception as e:
        logger.error(f"Failed to connect to MongoDB: {e}")

@app.on_event("shutdown")
async def shutdown_db_client():
    global client
    if client:
        client.close()

# Search API Integration Classes
class SerpAPIIntegration:
    def __init__(self):
        self.api_key = SERPAPI_API_KEY
        self.base_url = "https://serpapi.com/search"

    async def search_web(self, query: str, num_results: int = 5) -> List[SearchResult]:
        if not self.api_key:
            return []
        
        params = {
            "engine": "google",
            "q": query,
            "api_key": self.api_key,
            "num": num_results,
            "hl": "en",
            "gl": "us"
        }
        
        try:
            response = await http_client.get(self.base_url, params=params, timeout=10.0)
            if response.status_code == 200:
                data = response.json()
                results = []
                
                for result in data.get("organic_results", [])[:num_results]:
                    results.append(SearchResult(
                        title=result.get("title", ""),
                        url=result.get("link", ""),
                        snippet=result.get("snippet", ""),
                        source="SerpAPI",
                        relevance_score=0.8
                    ))
                
                return results
            else:
                logger.warning(f"SerpAPI returned status {response.status_code}")
                return []
        except Exception as e:
            logger.error(f"SerpAPI search failed: {e}")
            return []

class BraveSearchIntegration:
    def __init__(self):
        self.api_key = BRAVE_API_KEY
        self.base_url = "https://api.search.brave.com/res/v1/web/search"

    async def search_web(self, query: str, num_results: int = 5) -> List[SearchResult]:
        if not self.api_key:
            return []
        
        headers = {
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "X-Subscription-Token": self.api_key
        }
        
        params = {
            "q": query,
            "count": num_results,
            "search_lang": "en",
            "country": "US",
            "safesearch": "moderate"
        }
        
        try:
            response = await http_client.get(self.base_url, headers=headers, params=params, timeout=10.0)
            if response.status_code == 200:
                data = response.json()
                results = []
                
                for result in data.get("web", {}).get("results", [])[:num_results]:
                    results.append(SearchResult(
                        title=result.get("title", ""),
                        url=result.get("url", ""),
                        snippet=result.get("description", ""),
                        source="Brave Search",
                        relevance_score=0.8
                    ))
                
                return results
            else:
                logger.warning(f"Brave Search returned status {response.status_code}")
                return []
        except Exception as e:
            logger.error(f"Brave Search failed: {e}")
            return []

# Fact Checking Service
class FactCheckingService:
    def __init__(self):
        self.serpapi = SerpAPIIntegration()
        self.brave_search = BraveSearchIntegration()
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=200,
            chunk_overlap=50,
            separators=[". ", "! ", "? ", "\n", ". "]
        )
        
        # Initialize Gemini chat
        if GEMINI_API_KEY:
            try:
                self.gemini_chat = LlmChat(
                    api_key=GEMINI_API_KEY,
                    session_id=f"fact-check-{uuid.uuid4()}",
                    system_message="You are a precise fact-checking assistant. Analyze the provided information and determine if claims are accurate, inaccurate, outdated, or unverifiable. Be objective and concise."
                ).with_model("gemini", "gemini-2.0-flash")
            except Exception as e:
                logger.error(f"Failed to initialize Gemini: {e}")
                self.gemini_chat = None
        else:
            self.gemini_chat = None

    def extract_factual_sentences(self, text: str) -> List[str]:
        """Extract sentences that contain factual claims."""
        sentences = self.text_splitter.split_text(text)
        factual_sentences = []
        
        # Patterns that indicate factual content
        factual_patterns = [
            r'\b\d{4}\b',  # Years
            r'\b\d+%\b',   # Percentages
            r'\b\d+\s*(million|billion|thousand)\b',  # Large numbers
            r'\bis\b|\bare\b|\bwas\b|\bwere\b',  # Definitive statements
            r'\baccording to\b|\bstudies show\b|\bresearch indicates\b',  # Source references
        ]
        
        for sentence in sentences:
            sentence = sentence.strip()
            if len(sentence) > 20:  # Filter very short sentences
                # Check if sentence contains factual indicators
                if any(re.search(pattern, sentence, re.IGNORECASE) for pattern in factual_patterns):
                    factual_sentences.append(sentence)
                elif len(sentence.split()) > 5:  # Include longer sentences that might be factual
                    factual_sentences.append(sentence)
        
        return list(set(factual_sentences))  # Remove duplicates

    async def search_for_evidence(self, claim: str) -> tuple[List[SearchResult], List[SearchResult]]:
        """Search for both supporting and contradictory evidence."""
        # Create search queries
        supporting_query = f'"{claim}"'
        contradictory_query = f"{claim} false debunked myth"
        
        # Perform searches concurrently
        tasks = [
            self.serpapi.search_web(supporting_query, 3),
            self.brave_search.search_web(supporting_query, 3),
            self.serpapi.search_web(contradictory_query, 2),
            self.brave_search.search_web(contradictory_query, 2),
        ]
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Combine supporting evidence
        supporting_evidence = []
        for i in [0, 1]:  # First two results are supporting
            if not isinstance(results[i], Exception):
                supporting_evidence.extend(results[i])
        
        # Combine contradictory evidence
        contradictory_evidence = []
        for i in [2, 3]:  # Last two results are contradictory
            if not isinstance(results[i], Exception):
                contradictory_evidence.extend(results[i])
        
        return supporting_evidence, contradictory_evidence

    async def analyze_claim_with_ai(self, claim: str, evidence: List[SearchResult], contradictory: List[SearchResult]) -> tuple[str, float, str]:
        """Use Gemini to analyze the claim and evidence."""
        if not self.gemini_chat:
            # Fallback analysis without AI
            if len(evidence) > len(contradictory) * 2:
                return "verified", 0.7, "More supporting evidence found than contradictory"
            elif len(contradictory) > len(evidence):
                return "inaccurate", 0.6, "Contradictory evidence found"
            else:
                return "unverifiable", 0.3, "Insufficient evidence"
        
        try:
            # Prepare evidence summary
            evidence_text = "\n".join([f"- {e.title}: {e.snippet}" for e in evidence[:3]])
            contradictory_text = "\n".join([f"- {c.title}: {c.snippet}" for c in contradictory[:3]])
            
            prompt = f"""
Analyze this claim: "{claim}"

Supporting Evidence:
{evidence_text}

Contradictory Evidence:
{contradictory_text}

Based on this evidence, classify the claim as:
1. "verified" - Clearly supported by reliable evidence
2. "inaccurate" - Contradicted by reliable evidence  
3. "outdated" - Was true but may no longer be current
4. "unverifiable" - Insufficient reliable evidence

Respond with JSON format:
{{"status": "status", "confidence": 0.8, "explanation": "brief explanation"}}
"""
            
            message = UserMessage(text=prompt)
            response = await self.gemini_chat.send_message(message)
            response_text = str(response).strip()
            
            # Try to parse JSON response
            try:
                # Extract JSON from response
                json_match = re.search(r'\{.*\}', response_text, re.DOTALL)
                if json_match:
                    result = json.loads(json_match.group())
                    return result.get("status", "unverifiable"), result.get("confidence", 0.5), result.get("explanation", "AI analysis completed")
            except json.JSONDecodeError:
                pass
            
            # Fallback if JSON parsing fails
            if "verified" in response_text.lower():
                return "verified", 0.8, "AI analysis suggests claim is verified"
            elif "inaccurate" in response_text.lower() or "false" in response_text.lower():
                return "inaccurate", 0.7, "AI analysis suggests claim is inaccurate"
            elif "outdated" in response_text.lower():
                return "outdated", 0.6, "AI analysis suggests claim may be outdated"
            else:
                return "unverifiable", 0.4, "AI analysis inconclusive"
                
        except Exception as e:
            logger.error(f"Gemini analysis failed: {e}")
            # Fallback to simple heuristic
            evidence_score = len(evidence) * 0.3
            contradictory_score = len(contradictory) * 0.4
            
            if evidence_score > contradictory_score and evidence_score > 0.6:
                return "verified", evidence_score, "Evidence analysis suggests verification"
            elif contradictory_score > evidence_score:
                return "inaccurate", contradictory_score, "Contradictory evidence found"
            else:
                return "unverifiable", 0.3, "Insufficient evidence for determination"

    async def fact_check_text(self, text: str, title: str = "") -> FactCheckResult:
        """Main fact-checking function."""
        start_time = asyncio.get_event_loop().time()
        
        # Extract factual sentences
        factual_sentences = self.extract_factual_sentences(text)
        
        if not factual_sentences:
            return FactCheckResult(
                id=str(uuid.uuid4()),
                original_text=text,
                title=title,
                facts=[],
                overall_confidence=0.0,
                processing_time=0.1,
                timestamp=datetime.utcnow(),
                sources_count=0
            )
        
        # Analyze each factual sentence
        fact_analyses = []
        total_sources = 0
        
        for sentence in factual_sentences[:10]:  # Limit to first 10 sentences
            evidence, contradictory = await self.search_for_evidence(sentence)
            status, confidence, explanation = await self.analyze_claim_with_ai(sentence, evidence, contradictory)
            
            total_sources += len(evidence) + len(contradictory)
            
            fact_analyses.append(FactAnalysis(
                sentence=sentence,
                status=status,
                confidence=confidence,
                evidence=evidence[:3],  # Limit to top 3
                contradictory_evidence=contradictory[:2],  # Limit to top 2
                explanation=explanation
            ))
        
        # Calculate overall confidence
        if fact_analyses:
            overall_confidence = sum(fact.confidence for fact in fact_analyses) / len(fact_analyses)
        else:
            overall_confidence = 0.0
        
        processing_time = asyncio.get_event_loop().time() - start_time
        
        result = FactCheckResult(
            id=str(uuid.uuid4()),
            original_text=text,
            title=title,
            facts=[fact.dict() for fact in fact_analyses],
            overall_confidence=overall_confidence,
            processing_time=processing_time,
            timestamp=datetime.utcnow(),
            sources_count=total_sources
        )
        
        # Store in database
        try:
            await database.fact_checks.insert_one(result.dict())
        except Exception as e:
            logger.error(f"Failed to save to database: {e}")
        
        return result

# Initialize fact checking service
fact_checker = FactCheckingService()

# API Routes
@app.get("/api/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow(),
        "services": {
            "gemini": GEMINI_API_KEY is not None,
            "serpapi": SERPAPI_API_KEY is not None,
            "brave_search": BRAVE_API_KEY is not None,
            "database": database is not None
        }
    }

@app.post("/api/fact-check", response_model=FactCheckResult)
async def fact_check_endpoint(input_data: TextInput, background_tasks: BackgroundTasks):
    """Main fact-checking endpoint."""
    try:
        result = await fact_checker.fact_check_text(input_data.text, input_data.title)
        return result
    except Exception as e:
        logger.error(f"Fact-checking failed: {e}")
        raise HTTPException(status_code=500, detail=f"Fact-checking failed: {str(e)}")

@app.get("/api/fact-check/{check_id}")
async def get_fact_check(check_id: str):
    """Retrieve a specific fact-check result."""
    try:
        result = await database.fact_checks.find_one({"id": check_id})
        if result:
            result["_id"] = str(result["_id"])  # Convert ObjectId to string
            return result
        else:
            raise HTTPException(status_code=404, detail="Fact-check result not found")
    except Exception as e:
        logger.error(f"Failed to retrieve fact-check: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve fact-check")

@app.get("/api/fact-checks")
async def list_fact_checks(limit: int = 10, skip: int = 0):
    """List recent fact-check results."""
    try:
        cursor = database.fact_checks.find().sort("timestamp", -1).skip(skip).limit(limit)
        results = []
        async for doc in cursor:
            doc["_id"] = str(doc["_id"])
            results.append(doc)
        return {"results": results}
    except Exception as e:
        logger.error(f"Failed to list fact-checks: {e}")
        raise HTTPException(status_code=500, detail="Failed to list fact-checks")

# Error handlers
@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "error": True,
            "message": "Internal server error",
            "timestamp": datetime.utcnow().isoformat()
        }
    )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)