"""
Kirosan Landing Page Application
FastAPI server for retail product landing page with AI customer support
"""

from fastapi import FastAPI, Request, HTTPException, WebSocket, WebSocketDisconnect, BackgroundTasks
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
import json
import os
import logging
import uuid
import time
from datetime import datetime
from typing import Dict, Literal, Set, List, Optional
from backend.agents import CustomerServiceAgent
from backend.agents.mock_agent import MockCustomerSupportAgent
from backend.agents.customer_service_agent import ErrorHandler
from temporalio.client import Client
from temporalio.service import RPCError, RPCStatusCode
from fulfillment.constants import Scenario, TASK_QUEUE, TEMPORAL_TARGET
from fulfillment.workflows import OrderFulfillmentWorkflow

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ===================================
# Pydantic Models
# ===================================

class ChatMessage(BaseModel):
    content: str
    timestamp: datetime
    sender: str  # 'user' or 'assistant'
    language: str = 'en'

class ChatRequest(BaseModel):
    message: str
    session_id: str
    language: str = 'en'

class ChatResponse(BaseModel):
    response: str
    session_id: str
    timestamp: datetime
    language: str
    suggested_actions: Optional[List[str]] = None

class ChatSession(BaseModel):
    session_id: str
    messages: List[ChatMessage]
    created_at: datetime
    last_activity: datetime
    language: str

# ---- Order fulfillment models ----

class CheckoutRequest(BaseModel):
    scenario: Scenario

class CheckoutResponse(BaseModel):
    order_id: str
    workflow_id: str

class StatusStep(BaseModel):
    event: str
    message: str
    type: Literal["success", "warning", "error"]
    timestamp: str

class OrderStatusResponse(BaseModel):
    status: Literal["running", "completed", "failed"]
    current_step: str
    steps: List[StatusStep]

# ===================================
# Session Storage
# ===================================

# In-memory session storage
chat_sessions: Dict[str, ChatSession] = {}

def get_or_create_session(session_id: str, language: str = 'en') -> ChatSession:
    """Get existing session or create new one"""
    if session_id not in chat_sessions:
        now = datetime.now()
        chat_sessions[session_id] = ChatSession(
            session_id=session_id,
            messages=[],
            created_at=now,
            last_activity=now,
            language=language
        )
    return chat_sessions[session_id]

def update_session_activity(session_id: str):
    """Update last activity timestamp for session"""
    if session_id in chat_sessions:
        chat_sessions[session_id].last_activity = datetime.now()

def add_message_to_session(session_id: str, content: str, sender: str, language: str = 'en'):
    """Add a message to the session history"""
    session = get_or_create_session(session_id, language)
    message = ChatMessage(
        content=content,
        timestamp=datetime.now(),
        sender=sender,
        language=language
    )
    session.messages.append(message)
    update_session_activity(session_id)

def cleanup_expired_sessions(timeout_minutes: int = 60) -> int:
    """Remove expired sessions to free memory"""
    from datetime import timedelta
    
    current_time = datetime.now()
    expired_sessions = []
    
    for session_id, session in chat_sessions.items():
        if current_time - session.last_activity > timedelta(minutes=timeout_minutes):
            expired_sessions.append(session_id)
    
    for session_id in expired_sessions:
        del chat_sessions[session_id]
        logger.info(f"Cleaned up expired session: {session_id}")
    
    return len(expired_sessions)

def update_session_language(session_id: str, new_language: str) -> bool:
    """Update session language preference"""
    if session_id in chat_sessions:
        chat_sessions[session_id].language = new_language
        update_session_activity(session_id)
        logger.info(f"Updated session {session_id} language to {new_language}")
        return True
    return False

