"""
Message Parser for Strands SDK AgentResult

A robust helper class for extracting content from AgentResult messages,
supporting multiple content types and future response formats.
"""

import logging
from typing import Dict, List, Optional, Union, Any
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)


class ContentType(Enum):
    """Supported content block types."""
    TEXT = "text"
    IMAGE = "image"
    TOOL_USE = "tool_use"
    TOOL_RESULT = "tool_result"
    REASONING = "reasoning"
    UNKNOWN = "unknown"


@dataclass
class ParsedContent:
    """Structured representation of parsed message content."""
    text_content: str
    images: List[Dict[str, Any]]
    tool_calls: List[Dict[str, Any]]
    tool_results: List[Dict[str, Any]]
    reasoning_blocks: List[str]
    raw_blocks: List[Dict[str, Any]]
    metadata: Dict[str, Any]


class MessageParser:
    """
    Parser for extracting content from Strands SDK AgentResult messages.
    
    Handles multiple content types and provides fallbacks for different
    message formats across various model providers.
    """
    
    def __init__(self, strict_mode: bool = False):
        """
        Initialize the message parser.
        
        Args:
            strict_mode: If True, raises exceptions on parsing errors.
                        If False, logs warnings and continues with fallbacks.
        """
        self.strict_mode = strict_mode
    
    def parse_agent_result(self, result: Any) -> ParsedContent:
        """
        Parse an AgentResult object and extract all content types.
        
        Args:
            result: AgentResult object from Strands SDK
            
        Returns:
            ParsedContent object with structured content
        """
        try:
            # Handle different AgentResult formats
            if hasattr(result, 'message') and result.message:
                return self._parse_message(result.message)
            elif hasattr(result, 'content'):
                # Direct content attribute (alternative format)
                return self._parse_content(result.content)
            else:
                # Fallback: treat entire result as text
                return self._create_text_only_result(str(result))
                
        except Exception as e:
            if self.strict_mode:
                raise
            logger.warning(f"Failed to parse AgentResult: {e}")
            return self._create_text_only_result(str(result))
    
    def get_text_only(self, result: Any) -> str:
        """
        Extract only text content, similar to TypeScript toString().
        
        Args:
            result: AgentResult object from Strands SDK
            
        Returns:
            Concatenated text content
        """
        parsed = self.parse_agent_result(result)
        return parsed.text_content
    
    def _parse_message(self, message: Union[Dict, str, Any]) -> ParsedContent:
        """Parse message attribute from AgentResult."""
        if isinstance(message, dict):
            # Standard format: {"role": "assistant", "content": [...]}
            if 'content' in message:
                return self._parse_content(message['content'])
            else:
                # Non-standard dict format
                return self._parse_dict_message(message)
        elif isinstance(message, str):
            return self._create_text_only_result(message)
        else:
            return self._create_text_only_result(str(message))
    
    def _parse_content(self, content: Union[List, str, Dict, Any]) -> ParsedContent:
        """Parse content blocks from message."""
        if isinstance(content, list):
            return self._parse_content_blocks(content)
        elif isinstance(content, str):
            return self._create_text_only_result(content)
        elif isinstance(content, dict):
            # Single content block
            return self._parse_content_blocks([content])
        else:
            return self._create_text_only_result(str(content))
    
    def _parse_content_blocks(self, blocks: List[Dict]) -> ParsedContent:
        """Parse array of content blocks."""
        text_parts = []
        images = []
        tool_calls = []
        tool_results = []
        reasoning_blocks = []
        raw_blocks = []
        
        for block in blocks:
            if not isinstance(block, dict):
                # Handle non-dict blocks (strings, etc.)
                text_parts.append(str(block))
                continue
            
            raw_blocks.append(block)
            content_type = self._identify_content_type(block)
            
            if content_type == ContentType.TEXT:
                text_parts.append(self._extract_text_content(block))
                
            elif content_type == ContentType.IMAGE:
                images.append(self._extract_image_content(block))
                # Add alt text if available
                if 'alt_text' in block:
                    text_parts.append(f"[Image: {block['alt_text']}]")
                else:
                    text_parts.append("[Image]")
                    
            elif content_type == ContentType.TOOL_USE:
                tool_calls.append(self._extract_tool_use_content(block))
                # Add readable representation
                tool_name = block.get('name', 'unknown_tool')
                text_parts.append(f"[Tool Call: {tool_name}]")
                
            elif content_type == ContentType.TOOL_RESULT:
                tool_results.append(self._extract_tool_result_content(block))
                # Add result summary
                result_preview = str(block.get('content', ''))[:100]
                text_parts.append(f"[Tool Result: {result_preview}...]")
                
            elif content_type == ContentType.REASONING:
                reasoning_text = self._extract_reasoning_content(block)
                reasoning_blocks.append(reasoning_text)
                # Include reasoning in text output
                text_parts.append(f"[Reasoning: {reasoning_text}]")
                
            else:
                # Unknown content type - try to extract any text
                extracted_text = self._extract_any_text(block)
                if extracted_text:
                    text_parts.append(extracted_text)
        
        return ParsedContent(
            text_content='\n'.join(text_parts),
            images=images,
            tool_calls=tool_calls,
            tool_results=tool_results,
            reasoning_blocks=reasoning_blocks,
            raw_blocks=raw_blocks,
            metadata={'total_blocks': len(blocks)}
        )
    
    def _identify_content_type(self, block: Dict) -> ContentType:
        """Identify the type of content block."""
        # Check explicit type field
        if 'type' in block:
            type_value = block['type'].lower()
            try:
                return ContentType(type_value)
            except ValueError:
                pass
        
        # Infer from content structure
        if 'text' in block:
            return ContentType.TEXT
        elif any(key in block for key in ['image', 'source', 'url', 'data']):
            return ContentType.IMAGE
        elif 'name' in block and 'input' in block:
            return ContentType.TOOL_USE
        elif 'tool_use_id' in block or 'tool_call_id' in block:
            return ContentType.TOOL_RESULT
        elif 'reasoning' in block or 'thought' in block:
            return ContentType.REASONING
        else:
            return ContentType.UNKNOWN
    
    def _extract_text_content(self, block: Dict) -> str:
        """Extract text from text content block."""
        return block.get('text', block.get('content', ''))
    
    def _extract_image_content(self, block: Dict) -> Dict[str, Any]:
        """Extract image information from image content block."""
        return {
            'type': 'image',
            'source': block.get('source', {}),
            'url': block.get('url'),
            'alt_text': block.get('alt_text'),
            'format': block.get('format'),
            'size': block.get('size'),
            'raw_block': block
        }
    
    def _extract_tool_use_content(self, block: Dict) -> Dict[str, Any]:
        """Extract tool use information."""
        return {
            'type': 'tool_use',
            'id': block.get('id'),
            'name': block.get('name'),
            'input': block.get('input', {}),
            'raw_block': block
        }
    
    def _extract_tool_result_content(self, block: Dict) -> Dict[str, Any]:
        """Extract tool result information."""
        return {
            'type': 'tool_result',
            'tool_use_id': block.get('tool_use_id', block.get('tool_call_id')),
            'content': block.get('content'),
            'is_error': block.get('is_error', False),
            'raw_block': block
        }
    
    def _extract_reasoning_content(self, block: Dict) -> str:
        """Extract reasoning/thinking content."""
        return block.get('reasoning', block.get('thought', block.get('content', '')))
    
    def _extract_any_text(self, block: Dict) -> str:
        """Try to extract any text content from unknown block types."""
        # Try common text fields
        for field in ['text', 'content', 'message', 'value', 'data']:
            if field in block and isinstance(block[field], str):
                return block[field]
        
        # If no text found, return empty string
        return ''
    
    def _parse_dict_message(self, message: Dict) -> ParsedContent:
        """Handle non-standard dict message formats."""
        # Try to find text content in various fields
        text_content = ''
        for field in ['text', 'content', 'message', 'response']:
            if field in message:
                text_content = str(message[field])
                break
        
        return ParsedContent(
            text_content=text_content,
            images=[],
            tool_calls=[],
            tool_results=[],
            reasoning_blocks=[],
            raw_blocks=[message],
            metadata={'format': 'non_standard_dict'}
        )
    
    def _create_text_only_result(self, text: str) -> ParsedContent:
        """Create a ParsedContent with only text content."""
        return ParsedContent(
            text_content=text,
            images=[],
            tool_calls=[],
            tool_results=[],
            reasoning_blocks=[],
            raw_blocks=[],
            metadata={'format': 'text_only'}
        )


# Convenience functions for common use cases
def extract_text(agent_result: Any) -> str:
    """Quick function to extract text content from AgentResult."""
    parser = MessageParser()
    return parser.get_text_only(agent_result)


def parse_message(agent_result: Any) -> ParsedContent:
    """Quick function to parse all content from AgentResult."""
    parser = MessageParser()
    return parser.parse_agent_result(agent_result)


# Example usage:
if __name__ == "__main__":
    # Example of how to use the parser
    parser = MessageParser()
    
    # Mock AgentResult for testing
    mock_result = type('MockResult', (), {
        'message': {
            'role': 'assistant',
            'content': [
                {'type': 'text', 'text': 'Hello! I found some products for you.'},
                {'type': 'tool_use', 'name': 'search_products', 'input': {'query': 'quantum'}},
                {'type': 'tool_result', 'content': '[{"id": "quantum_core", "name": "QuantumCore"}]'},
                {'type': 'text', 'text': 'Here are the results from my search.'}
            ]
        }
    })()
    
    parsed = parser.parse_agent_result(mock_result)
    print("Text content:", parsed.text_content)
    print("Tool calls:", len(parsed.tool_calls))
    print("Images:", len(parsed.images))