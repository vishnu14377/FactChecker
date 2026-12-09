import os
import re
import time
import asyncio
import json
import uuid
from datetime import datetime
from typing import Dict, List, Optional, Any
from contextlib import asynccontextmanager

from dotenv import load_dotenv

# Load backend/.env before importing database.py, which reads DATABASE_URL at import time.
load_dotenv()

import structlog  # noqa: E402
from fastapi import FastAPI, HTTPException, Depends, Request  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.middleware.gzip import GZipMiddleware  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from pydantic import BaseModel, Field, validator  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402
from slowapi import Limiter  # noqa: E402
from slowapi.util import get_remote_address  # noqa: E402
from slowapi.errors import RateLimitExceeded  # noqa: E402
import httpx  # noqa: E402
from google import genai  # noqa: E402
from google.genai import types as genai_types  # noqa: E402
from langchain_text_splitters import RecursiveCharacterTextSplitter  # noqa: E402

from database import SessionLocal, get_db, init_db, FactCheck, APIUsage  # noqa: E402

# Configure structured logging
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.processors.JSONRenderer()
    ],
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger()

# Configuration (empty values are treated as unset)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or None
GEMINI_MODEL = os.getenv("GEMINI_MODEL") or "gemini-2.0-flash"
SERPAPI_API_KEY = os.getenv("SERPAPI_API_KEY") or None
BRAVE_API_KEY = os.getenv("BRAVE_API_KEY") or None
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
MAX_TEXT_LENGTH = int(os.getenv("MAX_TEXT_LENGTH", "10000"))
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "60"))
DEFAULT_CORS_ORIGINS = "http://localhost:3000"


def parse_cors_origins(value: Optional[str]) -> List[str]:
    """Split a comma-separated CORS_ORIGINS value into a list of origins.

    A JSON list (the format earlier versions of .env.example used) is also accepted.
    """
    raw = (value or "").strip()
    if raw.startswith("["):
        try:
            items = json.loads(raw)
        except json.JSONDecodeError:
            items = []
        candidates = [str(item) for item in items] if isinstance(items, list) else []
    else:
        candidates = raw.split(",")
    origins = [origin.strip() for origin in candidates if origin.strip()]
    return origins or [DEFAULT_CORS_ORIGINS]


CORS_ORIGINS = parse_cors_origins(os.getenv("CORS_ORIGINS"))

GEMINI_SYSTEM_INSTRUCTION = """You are FactProof AI, a precise fact-checking assistant.
Analyze claims and determine accuracy based on evidence.
Respond only in JSON format with: {"status": "verified|inaccurate|outdated|unverifiable", "confidence": 0.0-1.0, "explanation": "brief reason"}
Be objective, concise, and evidence-based."""

# Rate limiter
limiter = Limiter(key_func=get_remote_address)

# HTTP client for external APIs
http_client = httpx.AsyncClient(timeout=30.0)

# Pydantic Models
class TextInput(BaseModel):
    text: str = Field(..., min_length=10, max_length=MAX_TEXT_LENGTH, description="Text content to fact-check")
    title: str = Field(default="", max_length=500, description="Optional title for the content")
    
    @validator('text')
    def validate_text(cls, v):
        if len(v.strip()) < 10:
            raise ValueError('Text must be at least 10 characters long')
        # Basic content validation
        if v.count('.') < 1 and v.count('!') < 1 and v.count('?') < 1:
            raise ValueError('Text must contain at least one complete sentence')
        return v.strip()

class SearchResult(BaseModel):
    title: str
    url: str
    snippet: str
    source: str
    relevance_score: float = 0.0
    date: Optional[str] = None

class FactAnalysisResponse(BaseModel):
    sentence: str
    status: str
    confidence: float
    evidence: List[SearchResult]
    contradictory_evidence: List[SearchResult]
    explanation: str
    sources_count: int

class FactCheckResponse(BaseModel):
    id: str
    original_text: str
    title: str
    facts: List[FactAnalysisResponse]
    overall_confidence: float
    processing_time: float
    timestamp: datetime
    sources_count: int
    facts_analyzed: int
    status: str