def get_session_stats() -> Dict:
    """Get statistics about active sessions"""
    if not chat_sessions:
        return {
            "total_sessions": 0,
            "languages": {},
            "average_messages": 0,
            "oldest_session": None,
            "newest_session": None
        }
    
    language_counts = {}
    total_messages = 0
    oldest_time = min(session.created_at for session in chat_sessions.values())
    newest_time = max(session.created_at for session in chat_sessions.values())
    
    for session in chat_sessions.values():
        lang = session.language
        language_counts[lang] = language_counts.get(lang, 0) + 1
        total_messages += len(session.messages)
    
    return {
        "total_sessions": len(chat_sessions),
        "languages": language_counts,
        "average_messages": total_messages / len(chat_sessions) if chat_sessions else 0,
        "oldest_session": oldest_time.isoformat(),
        "newest_session": newest_time.isoformat()
    }

# WebSocket connection manager
class ConnectionManager:
    """Manages WebSocket connections for customer support chat"""
    
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}
        self.agents: Dict[str, CustomerServiceAgent] = {}
    
    async def connect(self, websocket: WebSocket, session_id: str):
        """Accept a new WebSocket connection"""
        await websocket.accept()
        self.active_connections[session_id] = websocket
        
        # Try to create real agent, fall back to mock if AWS credentials not available
        try:
            agent = CustomerServiceAgent()
            logger.info(f"Created CustomerServiceAgent for session {session_id}")
            # Check if the agent is in degraded mode
            if agent.is_degraded_mode:
                logger.warning(f"Real agent is in degraded mode, using mock agent instead for session: {session_id}")
                self.agents[session_id] = MockCustomerSupportAgent()
                logger.info(f"WebSocket connection established with mock agent for session: {session_id}")
            else:
                self.agents[session_id] = agent
                logger.info(f"WebSocket connection established with REAL agent for session: {session_id}")
                logger.info(f"Agent type stored: {type(self.agents[session_id]).__name__}")
        except Exception as e:
            logger.warning(f"Failed to create real agent, using mock: {str(e)}")
            self.agents[session_id] = MockCustomerSupportAgent()
            logger.info(f"WebSocket connection established with mock agent for session: {session_id}")
    
    def disconnect(self, session_id: str):
        """Remove a WebSocket connection"""
        if session_id in self.active_connections:
            del self.active_connections[session_id]
        if session_id in self.agents:
            del self.agents[session_id]
        logger.info(f"WebSocket connection closed for session: {session_id}")
    
    async def send_message(self, session_id: str, message: str):
        """Send a message to a specific session"""
        if session_id in self.active_connections:
            websocket = self.active_connections[session_id]
            await websocket.send_text(message)
    
    async def send_streaming_response(self, session_id: str, user_message: str, language: str = "en"):
        """Send streaming AI response to a specific session"""
        if session_id not in self.agents or session_id not in self.active_connections:
            return
        
        agent = self.agents[session_id]
        websocket = self.active_connections[session_id]
        
        try:
            # Log which agent type we're using
            agent_type = type(agent).__name__
            logger.info(f"Starting streaming response with {agent_type} for session: {session_id}")
            logger.info(f"Agent object: {agent}")
            
            # Send streaming response
            chunk_count = 0
            async for chunk in agent.invoke_streaming(user_message, language):
                chunk_count += 1
                logger.info(f"Sending chunk {chunk_count} to session {session_id}: {chunk[:50]}...")
                await websocket.send_text(json.dumps({
                    "type": "chunk",
                    "content": chunk,
                    "session_id": session_id
                }))
            
            logger.info(f"Completed streaming response with {chunk_count} chunks for session: {session_id}")
            
            # Send completion signal
            await websocket.send_text(json.dumps({
                "type": "complete",
                "session_id": session_id
            }))
            
        except Exception as e:
            logger.error(f"Error in streaming response for session {session_id}: {str(e)}")
            await websocket.send_text(json.dumps({
                "type": "error",
                "content": "I apologize, but I'm experiencing technical difficulties. Please try again.",
                "session_id": session_id
            }))

# Global connection manager
manager = ConnectionManager()

# ===================================
# Background Tasks and Startup
# ===================================

import asyncio
from contextlib import asynccontextmanager

