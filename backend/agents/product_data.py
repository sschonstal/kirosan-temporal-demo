"""
Product data access layer for the AI customer service chatbot.

This module provides functions to read from existing JSON catalog files,
supports both English and Spanish product data, and includes product
search and filtering capabilities.
"""

import json
import os
from typing import Dict, List, Optional, Any
from pathlib import Path


class ProductDataAccess:
    """Product data access layer for managing product catalog operations."""
    
    def __init__(self):
        """Initialize the product data access layer."""
        self.base_path = Path(__file__).parent.parent.parent / "config"
        self._product_cache = {}
        self._load_product_data()
    
    def _load_product_data(self) -> None:
        """Load product data from JSON files into memory cache."""
        try:
            # Load English products
            en_path = self.base_path / "products_en.json"
            with open(en_path, 'r', encoding='utf-8') as f:
                self._product_cache['en'] = json.load(f)
            
            # Load Spanish products
            es_path = self.base_path / "products_es.json"
            with open(es_path, 'r', encoding='utf-8') as f:
                self._product_cache['es'] = json.load(f)
                
        except FileNotFoundError as e:
            raise FileNotFoundError(f"Product catalog file not found: {e}")
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON in product catalog: {e}")
    
    def get_all_products(self, language: str = "en") -> Dict[str, Any]:
        """
        Get all products in the specified language.
        
        Args:
            language: Language code ('en' or 'es')
            
        Returns:
            Dictionary of all products
        """
        if language not in self._product_cache:
            raise ValueError(f"Unsupported language: {language}")
        
        return self._product_cache[language].copy()
    
    def get_product_by_id(self, product_id: str, language: str = "en") -> Optional[Dict[str, Any]]:
        """
        Get a specific product by ID with missing data handling.
        
        Args:
            product_id: Unique product identifier
            language: Language code ('en' or 'es')
            
        Returns:
            Product dictionary or None if not found
        """
        products = self.get_all_products(language)
        product = products.get(product_id)
        
        if product is None:
            return None
        
        # Handle missing data by providing defaults and fallbacks
        return self._handle_missing_product_data(product, language)
    
    def _handle_missing_product_data(self, product: Dict[str, Any], language: str = "en") -> Dict[str, Any]:
        """
        Handle missing or incomplete product data by providing fallbacks.
        
        Args:
            product: Product dictionary that may have missing fields
            language: Language code for localized fallbacks
            
        Returns:
            Product dictionary with missing data filled in
        """
        # Create a copy to avoid modifying the original
        enhanced_product = product.copy()
        
        # Default fallback values based on language
        fallbacks = {
            'en': {
                'name': 'Product Name Not Available',
                'description': 'Product description is currently unavailable. Please contact support for more information.',
                'price': 'Price on request',
                'category': 'Uncategorized',
                'specs': 'Specifications not available',
                'availability': 'Contact support for availability'
            },
            'es': {
                'name': 'Nombre del Producto No Disponible',
                'description': 'La descripción del producto no está disponible actualmente. Por favor contacte soporte para más información.',
                'price': 'Precio bajo consulta',
                'category': 'Sin categoría',
                'specs': 'Especificaciones no disponibles',
                'availability': 'Contacte soporte para disponibilidad'
            }
        }
        
        current_fallbacks = fallbacks.get(language, fallbacks['en'])
        
        # Fill in missing required fields
        for field, fallback_value in current_fallbacks.items():
            if field not in enhanced_product or not enhanced_product[field] or (isinstance(enhanced_product[field], str) and enhanced_product[field].strip() == ''):
                enhanced_product[field] = fallback_value
        
        # Handle missing or invalid price formatting
        if 'price' in enhanced_product:
            price = enhanced_product['price']
            if not isinstance(price, str) or not price.strip():
                enhanced_product['price'] = current_fallbacks['price']
            elif not any(char.isdigit() for char in price):
                # If price doesn't contain any digits, it might be malformed
                enhanced_product['price'] = current_fallbacks['price']
        
        # Ensure availability is properly formatted
        if 'availability' in enhanced_product:
            availability = enhanced_product['availability']
            if isinstance(availability, bool):
                # Convert boolean to readable text
                if language == 'es':
                    enhanced_product['availability'] = 'Disponible' if availability else 'No disponible'
                else:
                    enhanced_product['availability'] = 'Available' if availability else 'Out of stock'
        
        return enhanced_product
    
    def get_alternative_products(self, product_id: str, language: str = "en", limit: int = 3) -> List[Dict[str, Any]]:
        """
        Get alternative products when the requested product is unavailable.
        
        Args:
            product_id: Original product ID that was requested
            language: Language code ('en' or 'es')
            limit: Maximum number of alternatives to return
            
        Returns:
            List of alternative products
        """
        products = self.get_all_products(language)
        
        # If the product exists, get products from the same category
        if product_id in products:
            original_product = products[product_id]
            category = original_product.get('category', '')
            
            if category:
                category_products = self.filter_products_by_category(category, language)
                # Remove the original product from alternatives
                alternatives = [p for p in category_products if p.get('id') != product_id]
                return alternatives[:limit]
        
        # If no category match or product doesn't exist, return popular products
        return self.get_popular_products(language, limit)
    
    def get_popular_products(self, language: str = "en", limit: int = 5) -> List[Dict[str, Any]]:
        """
        Get popular products as fallback when specific products are unavailable.
        
        Args:
            language: Language code ('en' or 'es')
            limit: Maximum number of products to return
            
        Returns:
            List of popular products
        """
        products = self.get_all_products(language)
        
        # For now, return the first few products as "popular"
        # In a real system, this would be based on sales data, ratings, etc.
        product_list = list(products.values())
        
        # Apply missing data handling to each product
        enhanced_products = [
            self._handle_missing_product_data(product, language) 
            for product in product_list[:limit]
        ]
        
        return enhanced_products
    
    def search_products_with_fallback(self, query: str, language: str = "en") -> Dict[str, Any]:
        """
        Search for products with fallback suggestions when no results found.
        
        Args:
            query: Search terms for product name, description, or specs
            language: Language code ('en' or 'es')
            
        Returns:
            Dictionary with search results and fallback suggestions
        """
        # Perform normal search
        results = self.search_products(query, language)
        
        # Apply missing data handling to results
        enhanced_results = [
            self._handle_missing_product_data(product, language) 
            for product in results
        ]
        
        response = {
            'results': enhanced_results,
            'query': query,
            'total_found': len(enhanced_results)
        }
        
        # If no results found, provide suggestions
        if not enhanced_results:
            suggestions = self._get_search_suggestions(query, language)
            response['suggestions'] = suggestions
            response['popular_alternatives'] = self.get_popular_products(language, 3)
        
        return response
    
    def _get_search_suggestions(self, query: str, language: str = "en") -> List[str]:
        """
        Get search suggestions when no products are found.
        
        Args:
            query: Original search query
            language: Language code ('en' or 'es')
            
        Returns:
            List of suggested search terms
        """
        # Get all available categories as suggestions
        categories = self.get_product_categories(language)
        
        # Add common search terms based on language
        common_terms = {
            'en': ['processor', 'hub', 'transmitter', 'scanner', 'projector', 'capacitor'],
            'es': ['procesador', 'hub', 'transmisor', 'escáner', 'proyector', 'capacitor']
        }
        
        suggestions = categories + common_terms.get(language, common_terms['en'])
        
        # Return up to 5 suggestions
        return suggestions[:5]
    
    def search_products(self, query: str, language: str = "en") -> List[Dict[str, Any]]:
        """
        Search for products matching the query string.
        
        Args:
            query: Search terms for product name, description, or specs
            language: Language code ('en' or 'es')
            
        Returns:
            List of matching products
        """
        if not query:
            return []
        
        query_lower = query.lower()
        products = self.get_all_products(language)
        matching_products = []
        
        for product_id, product in products.items():
            # Search in name, description, and specs
            searchable_text = " ".join([
                product.get('name', ''),
                product.get('description', ''),
                product.get('specs', ''),
                product.get('category', '')
            ]).lower()
            
            if query_lower in searchable_text:
                matching_products.append(product)
        
        return matching_products
    
    def filter_products_by_category(self, category: str, language: str = "en") -> List[Dict[str, Any]]:
        """
        Filter products by category.
        
        Args:
            category: Product category to filter by
            language: Language code ('en' or 'es')
            
        Returns:
            List of products in the specified category
        """
        products = self.get_all_products(language)
        category_lower = category.lower()
        
        return [
            product for product in products.values()
            if product.get('category', '').lower() == category_lower
        ]
    
    def filter_products_by_availability(self, availability: str, language: str = "en") -> List[Dict[str, Any]]:
        """
        Filter products by availability status.
        
        Args:
            availability: Availability status to filter by
            language: Language code ('en' or 'es')
            
        Returns:
            List of products with the specified availability
        """
        products = self.get_all_products(language)
        availability_lower = availability.lower()
        
        return [
            product for product in products.values()
            if availability_lower in product.get('availability', '').lower()
        ]
    
    def get_product_categories(self, language: str = "en") -> List[str]:
        """
        Get all unique product categories.
        
        Args:
            language: Language code ('en' or 'es')
            
        Returns:
            List of unique categories
        """
        products = self.get_all_products(language)
        categories = set()
        
        for product in products.values():
            category = product.get('category')
            if category:
                categories.add(category)
        
        return sorted(list(categories))
    
    def get_price_range(self, language: str = "en") -> Dict[str, float]:
        """
        Get the price range of all products.
        
        Args:
            language: Language code ('en' or 'es')
            
        Returns:
            Dictionary with 'min' and 'max' price values
        """
        products = self.get_all_products(language)
        prices = []
        
        for product in products.values():
            price_str = product.get('price', '$0.00')
            # Extract numeric value from price string (e.g., "$299.99" -> 299.99)
            try:
                price_value = float(price_str.replace('$', '').replace(',', ''))
                prices.append(price_value)
            except (ValueError, AttributeError):
                continue
        
        if not prices:
            return {'min': 0.0, 'max': 0.0}
        
        return {
            'min': min(prices),
            'max': max(prices)
        }
    
    def reload_data(self) -> None:
        """Reload product data from files (for real-time updates)."""
        self._product_cache.clear()
        self._load_product_data()


# Global instance for easy access
product_data = ProductDataAccess()