class HealthResponse(BaseModel):
    status: str
    timestamp: datetime
    environment: str
    version: str = "1.0.0"
    services: Dict[str, bool]
    database: Dict[str, Any]

# External API Integrations
class SearchAPIIntegration:
    def __init__(self):
        self.serpapi_key = SERPAPI_API_KEY
        self.brave_key = BRAVE_API_KEY
        
    async def search_serpapi(self, query: str, num_results: int = 5) -> List[SearchResult]:
        if not self.serpapi_key:
            return []
            
        params = {
            "engine": "google",
            "q": query,
            "api_key": self.serpapi_key,
            "num": num_results,
            "hl": "en",
            "gl": "us",
            "safe": "active"
        }
        
        try:
            response = await http_client.get("https://serpapi.com/search", params=params)
            if response.status_code == 200:
                data = response.json()
                results = []
                for result in data.get("organic_results", [])[:num_results]:
                    results.append(SearchResult(
                        title=result.get("title", ""),
                        url=result.get("link", ""),
                        snippet=result.get("snippet", ""),
                        source="Google (SerpAPI)",
                        relevance_score=0.85,
                        date=result.get("date")
                    ))
                logger.info("SerpAPI search completed", query=query[:50], results_count=len(results))
                return results
        except Exception as e:
            logger.error("SerpAPI search failed", error=str(e), query=query[:50])
        return []
    
    async def search_brave(self, query: str, num_results: int = 5) -> List[SearchResult]:
        if not self.brave_key:
            return []
            
        headers = {
            "Accept": "application/json",
            "X-Subscription-Token": self.brave_key
        }
        
        params = {
            "q": query,
            "count": num_results,
            "search_lang": "en",
            "country": "US",
            "safesearch": "moderate"
        }
        
        try:
            response = await http_client.get(
                "https://api.search.brave.com/res/v1/web/search",
                headers=headers,
                params=params
            )
            if response.status_code == 200:
                data = response.json()
                results = []
                for result in data.get("web", {}).get("results", [])[:num_results]:
                    results.append(SearchResult(
                        title=result.get("title", ""),
                        url=result.get("url", ""),
                        snippet=result.get("description", ""),
                        source="Brave Search",
                        relevance_score=0.80,
                        date=result.get("age")
                    ))
                logger.info("Brave Search completed", query=query[:50], results_count=len(results))
                return results
        except Exception as e:
            logger.error("Brave Search failed", error=str(e), query=query[:50])
        return []