# Background task for periodic session cleanup
async def periodic_session_cleanup():
    """Periodically clean up expired sessions"""
    while True:
        try:
            cleaned_count = cleanup_expired_sessions(timeout_minutes=60)
            if cleaned_count > 0:
                logger.info(f"Periodic cleanup removed {cleaned_count} expired sessions")
        except Exception as e:
            logger.error(f"Error during periodic session cleanup: {str(e)}")
        
        # Wait 30 minutes before next cleanup
        await asyncio.sleep(30 * 60)

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifespan events"""
    # Startup
    logger.info("Starting AI Customer Chat API server")
    
    # Start background cleanup task
    cleanup_task = asyncio.create_task(periodic_session_cleanup())
    
    try:
        yield
    finally:
        # Shutdown
        logger.info("Shutting down AI Customer Chat API server")
        cleanup_task.cancel()
        try:
            await cleanup_task
        except asyncio.CancelledError:
            pass

# ===================================
# Temporal Client
# ===================================

_temporal_client: Client | None = None
_temporal_client_lock = asyncio.Lock()


async def get_temporal_client() -> Client:
    """Return a process-wide Temporal client, connecting on first use."""
    global _temporal_client
    if _temporal_client is None:
        async with _temporal_client_lock:
            if _temporal_client is None:
                _temporal_client = await Client.connect(TEMPORAL_TARGET)
    return _temporal_client


# Update app initialization to use lifespan
app = FastAPI(
    title="Kirosan Landing Page",
    lifespan=lifespan
)

# Set up templates and static files
templates = Jinja2Templates(directory="frontend/templates")
app.mount("/static", StaticFiles(directory="frontend/static"), name="static")

# Load configuration
from config.app import Config

# ===================================
# WebSocket Routes
# ===================================

@app.websocket("/ws/chat")
async def websocket_chat_endpoint(websocket: WebSocket, session_id: str = None):
    """
    WebSocket endpoint for customer support chat
    
    Handles real-time communication between frontend and AI agent
    with streaming responses and session management.
    """
    # Generate session ID if not provided
    if not session_id:
        session_id = str(uuid.uuid4())
    
    try:
        # Accept connection and initialize agent
        await manager.connect(websocket, session_id)
        
        # Send welcome message
        welcome_message = {
            "type": "welcome",
            "content": "Hello! I'm here to help you with information about our products. How can I assist you today?",
            "session_id": session_id
        }
        await websocket.send_text(json.dumps(welcome_message))
        
        # Listen for messages
        while True:
            # Receive message from client
            data = await websocket.receive_text()
            
            try:
                message_data = json.loads(data)
                user_message = message_data.get("message", "")
                language = message_data.get("language", "en")
                
                if user_message.strip():
                    # Send typing indicator
                    await websocket.send_text(json.dumps({
                        "type": "typing",
                        "session_id": session_id
                    }))
                    
                    # Process message with streaming response
                    await manager.send_streaming_response(session_id, user_message, language)
                
            except json.JSONDecodeError:
                # Handle plain text messages for backward compatibility
                if data.strip():
                    await manager.send_streaming_response(session_id, data, "en")
            
            except Exception as e:
                logger.error(f"Error processing message in session {session_id}: {str(e)}")
                await websocket.send_text(json.dumps({
                    "type": "error",
                    "content": "Sorry, I encountered an error processing your message. Please try again.",
                    "session_id": session_id
                }))
    
    except WebSocketDisconnect:
        logger.info(f"WebSocket disconnected for session: {session_id}")
    except Exception as e:
        logger.error(f"WebSocket error for session {session_id}: {str(e)}")
    finally:
        manager.disconnect(session_id)

# ===================================
# HTTP Routes
# ===================================

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    """Serve the landing page"""
    return templates.TemplateResponse("index.html", {"request": request})

@app.get("/cart", response_class=HTMLResponse)
async def cart_page(request: Request):
    """Serve the cart / checkout page"""
    return templates.TemplateResponse("cart.html", {"request": request})

@app.get("/debug_chat_widget.html", response_class=HTMLResponse)
async def debug_chat_widget(request: Request):
    """Serve the debug chat widget page"""
    try:
        with open("debug_chat_widget.html", "r", encoding="utf-8") as f:
            content = f.read()
        return HTMLResponse(content=content)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Debug page not found")

@app.get("/chat_test.html", response_class=HTMLResponse)
async def chat_test(request: Request):
    """Serve the chat test page"""
    try:
        with open("chat_test.html", "r", encoding="utf-8") as f:
            content = f.read()
        return HTMLResponse(content=content)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Chat test page not found")

@app.get("/minimal_chat_test.html", response_class=HTMLResponse)
async def minimal_chat_test(request: Request):
    """Serve the minimal chat test page"""
    try:
        with open("minimal_chat_test.html", "r", encoding="utf-8") as f:
            content = f.read()
        return HTMLResponse(content=content)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Test page not found")

@app.get("/api/i18n/{lang}")
async def get_translations(lang: str):
    """Get translations for specified language"""
    try:
        i18n_path = os.path.join(os.path.dirname(__file__), '..', 'config', 'i18n.json')
        with open(i18n_path, 'r', encoding='utf-8') as f:
            translations = json.load(f)
        
        if lang not in translations:
            raise HTTPException(status_code=404, detail="Language not supported")
        
        return translations[lang]
    except FileNotFoundError:
        logger.error("Translation file not found")
        raise HTTPException(status_code=500, detail="Failed to load translations")
    except Exception as e:
        logger.error(f"Error loading translations: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to load translations")

@app.get("/api/i18n")
async def get_default_translations():
    """Get default translations (English)"""
    return await get_translations("en")

@app.get("/health")
async def health():
    """Health check endpoint"""
    return {"status": "healthy"}

# ===================================
# Chat API Endpoints
# ===================================

@app.post("/api/chat/message", response_model=ChatResponse)
async def chat_message(request: ChatRequest) -> ChatResponse:
    """Process chat message and return agent response"""
    start_time = time.time()
    
    try:
        # Get or create session
        session = get_or_create_session(request.session_id, request.language)
        
        # Add user message to session
        add_message_to_session(request.session_id, request.message, 'user', request.language)
        
        # Try to create real agent, fall back to mock if AWS credentials not available
        try:
            agent = CustomerServiceAgent()
        except Exception as e:
            logger.warning(f"Failed to create real agent, using mock: {str(e)}")
            agent = MockCustomerSupportAgent()
        
        # Get agent response
        response_content = await agent.process_message(request.message, request.session_id, request.language)
        
        # Add agent response to session
        add_message_to_session(request.session_id, response_content, 'assistant', request.language)
        
        # Calculate processing time
        processing_time = time.time() - start_time
        
        # Log performance metrics
        ErrorHandler.log_performance_metrics(request.session_id, {
            'endpoint': '/api/chat/message',
            'processing_time': processing_time,
            'message_length': len(request.message),
            'response_length': len(response_content),
            'language': request.language,
            'session_message_count': len(session.messages)
        })
        
        # Return response
        return ChatResponse(
            response=response_content,
            session_id=request.session_id,
            timestamp=datetime.now(),
            language=request.language,
            suggested_actions=None  # Could be enhanced later
        )
        
    except Exception as e:
        processing_time = time.time() - start_time
        ErrorHandler.log_error('api', str(e), request.session_id, {
            'endpoint': '/api/chat/message',
            'processing_time': processing_time,
            'message_length': len(request.message) if request.message else 0
        })
        logger.error(f"Error processing chat message: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to process message")

@app.get("/api/chat/session/{session_id}", response_model=ChatSession)
async def get_chat_session(session_id: str) -> ChatSession:
    """Retrieve chat session history"""
    if session_id not in chat_sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    
    update_session_activity(session_id)
    return chat_sessions[session_id]

@app.delete("/api/chat/session/{session_id}")
async def clear_chat_session(session_id: str) -> dict:
    """Clear chat session history"""
    if session_id not in chat_sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    
    # Log session summary before deletion
    session = chat_sessions[session_id]
    session_duration = (datetime.now() - session.created_at).total_seconds()
    
    ErrorHandler.log_session_metrics(session_id, {
        'session_duration_seconds': session_duration,
        'total_messages': len(session.messages),
        'user_messages': len([m for m in session.messages if m.sender == 'user']),
        'assistant_messages': len([m for m in session.messages if m.sender == 'assistant']),
        'language': session.language,
        'ended_by': 'user_request'
    })
    
    del chat_sessions[session_id]
    logger.info(f"Cleared chat session: {session_id}")
    
    return {"message": "Session cleared successfully", "session_id": session_id}

@app.put("/api/chat/session/{session_id}/language")
async def update_session_language_endpoint(session_id: str, language_data: dict) -> dict:
    """Update session language preference"""
    new_language = language_data.get("language")
    if not new_language or new_language not in ["en", "es"]:
        raise HTTPException(status_code=400, detail="Invalid language. Must be 'en' or 'es'")
    
    success = update_session_language(session_id, new_language)
    if not success:
        raise HTTPException(status_code=404, detail="Session not found")
    
    return {
        "message": "Session language updated successfully",
        "session_id": session_id,
        "language": new_language
    }

@app.get("/api/chat/sessions/stats")
async def get_session_statistics() -> dict:
    """Get statistics about active chat sessions"""
    return get_session_stats()

@app.post("/api/chat/sessions/cleanup")
async def cleanup_sessions_endpoint(background_tasks: BackgroundTasks, timeout_minutes: int = 60) -> dict:
    """Manually trigger session cleanup"""
    def cleanup_task():
        cleaned_count = cleanup_expired_sessions(timeout_minutes)
        logger.info(f"Manual cleanup removed {cleaned_count} expired sessions")
    
    background_tasks.add_task(cleanup_task)
    
    return {
        "message": "Session cleanup initiated",
        "timeout_minutes": timeout_minutes
    }

@app.get("/api/chat/sessions")
async def list_active_sessions() -> dict:
    """List all active session IDs with basic info"""
    sessions_info = []
    
    for session_id, session in chat_sessions.items():
        sessions_info.append({
            "session_id": session_id,
            "language": session.language,
            "created_at": session.created_at.isoformat(),
            "last_activity": session.last_activity.isoformat(),
            "message_count": len(session.messages)
        })
    
    return {
        "active_sessions": sessions_info,
        "total_count": len(sessions_info)
    }

# ===================================
# Order Fulfillment API
# ===================================

@app.post("/api/checkout")
async def checkout(req: CheckoutRequest) -> CheckoutResponse:
    """Start an OrderFulfillmentWorkflow for the requested scenario."""
    try:
        client = await get_temporal_client()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Temporal unreachable: {exc}")
    order_id = f"order-{uuid.uuid4()}"
    handle = await client.start_workflow(
        OrderFulfillmentWorkflow.run,
        req.scenario,
        id=order_id,
        task_queue=TASK_QUEUE,
    )
    return CheckoutResponse(order_id=order_id, workflow_id=handle.id)

@app.get("/api/order-status/{order_id}")
async def order_status(order_id: str) -> OrderStatusResponse:
    """Query a running OrderFulfillmentWorkflow for its current status."""
    try:
        client = await get_temporal_client()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Temporal unreachable: {exc}")
    handle = client.get_workflow_handle(order_id)
    try:
        result = await handle.query(OrderFulfillmentWorkflow.get_order_status)
    except RPCError as exc:
        if exc.status == RPCStatusCode.NOT_FOUND:
            raise HTTPException(status_code=404, detail=f"workflow {order_id} not found")
        raise HTTPException(status_code=500, detail=f"query failed: {exc}")
    return OrderStatusResponse(**result)

# ===================================
# Error Handlers
# ===================================

@app.exception_handler(404)
async def not_found_handler(request: Request, exc: HTTPException):
    """Handle 404 errors"""
    # Preserve the original detail message if it exists
    detail = getattr(exc, 'detail', 'Not found')
    return JSONResponse(
        status_code=404,
        content={"detail": detail}
    )

@app.exception_handler(500)
async def internal_error_handler(request: Request, exc: HTTPException):
    """Handle 500 errors"""
    logger.error(f"Internal server error: {str(exc)}")
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error"}
    )
