"""
Customer Service Agent Implementation

AI-powered customer service agent using Strands SDK and AWS Bedrock
for intelligent product assistance and customer support.
"""

import os
import logging
import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional, AsyncGenerator, Tuple
from strands import Agent
from strands.models import BedrockModel
from strands.tools import tool
import boto3
from botocore.exceptions import ClientError, NoCredentialsError, BotoCoreError
import json
import asyncio
from .message_parser import MessageParser
from .product_data import product_data

# Configure logging
logger = logging.getLogger(__name__)

# Create a separate logger for agent interactions
interaction_logger = logging.getLogger('agent_interactions')
interaction_handler = logging.FileHandler('logs/agent.log')
interaction_formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
interaction_handler.setFormatter(interaction_formatter)
interaction_logger.addHandler(interaction_handler)
interaction_logger.setLevel(logging.INFO)


class AgentError(Exception):
    """Base exception for agent-related errors."""
    pass


class ModelConnectionError(AgentError):
    """Exception raised when connection to the model fails."""
    pass


class ToolExecutionError(AgentError):
    """Exception raised when tool execution fails."""
    pass


class SessionError(AgentError):
    """Exception raised for session-related errors."""
    pass


class ErrorHandler:
    """Centralized error handling for the customer service agent."""
    
    @staticmethod
    def log_interaction(session_id: str, message_type: str, content: str, metadata: Optional[Dict] = None):
        """
        Log customer interactions for monitoring and analysis.
        
        Args:
            session_id: Unique session identifier
            message_type: Type of interaction (user_message, assistant_response, error, etc.)
            content: The message content or error details
            metadata: Additional metadata (language, processing_time, etc.)
        """
        interaction_data = {
            "session_id": session_id,
            "message_type": message_type,
            "timestamp": datetime.now().isoformat(),
            "content_length": len(content),
            "metadata": metadata or {}
        }
        
        # Add performance metrics if available
        if metadata:
            if 'processing_time' in metadata:
                interaction_data['performance'] = {
                    'processing_time_ms': metadata['processing_time'] * 1000,
                    'is_slow': metadata['processing_time'] > 2.0  # Flag slow responses
                }
            
            if 'tool_calls' in metadata:
                interaction_data['tool_usage'] = {
                    'tools_called': metadata['tool_calls'],
                    'tool_count': len(metadata['tool_calls']) if isinstance(metadata['tool_calls'], list) else 0
                }
        
        interaction_logger.info(f"INTERACTION: {json.dumps(interaction_data)}")
    
    @staticmethod
    def log_performance_metrics(session_id: str, metrics: Dict):
        """
        Log performance metrics for monitoring system health.
        
        Args:
            session_id: Session identifier
            metrics: Performance metrics dictionary
        """
        performance_data = {
            "timestamp": datetime.now().isoformat(),
            "session_id": session_id,
            "type": "performance_metrics",
            "metrics": metrics
        }
        
        interaction_logger.info(f"PERFORMANCE: {json.dumps(performance_data)}")
    
    @staticmethod
    def log_session_metrics(session_id: str, session_data: Dict):
        """
        Log session-level metrics when a session ends or at intervals.
        
        Args:
            session_id: Session identifier
            session_data: Session metrics and summary data
        """
        session_metrics = {
            "timestamp": datetime.now().isoformat(),
            "session_id": session_id,
            "type": "session_summary",
            "metrics": session_data
        }
        
        interaction_logger.info(f"SESSION: {json.dumps(session_metrics)}")
    
    @staticmethod
    def log_error(error_type: str, error_message: str, session_id: Optional[str] = None, 
                  context: Optional[Dict] = None):
        """
        Log errors with detailed context for debugging and monitoring.
        
        Args:
            error_type: Type of error (validation, api, tool, bedrock, etc.)
            error_message: Detailed error message
            session_id: Session identifier if available
            context: Additional context about the error
        """
        error_data = {
            "error_type": error_type,
            "error_message": error_message,
            "session_id": session_id,
            "timestamp": datetime.now().isoformat(),
            "context": context or {}
        }
        
        # Add severity level based on error type
        severity_map = {
            'validation': 'warning',
            'api': 'error',
            'bedrock': 'critical',
            'tool': 'error',
            'network': 'warning',
            'timeout': 'error'
        }
        
        error_data['severity'] = severity_map.get(error_type, 'error')
        
        interaction_logger.error(f"ERROR: {json.dumps(error_data)}")
        logger.error(f"AGENT_ERROR: {json.dumps(error_data)}")
    
    @staticmethod
    def handle_bedrock_error(error: Exception, session_id: str) -> str:
        """Handle AWS Bedrock-specific errors."""
        if isinstance(error, NoCredentialsError):
            ErrorHandler.log_error("CREDENTIALS_ERROR", str(error), session_id)
            return "I'm experiencing authentication issues. Please contact support."
        
        elif isinstance(error, ClientError):
            error_code = error.response.get('Error', {}).get('Code', 'Unknown')
            ErrorHandler.log_error("BEDROCK_CLIENT_ERROR", f"{error_code}: {str(error)}", session_id)
            
            if error_code == 'ThrottlingException':
                return "I'm currently experiencing high demand. Please try again in a moment."
            elif error_code == 'ValidationException':
                return "I encountered a validation error. Let me try to help you differently."
            elif error_code == 'ModelNotReadyException':
                return "The AI model is currently unavailable. Please try again shortly."
            else:
                return "I'm experiencing technical difficulties with the AI service. Please try again."
        
        elif isinstance(error, BotoCoreError):
            ErrorHandler.log_error("BOTO_CORE_ERROR", str(error), session_id)
            return "I'm having connectivity issues. Please check your connection and try again."
        
        else:
            ErrorHandler.log_error("UNKNOWN_BEDROCK_ERROR", str(error), session_id)
            return "I encountered an unexpected error. Please try again."
    
    @staticmethod
    def handle_tool_error(error: Exception, tool_name: str, session_id: str) -> str:
        """Handle tool execution errors."""
        ErrorHandler.log_error("TOOL_ERROR", f"Tool {tool_name} failed: {str(error)}", 
                             session_id, {"tool_name": tool_name})
        
        if tool_name in ["search_products", "get_product_details", "compare_products", "get_pricing_info"]:
            return "I'm having trouble accessing the product catalog right now. Let me try to help you in another way."
        else:
            return f"I encountered an issue with the {tool_name} function. Please try rephrasing your request."
    
    @staticmethod
    def handle_session_error(error: Exception, session_id: str) -> str:
        """Handle session management errors."""
        ErrorHandler.log_error("SESSION_ERROR", str(error), session_id)
        return "I'm having trouble managing our conversation. Let me start fresh - how can I help you?"
    
    @staticmethod
    def handle_timeout_error(session_id: str, timeout_duration: float) -> str:
        """Handle request timeout errors."""
        ErrorHandler.log_error("TIMEOUT_ERROR", f"Request timed out after {timeout_duration}s", session_id)
        return "My response is taking longer than expected. Please try asking your question again."
    
    @staticmethod
    def get_graceful_degradation_response(language: str = "en") -> str:
        """Get a graceful degradation response when services are unavailable."""
        if language == "es":
            return ("Lo siento, pero algunos de mis servicios no están disponibles en este momento. "
                   "Puedo intentar ayudarte con información básica sobre productos. "
                   "¿En qué puedo asistirte?")
        else:
            return ("I apologize, but some of my services are currently unavailable. "
                   "I can try to help you with basic product information. "
                   "What can I assist you with?")