class FactCheckingService:
    def __init__(self):
        self.search_api = SearchAPIIntegration()
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=300,
            chunk_overlap=50,
            separators=[". ", "! ", "? ", "\n\n", "\n", ". "]
        )
        
        # Initialize the Google Gen AI SDK client (Gemini Developer API)
        self.gemini_client = None
        if GEMINI_API_KEY:
            try:
                self.gemini_client = genai.Client(api_key=GEMINI_API_KEY)
                logger.info("Gemini client initialized", model=GEMINI_MODEL)
            except Exception as e:
                logger.error("Failed to initialize Gemini", error=str(e))
    
    def extract_factual_claims(self, text: str) -> List[str]:
        """Extract sentences that contain verifiable factual claims."""
        sentences = self.text_splitter.split_text(text)
        factual_claims = []
        
        # Enhanced patterns for factual content
        factual_patterns = [
            r'\b(19|20)\d{2}\b',  # Years
            r'\b\d+(\.\d+)?%\b',  # Percentages
            r'\b\d+\s*(million|billion|thousand|trillion)\b',  # Large numbers
            r'\b(according to|studies show|research indicates|data shows|statistics reveal)\b',
            r'\b(founded|established|created|invented|discovered)\b',
            r'\b(increased|decreased|rose|fell|grew|declined)\b.*?\b\d+',
            r'\b(is|are|was|were|has|have|will|would)\b.*?\b(the|a|an)\b.*?\b(first|last|only|largest|smallest)\b',
        ]
        
        for sentence in sentences:
            sentence = sentence.strip()
            if len(sentence) > 20 and len(sentence.split()) > 5:
                # Check for factual indicators
                has_factual_pattern = any(re.search(pattern, sentence, re.IGNORECASE) for pattern in factual_patterns)
                
                # Additional checks for meaningful content
                has_specific_info = any(char.isdigit() for char in sentence) or \
                                   any(word in sentence.lower() for word in [
                                       'company', 'organization', 'country', 'city', 'president', 
                                       'ceo', 'founded', 'established', 'university', 'research',
                                       'study', 'report', 'data', 'statistics', 'percent', 'million'
                                   ])
                
                if has_factual_pattern or has_specific_info:
                    factual_claims.append(sentence)
        
        # Remove duplicates and limit
        unique_claims = list(dict.fromkeys(factual_claims))
        return unique_claims[:8]  # Limit to 8 claims for performance
    
    async def search_evidence(self, claim: str) -> tuple[List[SearchResult], List[SearchResult]]:
        """Search for supporting and contradictory evidence."""
        # Create targeted search queries
        supporting_queries = [
            f'"{claim[:100]}"',  # Exact phrase search
            claim[:150]  # General search
        ]
        
        contradictory_queries = [
            f"{claim[:100]} false myth debunked",
            f"{claim[:100]} incorrect wrong inaccurate"
        ]
        
        # Perform searches concurrently
        tasks = []
        
        for query in supporting_queries:
            tasks.extend([
                self.search_api.search_serpapi(query, 3),
                self.search_api.search_brave(query, 3)
            ])
        
        for query in contradictory_queries:
            tasks.extend([
                self.search_api.search_serpapi(query, 2),
                self.search_api.search_brave(query, 2)
            ])
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Separate supporting and contradictory evidence
        supporting_evidence = []
        contradictory_evidence = []
        
        # First half of results are supporting
        for i in range(len(supporting_queries) * 2):
            if i < len(results) and not isinstance(results[i], Exception):
                supporting_evidence.extend(results[i])
        
        # Second half are contradictory
        for i in range(len(supporting_queries) * 2, len(results)):
            if i < len(results) and not isinstance(results[i], Exception):
                contradictory_evidence.extend(results[i])
        
        # Remove duplicates and limit results
        supporting_evidence = list({r.url: r for r in supporting_evidence}.values())[:5]
        contradictory_evidence = list({r.url: r for r in contradictory_evidence}.values())[:3]
        
        return supporting_evidence, contradictory_evidence
    
    async def analyze_with_ai(self, claim: str, evidence: List[SearchResult], contradictory: List[SearchResult]) -> tuple[str, float, str]:
        """Use Gemini AI to analyze claim with evidence."""
        if not self.gemini_client:
            return self._fallback_analysis(claim, evidence, contradictory)
        
        try:
            # Prepare evidence summary
            evidence_text = "\n".join([f"• {e.title}: {e.snippet}" for e in evidence[:3]])
            contradictory_text = "\n".join([f"• {c.title}: {c.snippet}" for c in contradictory[:2]])
            
            prompt = f"""Analyze this claim: "{claim}"

Supporting Evidence:
{evidence_text or "None found"}

Contradictory Evidence:
{contradictory_text or "None found"}

Respond ONLY with valid JSON:
{{"status": "verified|inaccurate|outdated|unverifiable", "confidence": 0.8, "explanation": "brief reason"}}"""
            
            response = await self.gemini_client.aio.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt,
                config=genai_types.GenerateContentConfig(
                    system_instruction=GEMINI_SYSTEM_INSTRUCTION,
                ),
            )
            response_text = (response.text or "").strip()
            
            # Parse JSON response
            json_match = re.search(r'\{.*?\}', response_text, re.DOTALL)
            if json_match:
                try:
                    result = json.loads(json_match.group())
                    status = result.get("status", "unverifiable")
                    confidence = float(result.get("confidence", 0.5))
                    explanation = result.get("explanation", "AI analysis completed")
                    
                    # Validate status
                    if status not in ["verified", "inaccurate", "outdated", "unverifiable"]:
                        status = "unverifiable"
                    
                    # Ensure confidence is in valid range
                    confidence = max(0.0, min(1.0, confidence))
                    
                    return status, confidence, explanation
                except (json.JSONDecodeError, ValueError, TypeError):
                    pass
            
            # Fallback if JSON parsing fails
            return self._fallback_analysis(claim, evidence, contradictory)
            
        except Exception as e:
            logger.error("Gemini analysis failed", error=str(e), claim=claim[:50])
            return self._fallback_analysis(claim, evidence, contradictory)
    
    def _fallback_analysis(self, claim: str, evidence: List[SearchResult], contradictory: List[SearchResult]) -> tuple[str, float, str]:
        """Fallback analysis when AI is unavailable."""
        evidence_count = len(evidence)
        contradictory_count = len(contradictory)
        
        if evidence_count == 0 and contradictory_count == 0:
            return "unverifiable", 0.2, "No evidence found from search sources"
        
        # Simple heuristic based on evidence ratio
        total_sources = evidence_count + contradictory_count
        evidence_ratio = evidence_count / total_sources if total_sources > 0 else 0
        
        if evidence_ratio >= 0.7 and evidence_count >= 2:
            return "verified", 0.75, f"Strong supporting evidence from {evidence_count} sources"
        elif evidence_ratio <= 0.3 and contradictory_count >= 2:
            return "inaccurate", 0.65, f"Contradictory evidence from {contradictory_count} sources"
        elif evidence_count > 0:
            return "unverifiable", 0.4, "Mixed or insufficient evidence"
        else:
            return "unverifiable", 0.3, "Limited evidence available"
    
    async def fact_check_text(self, text: str, title: str = "", db: Session = None) -> FactCheckResponse:
        """Main fact-checking function with database integration."""
        start_time = time.time()
        
        try:
            # Extract factual claims
            factual_claims = self.extract_factual_claims(text)
            logger.info("Extracted factual claims", claims_count=len(factual_claims))
            
            if not factual_claims:
                # Create minimal result for non-factual content
                fact_check = FactCheck(
                    title=title,
                    original_text=text,
                    overall_confidence=0.0,
                    processing_time=time.time() - start_time,
                    sources_count=0,
                    facts_analyzed=0,
                    facts_data=[],
                    status="completed"
                )
                
                if db:
                    db.add(fact_check)
                    db.commit()
                    db.refresh(fact_check)
                
                return FactCheckResponse(
                    id=fact_check.id,
                    original_text=text,
                    title=title,
                    facts=[],
                    overall_confidence=0.0,
                    processing_time=time.time() - start_time,
                    timestamp=datetime.utcnow(),
                    sources_count=0,
                    facts_analyzed=0,
                    status="completed"
                )
            
            # Analyze each claim
            fact_analyses = []
            total_sources = 0
            
            for claim in factual_claims:
                # Search for evidence
                evidence, contradictory = await self.search_evidence(claim)
                sources_count = len(evidence) + len(contradictory)
                total_sources += sources_count
                
                # AI analysis
                status, confidence, explanation = await self.analyze_with_ai(claim, evidence, contradictory)
                
                fact_analysis = FactAnalysisResponse(
                    sentence=claim,
                    status=status,
                    confidence=confidence,
                    evidence=evidence,
                    contradictory_evidence=contradictory,
                    explanation=explanation,
                    sources_count=sources_count
                )
                
                fact_analyses.append(fact_analysis)
            
            # Calculate overall confidence
            if fact_analyses:
                overall_confidence = sum(f.confidence for f in fact_analyses) / len(fact_analyses)
            else:
                overall_confidence = 0.0
            
            processing_time = time.time() - start_time
            
            # Create main fact check record
            fact_check = FactCheck(
                title=title,
                original_text=text,
                overall_confidence=overall_confidence,
                processing_time=processing_time,
                sources_count=total_sources,
                facts_analyzed=len(fact_analyses),
                facts_data=[f.model_dump() for f in fact_analyses],
                status="completed"
            )
            
            if db:
                db.add(fact_check)
                db.commit()
                db.refresh(fact_check)
            
            logger.info("Fact check completed", 
                       fact_check_id=fact_check.id,
                       claims_analyzed=len(fact_analyses),
                       processing_time=processing_time,
                       overall_confidence=overall_confidence)
            
            return FactCheckResponse(
                id=fact_check.id,
                original_text=text,
                title=title,
                facts=fact_analyses,
                overall_confidence=overall_confidence,
                processing_time=processing_time,
                timestamp=datetime.utcnow(),
                sources_count=total_sources,
                facts_analyzed=len(fact_analyses),
                status="completed"
            )
            
        except Exception as e:
            logger.error("Fact checking failed", error=str(e), text_length=len(text))
            raise HTTPException(status_code=500, detail=f"Fact checking failed: {str(e)}")

