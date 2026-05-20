"""
Kirosan Landing Page
Application entry point
"""

import os
import sys
import uvicorn

# Ensure logs directory exists
os.makedirs('logs', exist_ok=True)

if __name__ == '__main__':
    # Get port from environment variable or default to 5000
    port = int(os.environ.get('PORT', 5000))
    
    print("=" * 60)
    print("Starting Kirosan Landing Page")
    print(f"Server: http://localhost:{port}")
    print("Press CTRL+C to quit")
    print("=" * 60)
    
    try:
        uvicorn.run(
            "backend.app:app",
            host="0.0.0.0",
            port=port,
            reload=True,
            log_level="info"
        )
    except Exception as e:
        print(f"Failed to start FastAPI server: {str(e)}")
        sys.exit(1)
