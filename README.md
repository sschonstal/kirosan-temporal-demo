# Kirosan - Product Landing Page with AI Customer Service

A responsive retail landing page showcasing Kirosan's innovative tech widgets with an integrated AI-powered customer service chatbot and a Temporal-powered order fulfillment demo. Features a modern AWS-inspired design with internationalization support (English and Spanish).

> **Running the full application requires three processes:** the FastAPI app, the Temporal dev server, and the Temporal worker. See [Running the Application](#running-the-application) below.

## Overview

The Kirosan landing page is a clean, mobile-first web application built with FastAPI. It showcases a fictional widget retail company's products with a professional, gradient-accented design and includes an AI customer service agent powered by AWS Bedrock and Claude Sonnet 4.

## Key Features

- **AI Customer Service Chatbot**: Intelligent conversational agent powered by AWS Bedrock (Claude Sonnet 4)
  - Real-time product information and recommendations
  - Natural language product search and comparison
  - Bilingual support (English/Spanish) with automatic language detection
  - Context-aware conversations with session management
- **Temporal Order Fulfillment Demo** (`/cart`): Durable workflow demo showcasing Temporal's core capabilities
  - Automatic activity retries with configurable `RetryPolicy`
  - Saga-pattern compensation (rollback on failure)
  - Durable timers (`workflow.sleep`) that survive worker restarts
  - Three selectable scenarios: happy path, shipping failure, and card declined
  - Live status polling via workflow queries in the Temporal Web UI
- **Responsive Design**: Mobile-first layout that works on all devices
- **AWS-Inspired UI**: Dark navigation with purple-to-blue gradient accents
- **Internationalization**: Full support for English and Spanish languages
- **Product Showcase**: Featured products with descriptions and pricing
- **Modern Styling**: Clean cards, smooth transitions, and professional typography

## Technology Stack

- **Backend**: Python 3.11+ with FastAPI and Uvicorn
- **AI Agent**: Strands SDK with AWS Bedrock (Claude Sonnet 4)
- **Workflow Engine**: Temporal (`temporalio` SDK) for durable order fulfillment
- **Frontend**: HTML/CSS/JavaScript (vanilla, no framework)
- **Styling**: Custom CSS with AWS-inspired design system
- **Testing**: pytest with Hypothesis for property-based testing

## Project Structure

```
kirosan-demo/
├── frontend/              # Frontend assets
│   ├── static/
│   │   ├── css/          # Stylesheets
│   │   ├── js/           # JavaScript files
│   │   ├── images/       # Image assets
│   │   └── fonts/        # Font files
│   └── templates/        # HTML templates
│       └── index.html
│
├── backend/               # FastAPI application
│   ├── app.py            # Main FastAPI server with chat endpoints
│   ├── agents/           # AI agent implementations
│   │   ├── customer_service_agent.py  # Main chatbot agent
│   │   ├── product_data.py            # Product data access layer
│   │   ├── message_parser.py          # Message parsing utilities
│   │   └── mock_agent.py              # Mock agent for testing
│   └── __init__.py
│
├── config/                # Configuration files
│   ├── app.py            # App configuration
│   ├── i18n.json         # Translation strings
│   ├── products_en.json  # Product catalog (English)
│   └── products_es.json  # Product catalog (Spanish)
│
├── tests/                 # Test suite
│   ├── test_bedrock_integration.py           # Bedrock connectivity tests
│   ├── test_chat_api_endpoints.py            # API endpoint tests
│   ├── test_chat_javascript_functionality.py # Frontend tests
│   ├── test_product_data_properties.py       # Product data tests
│   ├── test_product_tools_properties.py      # Tool functionality tests
│   ├── test_conversation_management_properties.py  # Conversation tests
│   ├── test_error_handling_properties.py     # Error handling tests
│   ├── test_api_response_time_properties.py  # Performance tests
│   ├── test_interaction_logging_properties.py # Logging tests
│   ├── test_interface_accessibility_properties.py # Accessibility tests
│   ├── test_missing_data_handling_properties.py # Data handling tests
│   ├── test_integration_components.py        # Component integration tests
│   └── test_end_to_end_integration.py        # E2E tests
│
├── logs/                  # Application logs
│   ├── app.log           # Main application logs
│   ├── agent.log         # AI agent logs
│   ├── chat.log          # Chat interaction logs
│   └── chat_sessions.log # Session management logs
│
├── requirements.txt      # Python dependencies
├── run.py                # Application entry point
├── .env                  # Environment variables (create from template)
└── README.md             # This file
```

## Prerequisites

- Python 3.11+
- **Temporal CLI** — required for the order fulfillment demo. Install via Homebrew:
  ```bash
  brew install temporal
  ```
  Or see [docs.temporal.io/cli](https://docs.temporal.io/cli#install) for other platforms.
- AWS Account with Bedrock access (for AI chatbot functionality)
- AWS credentials configured (via environment variables or AWS CLI)

> **macOS note:** Port 5000 is reserved by AirPlay. Use `PORT=8080` when starting the app (see below).

## Installation

### Set up the project

```bash
# Clone the repository
git clone <repository-url>
cd kirosan-demo

# Create virtual environment
python3 -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Configure environment variables
# Create a .env file with the following:
# AWS_REGION=us-east-1
# AWS_ACCESS_KEY_ID=your_access_key
# AWS_SECRET_ACCESS_KEY=your_secret_key
# BEDROCK_MODEL_ID=anthropic.claude-sonnet-4-20250514-v1:0
# DEBUG=True
# PORT=5000
```

## Running the Application

The application requires three processes. Run each in a separate terminal in this order:

**Terminal 1 — Temporal dev server:**
```bash
temporal server start-dev
```
Starts the Temporal service at `localhost:7233` and the Web UI at `http://localhost:8233`.

**Terminal 2 — Temporal worker:**
```bash
source .venv/bin/activate
python -m fulfillment.worker
```
Registers `OrderFulfillmentWorkflow` and its activities, then listens on the `order-fulfillment` task queue.

**Terminal 3 — FastAPI app:**
```bash
source .venv/bin/activate
PORT=8080 python run.py
```

Visit `http://localhost:8080` in your browser. The application exposes:
- Main landing page at `/`
- Order fulfillment demo at `/cart`
- Chat API endpoints at `/api/chat/*`
- Health check at `/health`
- API documentation at `/docs` (FastAPI auto-generated)

## Features

### AI Customer Service Chatbot
- **Floating Chat Widget**: Accessible from any page via floating button
- **Natural Language Understanding**: Powered by Claude Sonnet 4 via AWS Bedrock
- **Product Tools**:
  - `search_products`: Find products by name, category, or features
  - `get_product_details`: Get detailed information about specific products
  - `compare_products`: Compare multiple products side-by-side
  - `get_pricing_info`: Get pricing and availability information
- **Conversation Management**:
  - Session-based conversation history
  - Context-aware responses
  - Multi-turn conversations with memory
- **Bilingual Support**:
  - Automatic language detection
  - Seamless switching between English and Spanish
  - Language-specific product information
- **Error Handling**:
  - Graceful degradation on API failures
  - User-friendly error messages
  - Comprehensive logging for debugging

### Responsive Navigation
- Dark header with company branding
- Navigation links (Home, Products, About, Contact)
- Language selector (English/Spanish)
- Mobile-friendly collapsible menu

### Hero Section
- Eye-catching gradient background
- Compelling headline and tagline
- Call-to-action buttons

### Product Showcase
- Grid layout (1 column mobile, 2 tablet, 3 desktop)
- Product cards with:
  - Product images
  - Product name and description
  - Pricing
  - "Learn More" button
- Hover effects and smooth transitions

### Featured Products
1. **QuantumCore Processor** - $299.99
2. **NeuralSync Hub** - $199.99
3. **PhotonBeam Transmitter** - $249.99
4. **HyperFlux Capacitor** - $349.99
5. **HoloDisplay Projector** - $399.99
6. **DataVault Encryptor** - $179.99
7. **CyberShield Firewall** - $229.99
8. **NanoForge Fabricator** - $449.99
9. **SmartGrid Optimizer** - $279.99
10. **CloudBridge Gateway** - $319.99
11. **BioMetric Scanner** - $159.99
12. **EnergyCell PowerPack** - $89.99

### Internationalization
- Full English and Spanish translations
- Dynamic language switching
- Translated product names, descriptions, and UI elements
- Language-aware chatbot responses

## Development

### File Structure
- `backend/app.py` - FastAPI routes and API endpoints
- `backend/agents/customer_service_agent.py` - AI chatbot implementation
- `backend/agents/product_data.py` - Product data access layer
- `frontend/templates/index.html` - Main HTML template with chat widget
- `frontend/static/css/styles.css` - All styling including chat widget
- `frontend/static/js/chat.js` - Chat widget JavaScript
- `frontend/static/js/i18n.js` - Internationalization utilities
- `config/i18n.json` - Translation strings
- `config/products_*.json` - Product data

### Adding Products
Edit `config/products_en.json` and `config/products_es.json` to add or modify products. The chatbot will automatically have access to new products.

### Adding Translations
Edit `config/i18n.json` to add new translation keys or languages. Update both the website UI and chatbot system prompts.

### Running Tests
```bash
# Run all tests
pytest

# Run specific test file
pytest tests/test_chat_api_endpoints.py

# Run with coverage
pytest --cov=backend --cov-report=html

# Run property-based tests (may take longer)
pytest tests/test_*_properties.py
```

## API Endpoints

### Website
- `GET /` - Serve landing page with chat widget
- `GET /api/i18n/{lang}` - Get translations for specified language
- `GET /api/i18n` - Get default translations (English)
- `GET /health` - Health check endpoint

### Chat API
- `POST /api/chat/message` - Send a message to the chatbot
  - Request body: `{"message": "string", "session_id": "string", "language": "en|es"}`
  - Response: `{"response": "string", "session_id": "string"}`
- `GET /api/chat/session/{session_id}` - Get conversation history for a session
  - Response: `{"session_id": "string", "messages": [...]}`
- `DELETE /api/chat/session/{session_id}` - Clear a conversation session
  - Response: `{"message": "Session cleared"}`

### API Documentation
- `GET /docs` - Interactive API documentation (Swagger UI)
- `GET /redoc` - Alternative API documentation (ReDoc)

## Architecture

### Backend Architecture
- **FastAPI Server**: Async ASGI server with Uvicorn
- **Strands Agent Framework**: Manages AI agent lifecycle and tool execution
- **AWS Bedrock Integration**: Claude Sonnet 4 for natural language understanding
- **Session Management**: In-memory session storage with conversation history
- **Logging**: Structured logging across multiple log files

### Frontend Architecture
- **Server-Side Rendering**: Jinja2 templates for initial page load
- **Progressive Enhancement**: JavaScript adds chat functionality
- **Chat Widget**: Floating, expandable chat interface
- **Real-time Updates**: Async message handling with typing indicators

### AI Agent Architecture
- **Tool-Based Design**: Agent uses decorated Python functions as tools
- **Context Management**: Maintains conversation context across turns
- **Language Detection**: Automatically detects and switches languages
- **Error Recovery**: Graceful handling of API failures and missing data

## Testing

The project includes comprehensive test coverage:
- **Property-Based Tests**: Using Hypothesis for universal correctness properties
- **Unit Tests**: Testing individual components and functions
- **Integration Tests**: Testing component interactions
- **End-to-End Tests**: Testing complete user workflows

## Troubleshooting

### Chat not working
- Verify AWS credentials are configured correctly
- Check that Bedrock model ID is correct in .env
- Ensure AWS account has Bedrock access enabled
- Check logs/agent.log for detailed error messages

### Language switching issues
- Verify i18n.json has all required translation keys
- Check browser console for JavaScript errors
- Ensure product JSON files exist for both languages

### Performance issues
- Check logs/app.log for slow API calls
- Monitor Bedrock API latency in AWS CloudWatch
- Consider implementing response caching for common queries

## License

[Specify license here]

## Acknowledgments

Built with FastAPI, AWS Bedrock, and Strands SDK. Inspired by AWS design patterns.

## Temporal Order Fulfillment Demo

The `/cart` page demonstrates a Temporal Durable Workflow with three core capabilities: automatic activity retries with `RetryPolicy`, long-lived processes via durable timers (`workflow.sleep`), and saga-pattern compensation. Workflow code lives in `fulfillment/workflows.py`, activities in `fulfillment/activities.py`, and in-process mock services in `fulfillment/mock_services.py`.

Start all three processes as described in [Running the Application](#running-the-application), then open `http://localhost:8080/cart`.

### Demo walkthrough

The cart contains a fixed three-item order (QuantumCore Processor, NeuralSync Hub, PhotonBeam Transmitter) totaling $749.97. Pick a scenario via the radio buttons, click Checkout, and watch notifications stack into the banner above the cart as the workflow progresses (the browser polls `GET /api/order-status/{order_id}` every 1.5 seconds and the endpoint issues a `get_order_status` Temporal query against the running workflow).

**Scenario 1 — Happy Path.** Notifications appear in order: `Processing order...`, `✓ Inventory reserved`, `✓ Payment charged $749.97`, `Shipping product...`, `✓ Order placed!`, then a 30-second pause (the durable timer — `workflow.sleep(30)`), then `✓ Package shipped!`. Final status is `completed`. Each activity sleeps about a second so its span is visible in the Temporal Web UI's timeline; `ship_product` walks through three carrier stages and emits `activity.heartbeat(stage)` between them, so its event history shows interleaved `ActivityTaskHeartbeatRecorded` events with payloads (`label_generated`, `manifest_submitted`, `pickup_confirmed`). The 30-second pause is the demo moment for "this would survive a worker restart" — kill the worker process during the sleep, restart it, and the workflow resumes from the timer instead of from the top.

**Scenario 2 — Shipping Failure.** Notifications appear up through `✓ Payment charged $749.97` and `Shipping product...` on first attempt. The `ship_product` activity then raises a retryable `ShippingException` *before* any heartbeats fire, so the failure surface is purely application-level (no `TimeoutError(HEARTBEAT)` events). Temporal retries it under the configured `RetryPolicy(maximum_attempts=3, initial_interval=2s, backoff_coefficient=2.0)`, which takes roughly 6 seconds of backoff before the final attempt fails. The notification banner shows `✗ Shipping failed after 3 attempts — rolling back`, then the saga compensation runs in reverse: `↩ Payment refunded` followed by `↩ Inventory restocked`. Final status is `failed`. The per-attempt history (start time, failure cause, next-retry delay) is observable in the Temporal Web UI.

**Scenario 3 — Payment Declined.** Notifications appear through `✓ Inventory reserved`, then `charge_payment` raises a non-retryable `ApplicationError(type="CardDeclinedException", non_retryable=True)`. Because `PAYMENT_RETRY` lists `CardDeclinedException` in `non_retryable_error_types`, the SDK short-circuits retries and the workflow moves straight to compensation. The banner shows `Order failed: Card declined` and `↩ Inventory restocked`. There is no `↩ Payment refunded` notification because the charge never succeeded — only inventory had been reserved at the time of failure. Final status is `failed`.

### Inspecting workflow execution

Open the Temporal Web UI at <http://localhost:8233> to inspect workflow execution history. Click into a recent `OrderFulfillmentWorkflow` execution to see the event timeline (workflow started, activity scheduled, activity completed/failed, timer started, timer fired, etc.). For Scenario 2, drill into the `ship_product` activity to see all three attempts, the `ShippingException` causes, and the backoff intervals between them — this is the canonical place to verify retry behavior, not the notification banner.

### Resetting state between runs

The mock inventory, payment, and shipping services are module-level singletons in the worker process. Inventory is rolled back automatically on Scenario 2 and Scenario 3 failures (that's the saga). To start completely fresh, stop and restart the worker (`Ctrl+C`, then `python -m fulfillment.worker` again).