# Initialize services
fact_checker = FactCheckingService()

# FastAPI app setup
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("Starting FactProof API", environment=ENVIRONMENT)
    init_db()
    yield
    # Shutdown
    await http_client.aclose()
    logger.info("FactProof API shutdown complete")

app = FastAPI(
    title="FactProof API",
    description="Fact-checking API: claim extraction, web search evidence and Gemini verdicts",
    version="2.0.0",
    lifespan=lifespan,
    docs_url="/api/docs" if ENVIRONMENT == "development" else None,
    redoc_url="/api/redoc" if ENVIRONMENT == "development" else None
)

# Add rate limiting (the 429 handler is registered further down)
app.state.limiter = limiter

# Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    # The API uses no cookies or auth headers, so credentialed cross-origin requests are not allowed.
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

app.add_middleware(GZipMiddleware, minimum_size=1000)

# Middleware for request logging and timing
@app.middleware("http")
async def log_requests(request: Request, call_next):
    start_time = time.time()
    
    # Log request
    logger.info("Request started",
               method=request.method,
               url=str(request.url))
    
    try:
        response = await call_next(request)
        processing_time = time.time() - start_time
        
        # Log response
        logger.info("Request completed",
                   method=request.method,
                   url=str(request.url),
                   status_code=response.status_code,
                   processing_time=processing_time)
        
        # Store anonymous usage counts (no client IP or user agent is recorded)
        db = SessionLocal()
        try:
            usage = APIUsage(
                endpoint=str(request.url.path),
                method=request.method,
                status_code=response.status_code,
                response_time=processing_time,
            )
            db.add(usage)
            db.commit()
        except Exception as e:
            logger.error("Failed to log API usage", error=str(e))
        finally:
            db.close()
        
        return response
        
    except Exception as e:
        processing_time = time.time() - start_time
        logger.error("Request failed",
                    method=request.method,
                    url=str(request.url),
                    error=str(e),
                    processing_time=processing_time)
        
        return JSONResponse(
            status_code=500,
            content={
                "error": "Internal server error",
                "timestamp": datetime.utcnow().isoformat(),
                "request_id": str(uuid.uuid4())
            }
        )