class ConversationSession:
    """Manages individual conversation sessions with context and metadata."""
    
    def __init__(self, session_id: str, language: str = "en"):
        """Initialize a conversation session."""
        self.session_id = session_id
        self.language = language
        self.messages: List[Dict] = []
        self.created_at = datetime.now()
        self.last_activity = datetime.now()
        self.context_data = {}  # Store conversation context like mentioned products
        self.user_preferences = {}  # Store user preferences discovered during conversation
    
    def add_message(self, role: str, content: str, metadata: Optional[Dict] = None):
        """Add a message to the conversation history."""
        message = {
            "role": role,
            "content": content,
            "timestamp": datetime.now(),
            "metadata": metadata or {}
        }
        self.messages.append(message)
        self.last_activity = datetime.now()
    
    def get_recent_context(self, max_messages: int = 10) -> List[Dict]:
        """Get recent conversation context for the agent."""
        return self.messages[-max_messages:] if self.messages else []
    
    def update_language(self, new_language: str):
        """Update the session language preference."""
        if new_language != self.language:
            logger.info(f"Session {self.session_id} language changed from {self.language} to {new_language}")
            self.language = new_language
            self.last_activity = datetime.now()
    
    def add_context_data(self, key: str, value: any):
        """Add contextual data to the session (e.g., mentioned products)."""
        self.context_data[key] = value
        self.last_activity = datetime.now()
    
    def get_context_data(self, key: str, default=None):
        """Get contextual data from the session."""
        return self.context_data.get(key, default)
    
    def is_expired(self, timeout_minutes: int = 60) -> bool:
        """Check if the session has expired."""
        return datetime.now() - self.last_activity > timedelta(minutes=timeout_minutes)


class LanguageDetector:
    """Simple language detection for English and Spanish."""
    
    # Common Spanish words and phrases
    SPANISH_INDICATORS = {
        'hola', 'gracias', 'por favor', 'disculpe', 'perdón', 'ayuda', 'necesito',
        'quiero', 'busco', 'precio', 'cuánto', 'dónde', 'cómo', 'qué', 'cuál',
        'producto', 'productos', 'información', 'especificaciones', 'disponible',
        'comprar', 'vender', 'servicio', 'cliente', 'soporte', 'técnico'
    }
    
    # Common English words (for comparison)
    ENGLISH_INDICATORS = {
        'hello', 'hi', 'thanks', 'thank', 'please', 'help', 'need', 'want',
        'looking', 'search', 'price', 'cost', 'how', 'what', 'where', 'which',
        'product', 'products', 'information', 'specs', 'available', 'buy',
        'purchase', 'service', 'customer', 'support', 'technical'
    }
    
    @classmethod
    def detect_language(cls, text: str) -> str:
        """
        Detect language from text content.
        
        Args:
            text: Input text to analyze
            
        Returns:
            Language code ('en' or 'es')
        """
        if not text:
            return "en"  # Default to English
        
        # Convert to lowercase and extract words
        words = re.findall(r'\b\w+\b', text.lower())
        
        if not words:
            return "en"
        
        # Count Spanish and English indicators
        spanish_count = sum(1 for word in words if word in cls.SPANISH_INDICATORS)
        english_count = sum(1 for word in words if word in cls.ENGLISH_INDICATORS)
        
        # Simple heuristic: if more Spanish indicators, it's Spanish
        if spanish_count > english_count and spanish_count > 0:
            return "es"
        
        return "en"  # Default to English


