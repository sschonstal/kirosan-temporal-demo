"""
Mock Customer Service Agent

A mock implementation for testing and development when AWS Bedrock
is not available or credentials are not configured.
"""

import logging
import json
import os
import asyncio
from typing import Dict, List, Optional, AsyncGenerator

logger = logging.getLogger(__name__)


class MockCustomerSupportAgent:
    """
    Mock customer service agent for testing and development.
    
    Provides basic responses without requiring AWS Bedrock connectivity.
    """
    
    def __init__(self):
        """Initialize mock agent."""
        self.session_contexts: Dict[str, List[Dict]] = {}
        logger.info("MockCustomerSupportAgent initialized")
    
    def search_products(self, query: str, language: str = "en") -> List[Dict]:
        """Mock product search."""
        try:
            # Load product catalog
            catalog_file = f"config/products_{language}.json"
            if not os.path.exists(catalog_file):
                catalog_file = "config/products_en.json"
            
            with open(catalog_file, 'r', encoding='utf-8') as f:
                products = json.load(f)
            
            # Return first 3 products as mock results
            return products[:3] if products else []
            
        except Exception as e:
            logger.error(f"Mock search error: {str(e)}")
            return []
    
    def get_product_details(self, product_id: str, language: str = "en") -> Optional[Dict]:
        """Mock product details retrieval."""
        try:
            catalog_file = f"config/products_{language}.json"
            if not os.path.exists(catalog_file):
                catalog_file = "config/products_en.json"
            
            with open(catalog_file, 'r', encoding='utf-8') as f:
                products = json.load(f)
            
            for product in products:
                if product.get('id') == product_id:
                    return product
            
            return None
            
        except Exception as e:
            logger.error(f"Mock product details error: {str(e)}")
            return None
    
    async def process_message(self, message: str, session_id: str, language: str = "en") -> str:
        """Mock message processing with better product responses."""
        # Initialize session if needed
        if session_id not in self.session_contexts:
            self.session_contexts[session_id] = []
        
        # Add message to context
        self.session_contexts[session_id].append({
            "role": "user",
            "content": message
        })
        
        # Generate mock response based on message content
        message_lower = message.lower()
        
        if any(word in message_lower for word in ['hello', 'hi', 'hey']):
            response = "Hello! I'm here to help you with information about our products. How can I assist you today?"
        elif any(word in message_lower for word in ['product', 'widget', 'tech', 'show', 'catalog', 'available']):
            response = """I'd be happy to show you our innovative tech widgets! Here are some of our featured products:

**QuantumCore Processor** - $299.99
Advanced quantum computing widget for high-performance tasks with 8-qubit processing power.

**NeuralSync Hub** - $199.99  
AI-powered synchronization widget for seamless device integration with ML-based optimization.

**PhotonBeam Transmitter** - $249.99
High-speed optical data transmission widget with 10 Gbps transfer rate and 100m range.

**DataVault Encryptor** - $179.99
Military-grade encryption widget for data security with quantum-resistant algorithms.

Would you like more details about any of these products?"""
        elif any(word in message_lower for word in ['price', 'cost', 'pricing']):
            response = "I can help you with pricing information. Our products range from $179.99 to $599.99. Would you like me to show you some specific products and their prices?"
        elif any(word in message_lower for word in ['compare', 'comparison']):
            response = "I can help you compare our products! Please let me know which specific products you'd like to compare, and I'll provide a detailed comparison."
        elif any(word in message_lower for word in ['quantum', 'quantumcore']):
            response = """**QuantumCore Processor** - $299.99

This is our flagship quantum computing widget featuring:
- 8-qubit processing power
- Advanced quantum algorithms
- High-performance task optimization
- Compatible with existing infrastructure
- 2-year warranty included

Perfect for businesses looking to leverage quantum computing capabilities. Would you like to know more about its specifications or see similar products?"""
        else:
            response = "Thank you for your question! I'm here to help you find the perfect tech widget for your needs. You can ask me about our products, pricing, or specific features you're looking for."
        
        # Add response to context
        self.session_contexts[session_id].append({
            "role": "assistant",
            "content": response
        })
        
        return response
    
    async def invoke_streaming(self, message: str, language: str = "en") -> AsyncGenerator[str, None]:
        """Mock streaming response with realistic delays and tool feedback."""
        response = await self.process_message(message, "mock_session", language)
        
        # Check if this looks like a product search to provide tool feedback
        message_lower = message.lower()
        if any(word in message_lower for word in ['product', 'widget', 'search', 'show', 'catalog']):
            yield "I'll search our catalog to show you what products we have available."
            await asyncio.sleep(0.5)  # Simulate tool execution time
            yield "\n\nLet me search more broadly to show you our complete product catalog:\n\n"
            await asyncio.sleep(0.3)
        
        # Simulate streaming by yielding chunks with realistic delays
        words = response.split()
        chunk_size = 4  # 4 words per chunk for more natural streaming
        
        for i in range(0, len(words), chunk_size):
            chunk = " ".join(words[i:i+chunk_size])
            if i + chunk_size < len(words):
                chunk += " "
            yield chunk
            # Variable delay based on chunk length to simulate natural typing
            delay = min(0.1 + len(chunk) * 0.01, 0.3)
            await asyncio.sleep(delay)
    
    def test_connectivity(self) -> Dict[str, bool]:
        """Mock connectivity test."""
        return {
            "aws_credentials": False,
            "bedrock_model": False,
            "agent_initialization": True,
            "product_catalog": True
        }