# API Routes
@app.get("/api/health", response_model=HealthResponse)
@limiter.limit("10/minute")
async def health_check(request: Request, db: Session = Depends(get_db)):
    """Comprehensive health check endpoint."""
    try:
        # Test database
        fact_count = db.query(FactCheck).count()
        db_status = True
    except Exception as e:
        logger.error("Database health check failed", error=str(e))
        fact_count = 0
        db_status = False
    
    return HealthResponse(
        status="healthy" if db_status else "degraded",
        timestamp=datetime.utcnow(),
        environment=ENVIRONMENT,
        services={
            "gemini_ai": GEMINI_API_KEY is not None,
            "serpapi": SERPAPI_API_KEY is not None,
            "brave_search": BRAVE_API_KEY is not None,
            "database": db_status
        },
        database={
            "status": "connected" if db_status else "disconnected",
            "total_fact_checks": fact_count
        }
    )

@app.post("/api/fact-check", response_model=FactCheckResponse)
@limiter.limit(f"{RATE_LIMIT_PER_MINUTE}/minute")
async def fact_check_endpoint(
    request: Request,
    input_data: TextInput,
    db: Session = Depends(get_db)
):
    """Main fact-checking endpoint with rate limiting and validation."""
    try:
        result = await fact_checker.fact_check_text(
            text=input_data.text,
            title=input_data.title,
            db=db
        )
        
        logger.info("Fact check request completed",
                   fact_check_id=result.id,
                   text_length=len(input_data.text),
                   facts_analyzed=result.facts_analyzed,
                   overall_confidence=result.overall_confidence)
        
        return result
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Fact check endpoint failed", error=str(e))
        raise HTTPException(status_code=500, detail="Fact checking service temporarily unavailable")

