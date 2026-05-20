"""
Application configuration settings
Loads configuration from environment variables and .env file
"""

import os
from dotenv import load_dotenv
from pathlib import Path

# Load environment variables from .env file
env_path = Path(__file__).parent.parent / '.env'
load_dotenv(dotenv_path=env_path)


class Config:
    """Base configuration class"""
    
    # Application settings
    APP_ENV = os.getenv('APP_ENV', 'development')
    DEBUG = os.getenv('DEBUG', 'True').lower() == 'true'
    PORT = int(os.getenv('PORT', 5000))
    
    # AWS settings
    AWS_REGION = os.getenv('AWS_REGION', 'us-east-1')
    AWS_ACCESS_KEY_ID = os.getenv('AWS_ACCESS_KEY_ID')
    AWS_SECRET_ACCESS_KEY = os.getenv('AWS_SECRET_ACCESS_KEY')
    AWS_SESSION_TOKEN = os.getenv('AWS_SESSION_TOKEN')
    
    # Bedrock settings
    BEDROCK_MODEL_ID = os.getenv('BEDROCK_MODEL_ID', 'anthropic.claude-3-sonnet-20240229-v1:0')
    
    @classmethod
    def get_aws_credentials(cls):
        """
        Get AWS credentials dictionary
        Returns None if credentials should be loaded from AWS CLI config
        """
        if cls.AWS_ACCESS_KEY_ID and cls.AWS_SECRET_ACCESS_KEY:
            credentials = {
                'aws_access_key_id': cls.AWS_ACCESS_KEY_ID,
                'aws_secret_access_key': cls.AWS_SECRET_ACCESS_KEY,
            }
            if cls.AWS_SESSION_TOKEN:
                credentials['aws_session_token'] = cls.AWS_SESSION_TOKEN
            return credentials
        return None
    
    @classmethod
    def validate_aws_config(cls):
        """
        Validate that required AWS configuration is present
        Returns tuple of (is_valid, error_message)
        """
        if not cls.AWS_REGION:
            return False, "AWS_REGION is not configured"
        
        if not cls.BEDROCK_MODEL_ID:
            return False, "BEDROCK_MODEL_ID is not configured"
        
        return True, None


class DevelopmentConfig(Config):
    """Development environment configuration"""
    DEBUG = True


class ProductionConfig(Config):
    """Production environment configuration"""
    DEBUG = False


# Configuration dictionary
config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}


def get_config(env=None):
    """
    Get configuration object based on environment
    
    Args:
        env: Environment name ('development', 'production', or None for default)
    
    Returns:
        Configuration class
    """
    if env is None:
        env = os.getenv('APP_ENV', 'development')
    
    return config.get(env, config['default'])