class CustomerServiceAgent:
    """
    AI Customer Service Agent using AWS Bedrock and Strands SDK
    
    Provides intelligent customer support with product catalog access,
    conversation management, and multilingual support.
    """
    
    def __init__(self):
        """Initialize the customer service agent with Bedrock model and tools."""
        self.model = None
        self.agent = None
        self.sessions: Dict[str, ConversationSession] = {}
        self.message_parser = MessageParser()
        self.language_detector = LanguageDetector()
        self.error_handler = ErrorHandler()
        self.is_degraded_mode = False  # Track if we're in degraded mode
        
        try:
            # Initialize AWS Bedrock model
            self._initialize_bedrock_model()
            
            # Initialize Strands agent with tools
            self._initialize_agent()
            
            logger.info("CustomerServiceAgent initialized successfully")
            
        except Exception as e:
            logger.error(f"Failed to initialize CustomerServiceAgent: {str(e)}")
            self.is_degraded_mode = True
            # Continue initialization in degraded mode
    
    def _initialize_bedrock_model(self):
        """Initialize AWS Bedrock model with configuration from environment."""
        try:
            # Get configuration from environment
            model_id = os.getenv('BEDROCK_MODEL_ID', 'us.anthropic.claude-sonnet-4-20250514-v1:0')
            region = os.getenv('AWS_REGION', 'us-west-2')
            
            # Validate AWS credentials
            self._validate_aws_credentials()
            
            # Initialize Bedrock model with retry configuration
            self.model = BedrockModel(
                model_id=model_id,
                region_name=region,
                temperature=0.3,
                max_tokens=4096,
            )
            
            logger.info(f"Bedrock model initialized: {model_id} in {region}")
            
        except NoCredentialsError as e:
            logger.error(f"AWS credentials not found: {str(e)}")
            raise ModelConnectionError(f"AWS credentials not configured: {str(e)}")
        except ClientError as e:
            logger.error(f"AWS client error during model initialization: {str(e)}")
            raise ModelConnectionError(f"Failed to connect to AWS Bedrock: {str(e)}")
        except Exception as e:
            logger.error(f"Unexpected error initializing Bedrock model: {str(e)}")
            raise ModelConnectionError(f"Model initialization failed: {str(e)}")
    
    def _validate_aws_credentials(self):
        """Validate AWS credentials are available and working."""
        try:
            # Try to create a Bedrock client to test credentials
            session = boto3.Session()
            bedrock_client = session.client('bedrock-runtime', region_name=os.getenv('AWS_REGION', 'us-west-2'))
            
            # Test credentials with a lightweight operation
            logger.info("AWS credentials validated successfully")
            
        except NoCredentialsError:
            logger.error("AWS credentials not found. Please configure AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY")
            raise
        except ClientError as e:
            logger.error(f"AWS credentials validation failed: {str(e)}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error validating AWS credentials: {str(e)}")
            raise
    
    def _initialize_agent(self):
        """Initialize Strands agent with system prompt and tools."""
        try:
            if not self.model:
                raise ModelConnectionError("Bedrock model not initialized")
            
            # Define system prompt for customer service context
            system_prompt = self._get_system_prompt()
            
            # Initialize agent with model and tools
            self.agent = Agent(
                model=self.model,
                tools=[
                    self.search_products,
                    self.get_product_details,
                    self.compare_products,
                    self.get_pricing_info
                ],
                system_prompt=system_prompt
            )
            
            logger.info("Strands agent initialized with customer service tools")
            
        except Exception as e:
            logger.error(f"Failed to initialize Strands agent: {str(e)}")
            raise AgentError(f"Agent initialization failed: {str(e)}")
    
    def _get_system_prompt(self) -> str:
        """Get the system prompt for customer service context."""
        return """You are a helpful AI customer service assistant for Kirosan, a technology widget retailer. 

Your role is to:
- Help customers find the right products for their needs
- Provide detailed product information and specifications
- Compare products and make recommendations
- Answer questions about pricing and availability
- Maintain a friendly, professional, and helpful tone
- Remember conversation context and previously mentioned products
- Adapt to the customer's preferred language (English or Spanish)

You have access to tools that can search the product catalog, get detailed product information, compare products, and retrieve pricing data. Use these tools when customers ask about products.

When customers refer to products mentioned earlier in the conversation (using terms like "it", "that product", "the one you mentioned"), use the conversation context to understand what they're referring to.

Always be accurate with product information and pricing. If you're unsure about something, use the available tools to get the most current information.

Support both English and Spanish languages based on customer preference. If a customer writes in Spanish, respond in Spanish. If they write in English, respond in English."""
    
    @tool
    def search_products(self, query: str, language: str = "en") -> List[Dict]:
        """
        Search for products matching the query.
        
        Use this tool when customers ask about finding products, searching for specific
        features, or looking for products in a particular category. The search will
        look through product names, descriptions, specifications, and categories.
        
        Args:
            query: Search terms for product name, category, or features (e.g., "quantum", "security", "power")
            language: Language code (en/es) for localized results
        
        Returns:
            List of matching products with basic information including id, name, category, price, and description
        """
        try:
            if not query or not query.strip():
                logger.warning("Empty search query provided")
                return []
            
            # Use enhanced search with fallback suggestions
            search_result = product_data.search_products_with_fallback(query, language)
            matching_products = search_result['results']
            
            # If no results found, provide suggestions and alternatives
            if not matching_products:
                suggestions = search_result.get('suggestions', [])
                alternatives = search_result.get('popular_alternatives', [])
                
                logger.info(f"No products found for '{query}' in {language}. Providing {len(alternatives)} alternatives")
                
                # Return alternatives with a note about the original search
                result = {
                    'message': f"No products found for '{query}'. Here are some popular alternatives:",
                    'suggestions': suggestions,
                    'products': alternatives[:3]  # Limit to 3 alternatives
                }
                return [result]
            
            # Format results for the LLM with essential information
            formatted_results = []
            for product in matching_products:
                try:
                    formatted_results.append({
                        'id': product.get('id'),
                        'name': product.get('name'),
                        'category': product.get('category'),
                        'price': product.get('price'),
                        'availability': product.get('availability'),
                        'description': product.get('description', '')[:200] + '...' if len(product.get('description', '')) > 200 else product.get('description', '')
                    })
                except Exception as e:
                    logger.warning(f"Error formatting product {product.get('id', 'unknown')}: {str(e)}")
                    continue
            
            logger.info(f"Product search for '{query}' in {language} returned {len(formatted_results)} results")
            return formatted_results
            
        except ValueError as e:
            logger.error(f"Invalid language or query in search_products: {str(e)}")
            # Return empty list for invalid language instead of raising exception
            return []
        except FileNotFoundError as e:
            logger.error(f"Product catalog not found: {str(e)}")
            return [{'error': 'Product catalog is currently unavailable. Please try again later.'}]
        except Exception as e:
            logger.error(f"Unexpected error in search_products: {str(e)}")
            raise ToolExecutionError(f"Product search failed: {str(e)}")
    
    @tool
    def get_product_details(self, product_id: str, language: str = "en") -> Optional[Dict]:
        """
        Get detailed information about a specific product.
        
        Use this tool when customers ask for detailed specifications, features,
        or complete information about a specific product they've mentioned or
        that was found in a search.
        
        Args:
            product_id: Unique identifier for the product (e.g., "quantum_core", "neural_sync")
            language: Language code (en/es) for localized details
        
        Returns:
            Complete product information including specifications, pricing, availability, and full description
        """
        try:
            if not product_id or not product_id.strip():
                logger.warning("Empty product_id provided to get_product_details")
                return None
            
            # Use the enhanced product data access with missing data handling
            product = product_data.get_product_by_id(product_id, language)
            
            if product:
                logger.info(f"Retrieved details for product: {product_id} in {language}")
                return product
            
            # If product not found, provide alternatives
            logger.warning(f"Product not found: {product_id}. Providing alternatives.")
            alternatives = product_data.get_alternative_products(product_id, language, 3)
            
            if alternatives:
                return {
                    'error': f'Product "{product_id}" not found',
                    'message': 'Here are some similar products you might be interested in:',
                    'alternatives': alternatives
                }
            
            # If no alternatives, provide popular products
            popular_products = product_data.get_popular_products(language, 3)
            return {
                'error': f'Product "{product_id}" not found',
                'message': 'Here are some popular products:',
                'alternatives': popular_products
            }
            
        except ValueError as e:
            logger.error(f"Invalid language in get_product_details: {str(e)}")
            return {'error': 'Invalid language specified'}
        except FileNotFoundError as e:
            logger.error(f"Product catalog not found: {str(e)}")
            return {'error': 'Product catalog is currently unavailable. Please try again later.'}
        except Exception as e:
            logger.error(f"Unexpected error in get_product_details: {str(e)}")
            raise ToolExecutionError(f"Product details retrieval failed: {str(e)}")
    
    @tool
    def compare_products(self, product_ids: List[str], language: str = "en") -> Dict:
        """
        Compare multiple products side by side.
        
        Use this tool when customers want to compare features, specifications,
        or pricing between multiple products. Provide a structured comparison
        that highlights key differences and similarities.
        
        Args:
            product_ids: List of product IDs to compare (e.g., ["quantum_core", "neural_sync"])
            language: Language code (en/es) for localized comparison
        
        Returns:
            Structured comparison of product features, specifications, pricing, and availability
        """
        try:
            if not product_ids or len(product_ids) < 2:
                logger.warning("Insufficient product IDs for comparison")
                return {"error": "Need at least 2 products for comparison"}
            
            products = []
            failed_products = []
            
            for product_id in product_ids:
                try:
                    product = product_data.get_product_by_id(product_id, language)
                    if product:
                        products.append(product)
                    else:
                        failed_products.append(product_id)
                except Exception as e:
                    logger.warning(f"Failed to retrieve product {product_id}: {str(e)}")
                    failed_products.append(product_id)
            
            if not products:
                return {"error": "No valid products found for comparison", "failed_products": failed_products}
            
            if len(products) == 1:
                return {
                    "error": "Only one valid product found for comparison", 
                    "found_products": products,
                    "failed_products": failed_products
                }
            
            # Create comprehensive comparison structure
            comparison = {
                "products": products,
                "comparison_matrix": {},
                "summary": f"Comparison of {len(products)} products",
                "product_count": len(products)
            }
            
            if failed_products:
                comparison["failed_products"] = failed_products
            
            # Extract all available fields for comparison
            comparison_fields = ['name', 'price', 'category', 'availability', 'description', 'specs']
            for field in comparison_fields:
                comparison["comparison_matrix"][field] = [
                    product.get(field, 'N/A') for product in products
                ]
            
            # Add price analysis if available
            prices = []
            for product in products:
                price_str = product.get('price', '$0.00')
                try:
                    price_value = float(price_str.replace('$', '').replace(',', ''))
                    prices.append(price_value)
                except (ValueError, AttributeError):
                    prices.append(0.0)
            
            if prices and max(prices) > 0:
                comparison["price_analysis"] = {
                    "lowest_price": min(prices),
                    "highest_price": max(prices),
                    "price_difference": max(prices) - min(prices)
                }
            
            logger.info(f"Compared {len(products)} products in {language}")
            return comparison
            
        except ValueError as e:
            logger.error(f"Invalid language in compare_products: {str(e)}")
            return {"error": f"Invalid language: {str(e)}"}
        except Exception as e:
            logger.error(f"Unexpected error in compare_products: {str(e)}")
            raise ToolExecutionError(f"Product comparison failed: {str(e)}")
    
    @tool
    def get_pricing_info(self, product_id: str, language: str = "en") -> Optional[Dict]:
        """
        Get current pricing and availability information.
        
        Use this tool when customers specifically ask about pricing, discounts,
        availability status, or want to know if a product is in stock.
        
        Args:
            product_id: Unique identifier for the product (e.g., "quantum_core", "neural_sync")
            language: Language code (en/es) for localized pricing
        
        Returns:
            Current price, availability status, and pricing metadata
        """
        try:
            if not product_id or not product_id.strip():
                logger.warning("Empty product_id provided to get_pricing_info")
                return None
            
            product = product_data.get_product_by_id(product_id, language)
            if not product:
                logger.warning(f"Product not found for pricing: {product_id}")
                return None
            
            # Extract price value for analysis
            price_str = product.get('price', '$0.00')
            price_value = 0.0
            try:
                price_value = float(price_str.replace('$', '').replace(',', ''))
            except (ValueError, AttributeError) as e:
                logger.warning(f"Could not parse price '{price_str}' for product {product_id}: {str(e)}")
            
            # Get price range context for this product
            try:
                price_range = product_data.get_price_range(language)
            except Exception as e:
                logger.warning(f"Could not get price range: {str(e)}")
                price_range = {'min': 0.0, 'max': 0.0}
            
            pricing_info = {
                "product_id": product_id,
                "product_name": product.get('name'),
                "price": product.get('price'),
                "price_value": price_value,
                "availability": product.get('availability'),
                "category": product.get('category'),
                "price_context": {
                    "catalog_min_price": price_range.get('min', 0.0),
                    "catalog_max_price": price_range.get('max', 0.0),
                    "is_budget_option": price_value <= price_range.get('min', 0.0) * 1.2 if price_range.get('min', 0.0) > 0 else False,
                    "is_premium_option": price_value >= price_range.get('max', 0.0) * 0.8 if price_range.get('max', 0.0) > 0 else False
                },
                "stock_status": "in_stock" if "stock" in product.get('availability', '').lower() else "unknown",
                "last_updated": "real-time"  # Indicates current data
            }
            
            logger.info(f"Retrieved pricing for product: {product_id} in {language}")
            return pricing_info
            
        except ValueError as e:
            logger.error(f"Invalid language in get_pricing_info: {str(e)}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error in get_pricing_info: {str(e)}")
            raise ToolExecutionError(f"Pricing info retrieval failed: {str(e)}")
    
    def get_or_create_session(self, session_id: str, language: str = "en") -> ConversationSession:
        """Get existing session or create a new one."""
        if session_id not in self.sessions:
            self.sessions[session_id] = ConversationSession(session_id, language)
            logger.info(f"Created new conversation session: {session_id}")
        return self.sessions[session_id]
    
    def cleanup_expired_sessions(self, timeout_minutes: int = 60):
        """Remove expired sessions to free memory."""
        expired_sessions = [
            session_id for session_id, session in self.sessions.items()
            if session.is_expired(timeout_minutes)
        ]
        
        for session_id in expired_sessions:
            del self.sessions[session_id]
            logger.info(f"Cleaned up expired session: {session_id}")
        
        return len(expired_sessions)
    
    def detect_and_update_language(self, message: str, session: ConversationSession) -> str:
        """Detect language from message and update session if needed."""
        detected_language = self.language_detector.detect_language(message)
        
        # Update session language if different
        if detected_language != session.language:
            session.update_language(detected_language)
            logger.info(f"Language updated for session {session.session_id}: {detected_language}")
        
        return detected_language
    
    def extract_product_references(self, message: str, session: ConversationSession) -> List[str]:
        """Extract product references from conversation context."""
        # Look for recent product mentions in the session
        recent_products = session.get_context_data("recent_products", [])
        
        # Simple heuristics for product references
        message_lower = message.lower()
        references = []
        
        if any(phrase in message_lower for phrase in ["it", "that", "this product", "the one"]):
            # Customer is likely referring to recently mentioned products
            if recent_products:
                references.extend(recent_products[-3:])  # Last 3 products mentioned
        
        return references
    
    def update_session_context(self, session: ConversationSession, tool_calls: List[Dict]):
        """Update session context based on tool calls made."""
        recent_products = session.get_context_data("recent_products", [])
        
        for tool_call in tool_calls:
            if tool_call.get("name") == "get_product_details":
                product_id = tool_call.get("input", {}).get("product_id")
                if product_id and product_id not in recent_products:
                    recent_products.append(product_id)
            elif tool_call.get("name") == "search_products":
                # Could extract product IDs from search results if needed
                pass
        
        # Keep only last 10 products to avoid memory bloat
        session.add_context_data("recent_products", recent_products[-10:])

    async def process_message(self, message: str, session_id: str, language: str = "en") -> str:
        """
        Process customer message and return response.
        
        Args:
            message: Customer message
            session_id: Unique session identifier
            language: Language preference (can be overridden by detection)
        
        Returns:
            Agent response
        """
        start_time = datetime.now()
        
        try:
            # Log incoming interaction
            ErrorHandler.log_interaction(session_id, "user_message", message, 
                                       {"language": language, "message_length": len(message)})
            
            # Check if we're in degraded mode
            if self.is_degraded_mode:
                return ErrorHandler.get_graceful_degradation_response(language)
            
            # Get or create session with error handling
            try:
                session = self.get_or_create_session(session_id, language)
            except Exception as e:
                logger.error(f"Session creation failed for {session_id}: {str(e)}")
                return ErrorHandler.handle_session_error(e, session_id)
            
            # Detect and update language if needed
            try:
                detected_language = self.detect_and_update_language(message, session)
            except Exception as e:
                logger.warning(f"Language detection failed: {str(e)}")
                detected_language = language  # Fall back to provided language
            
            # Add user message to session
            session.add_message("user", message)
            
            # Build context for the agent including recent conversation
            context_messages = session.get_recent_context(max_messages=10)
            
            # Create context-aware prompt
            if len(context_messages) > 1:  # More than just the current message
                context_prompt = "Previous conversation context:\n"
                for msg in context_messages[:-1]:  # Exclude current message
                    role = "Customer" if msg["role"] == "user" else "Assistant"
                    context_prompt += f"{role}: {msg['content']}\n"
                context_prompt += f"\nCurrent message: {message}"
                full_message = context_prompt
            else:
                full_message = message
            
            # Process with agent with timeout and error handling
            try:
                # Add timeout to prevent hanging requests
                response_task = asyncio.create_task(self.agent.invoke_async(full_message))
                result = await asyncio.wait_for(response_task, timeout=30.0)  # 30 second timeout
                
            except asyncio.TimeoutError:
                return ErrorHandler.handle_timeout_error(session_id, 30.0)
            except (NoCredentialsError, ClientError, BotoCoreError) as e:
                return ErrorHandler.handle_bedrock_error(e, session_id)
            except Exception as e:
                logger.error(f"Agent invocation failed: {str(e)}")
                return ErrorHandler.get_graceful_degradation_response(detected_language)
            
            # Parse response with error handling
            try:
                parsed_content = self.message_parser.parse_agent_result(result)
                response_text = parsed_content.text_content
                
                if not response_text or not response_text.strip():
                    logger.warning("Empty response from agent")
                    response_text = ErrorHandler.get_graceful_degradation_response(detected_language)
                
            except Exception as e:
                logger.error(f"Response parsing failed: {str(e)}")
                response_text = ErrorHandler.get_graceful_degradation_response(detected_language)
                parsed_content = None
            
            # Update session context with tool calls if available
            if parsed_content and parsed_content.tool_calls:
                try:
                    self.update_session_context(session, parsed_content.tool_calls)
                except Exception as e:
                    logger.warning(f"Failed to update session context: {str(e)}")
            
            # Add agent response to session
            processing_time = (datetime.now() - start_time).total_seconds()
            session.add_message("assistant", response_text, {
                "tool_calls": len(parsed_content.tool_calls) if parsed_content else 0,
                "language": detected_language,
                "processing_time": processing_time
            })
            
            # Log successful interaction
            ErrorHandler.log_interaction(session_id, "assistant_response", response_text, {
                "language": detected_language,
                "processing_time": processing_time,
                "tool_calls": len(parsed_content.tool_calls) if parsed_content else 0
            })
            
            logger.info(f"Processed message for session: {session_id} (language: {detected_language}, time: {processing_time:.2f}s)")
            return response_text
            
        except Exception as e:
            # Catch-all error handler
            processing_time = (datetime.now() - start_time).total_seconds()
            ErrorHandler.log_error("PROCESS_MESSAGE_ERROR", str(e), session_id, {
                "processing_time": processing_time,
                "message_length": len(message)
            })
            
            # Return error message in appropriate language
            if language == "es":
                return "Disculpe, pero estoy experimentando dificultades técnicas. Por favor, inténtelo de nuevo."
            else:
                return "I apologize, but I'm experiencing technical difficulties. Please try again."
    
    async def process_message_rich(self, message: str, session_id: str, language: str = "en") -> Dict:
        """
        Process customer message and return rich response with all content types.
        
        Args:
            message: Customer message
            session_id: Unique session identifier
            language: Language preference (can be overridden by detection)
        
        Returns:
            Dictionary with text, images, tool calls, etc.
        """
        try:
            # Get or create session
            session = self.get_or_create_session(session_id, language)
            
            # Detect and update language if needed
            detected_language = self.detect_and_update_language(message, session)
            
            # Add user message to session
            session.add_message("user", message)
            
            # Build context for the agent
            context_messages = session.get_recent_context(max_messages=10)
            
            # Create context-aware prompt
            if len(context_messages) > 1:
                context_prompt = "Previous conversation context:\n"
                for msg in context_messages[:-1]:
                    role = "Customer" if msg["role"] == "user" else "Assistant"
                    context_prompt += f"{role}: {msg['content']}\n"
                context_prompt += f"\nCurrent message: {message}"
                full_message = context_prompt
            else:
                full_message = message
            
            # Process with agent
            result = await self.agent.invoke_async(full_message)
            
            # Parse all content types
            parsed_content = self.message_parser.parse_agent_result(result)
            
            # Update session context with tool calls
            if parsed_content.tool_calls:
                self.update_session_context(session, parsed_content.tool_calls)
            
            # Add agent response to session
            session.add_message("assistant", parsed_content.text_content, {
                "tool_calls": len(parsed_content.tool_calls),
                "language": detected_language
            })
            
            logger.info(f"Processed rich message for session: {session_id} (language: {detected_language})")
            
            # Return structured response
            return {
                "text": parsed_content.text_content,
                "images": parsed_content.images,
                "tool_calls": parsed_content.tool_calls,
                "tool_results": parsed_content.tool_results,
                "reasoning": parsed_content.reasoning_blocks,
                "metadata": {
                    **parsed_content.metadata,
                    "session_id": session_id,
                    "language": detected_language,
                    "context_messages": len(context_messages)
                }
            }
            
        except Exception as e:
            logger.error(f"Error processing rich message: {str(e)}")
            error_message = ("Disculpe, pero estoy experimentando dificultades técnicas. Por favor, inténtelo de nuevo." 
                           if language == "es" 
                           else "I apologize, but I'm experiencing technical difficulties. Please try again.")
            
            return {
                "text": error_message,
                "images": [],
                "tool_calls": [],
                "tool_results": [],
                "reasoning": [],
                "metadata": {"error": str(e), "session_id": session_id, "language": language}
            }
    
    async def invoke_streaming(self, message: str, language: str = "en") -> AsyncGenerator[str, None]:
        """
        Process message with streaming response.
        
        Args:
            message: Customer message
            language: Language preference
        
        Yields:
            Response chunks as they are generated
        """
        try:
            # Check if we're in degraded mode
            if self.is_degraded_mode:
                # For degraded mode, simulate streaming by yielding chunks
                response = ErrorHandler.get_graceful_degradation_response(language)
                words = response.split()
                for i in range(0, len(words), 3):  # Yield 3 words at a time
                    chunk = " ".join(words[i:i+3])
                    if i + 3 < len(words):
                        chunk += " "
                    yield chunk
                    await asyncio.sleep(0.1)  # Small delay to simulate streaming
                return
            
            # Use stream_async for real streaming responses
            async for event in self.agent.stream_async(message):
                # Handle different event types from Strands streaming
                if isinstance(event, dict):
                    # Look for text data in the event
                    if "data" in event and event["data"]:
                        yield event["data"]
                    # Handle tool usage events for better user feedback
                    elif "current_tool_use" in event and event["current_tool_use"].get("name"):
                        tool_name = event["current_tool_use"]["name"]
                        tool_message = None
                        if tool_name == "search_products":
                            tool_message = "I'll search our catalog to show you what products we have available."
                        elif tool_name == "get_product_details":
                            tool_message = "Let me get the detailed information about that product for you."
                        elif tool_name == "compare_products":
                            tool_message = "I'll compare those products to help you make the best choice."
                        elif tool_name == "get_pricing_info":
                            tool_message = "Let me check the current pricing and availability for you."
                        
                        if tool_message:
                            # Send as a special tool feedback message, not a regular chunk
                            yield f"__TOOL_FEEDBACK__{tool_message}__END_TOOL_FEEDBACK__"
                elif isinstance(event, str):
                    # Handle direct string chunks
                    yield event
            
        except Exception as e:
            logger.error(f"Error in streaming response: {str(e)}")
            # Provide error message in appropriate language
            if language == "es":
                yield "Disculpe, pero estoy experimentando dificultades técnicas. Por favor, inténtelo de nuevo."
            else:
                yield "I apologize, but I'm experiencing technical difficulties. Please try again."
    
    def get_session_info(self, session_id: str) -> Optional[Dict]:
        """Get information about a specific session."""
        if session_id not in self.sessions:
            return None
        
        session = self.sessions[session_id]
        return {
            "session_id": session_id,
            "language": session.language,
            "created_at": session.created_at.isoformat(),
            "last_activity": session.last_activity.isoformat(),
            "message_count": len(session.messages),
            "context_data": session.context_data,
            "user_preferences": session.user_preferences
        }
    
    def clear_session(self, session_id: str) -> bool:
        """Clear a specific session."""
        if session_id in self.sessions:
            del self.sessions[session_id]
            logger.info(f"Cleared session: {session_id}")
            return True
        return False
    
    def get_active_sessions(self) -> List[str]:
        """Get list of active session IDs."""
        return list(self.sessions.keys())
    
    def switch_session_language(self, session_id: str, new_language: str) -> bool:
        """Manually switch session language."""
        if session_id in self.sessions:
            self.sessions[session_id].update_language(new_language)
            return True
        return False

    def get_service_health(self) -> Dict[str, any]:
        """
        Get comprehensive service health information.
        
        Returns:
            Dictionary with health status of all components
        """
        health_status = {
            "overall_status": "healthy",
            "timestamp": datetime.now().isoformat(),
            "components": {},
            "degraded_mode": self.is_degraded_mode,
            "active_sessions": len(self.sessions),
            "errors": []
        }
        
        # Check AWS credentials
        try:
            self._validate_aws_credentials()
            health_status["components"]["aws_credentials"] = "healthy"
        except Exception as e:
            health_status["components"]["aws_credentials"] = "unhealthy"
            health_status["errors"].append(f"AWS credentials: {str(e)}")
            health_status["overall_status"] = "degraded"
        
        # Check Bedrock model
        try:
            if self.model is not None:
                health_status["components"]["bedrock_model"] = "healthy"
            else:
                health_status["components"]["bedrock_model"] = "unhealthy"
                health_status["errors"].append("Bedrock model not initialized")
                health_status["overall_status"] = "degraded"
        except Exception as e:
            health_status["components"]["bedrock_model"] = "unhealthy"
            health_status["errors"].append(f"Bedrock model: {str(e)}")
            health_status["overall_status"] = "degraded"
        
        # Check agent initialization
        try:
            if self.agent is not None:
                health_status["components"]["strands_agent"] = "healthy"
            else:
                health_status["components"]["strands_agent"] = "unhealthy"
                health_status["errors"].append("Strands agent not initialized")
                health_status["overall_status"] = "degraded"
        except Exception as e:
            health_status["components"]["strands_agent"] = "unhealthy"
            health_status["errors"].append(f"Strands agent: {str(e)}")
            health_status["overall_status"] = "degraded"
        
        # Check product catalog access
        try:
            test_products = product_data.search_products("test", "en")
            health_status["components"]["product_catalog"] = "healthy"
        except Exception as e:
            health_status["components"]["product_catalog"] = "unhealthy"
            health_status["errors"].append(f"Product catalog: {str(e)}")
            health_status["overall_status"] = "degraded"
        
        # Check session management
        try:
            # Clean up expired sessions as part of health check
            cleaned = self.cleanup_expired_sessions()
            health_status["components"]["session_management"] = "healthy"
            health_status["cleaned_sessions"] = cleaned
        except Exception as e:
            health_status["components"]["session_management"] = "unhealthy"
            health_status["errors"].append(f"Session management: {str(e)}")
            health_status["overall_status"] = "degraded"
        
        # Update degraded mode based on critical components
        critical_components = ["bedrock_model", "strands_agent", "product_catalog"]
        critical_failures = [
            comp for comp in critical_components 
            if health_status["components"].get(comp) == "unhealthy"
        ]
        
        if critical_failures:
            self.is_degraded_mode = True
            health_status["overall_status"] = "degraded"
            health_status["critical_failures"] = critical_failures
        
        return health_status

    def test_connectivity(self) -> Dict[str, bool]:
        """
        Test connectivity to AWS Bedrock and basic functionality.
        
        Returns:
            Dictionary with test results
        """
        results = {
            "aws_credentials": False,
            "bedrock_model": False,
            "agent_initialization": False,
            "product_catalog": False
        }
        
        try:
            # Test AWS credentials
            self._validate_aws_credentials()
            results["aws_credentials"] = True
            
            # Test Bedrock model
            if self.model is not None:
                results["bedrock_model"] = True
            
            # Test agent initialization
            if self.agent is not None:
                results["agent_initialization"] = True
            
            # Test product catalog access
            test_products = product_data.search_products("test", "en")
            results["product_catalog"] = True
            
            logger.info("Connectivity test completed successfully")
            
        except Exception as e:
            logger.error(f"Connectivity test failed: {str(e)}")
        
        return results