@app.get("/api/fact-check/{fact_check_id}")
@limiter.limit("30/minute")
async def get_fact_check(
    request: Request,
    fact_check_id: str,
    db: Session = Depends(get_db)
):
    """Retrieve a specific fact-check result."""
    try:
        fact_check = db.query(FactCheck).filter(FactCheck.id == fact_check_id).first()
        if not fact_check:
            raise HTTPException(status_code=404, detail="Fact check not found")
        
        return {
            "id": fact_check.id,
            "title": fact_check.title,
            "original_text": fact_check.original_text,
            "facts": fact_check.facts_data or [],
            "overall_confidence": fact_check.overall_confidence,
            "processing_time": fact_check.processing_time,
            "timestamp": fact_check.created_at,
            "sources_count": fact_check.sources_count,
            "facts_analyzed": fact_check.facts_analyzed,
            "status": fact_check.status
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to retrieve fact check", error=str(e), fact_check_id=fact_check_id)
        raise HTTPException(status_code=500, detail="Failed to retrieve fact check")

@app.get("/api/fact-checks")
@limiter.limit("20/minute") 
async def list_fact_checks(
    request: Request,
    limit: int = 10,
    skip: int = 0,
    db: Session = Depends(get_db)
):
    """List recent fact-check results with pagination."""
    try:
        limit = min(limit, 50)  # Cap at 50 results
        
        fact_checks = db.query(FactCheck)\
            .order_by(FactCheck.created_at.desc())\
            .offset(skip)\
            .limit(limit)\
            .all()
        
        results = []
        for fc in fact_checks:
            results.append({
                "id": fc.id,
                "title": fc.title,
                "original_text": fc.original_text[:200] + "..." if len(fc.original_text) > 200 else fc.original_text,
                "overall_confidence": fc.overall_confidence,
                "facts_analyzed": fc.facts_analyzed,
                "timestamp": fc.created_at,
                "status": fc.status
            })
        
        total_count = db.query(FactCheck).count()
        
        return {
            "results": results,
            "total": total_count,
            "limit": limit,
            "skip": skip,
            "has_more": (skip + len(results)) < total_count
        }
        
    except Exception as e:
        logger.error("Failed to list fact checks", error=str(e))
        raise HTTPException(status_code=500, detail="Failed to retrieve fact checks")

# Error handlers
@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    response = JSONResponse(
        status_code=429,
        content={
            "error": "Rate limit exceeded",
            "detail": f"Too many requests. Limit: {exc.detail}",
            "timestamp": datetime.utcnow().isoformat()
        }
    )
    return response

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled exception", 
                error=str(exc),
                path=request.url.path,
                method=request.method)
    
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "timestamp": datetime.utcnow().isoformat(),
            "request_id": str(uuid.uuid4())
        }
    )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "server:app",
        host="0.0.0.0",
        port=8001,
        reload=ENVIRONMENT == "development",
        log_level="info"
    )