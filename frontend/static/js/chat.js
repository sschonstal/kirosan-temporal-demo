/**
 * AI Customer Service Chat Widget
 * Implements real-time chat functionality with AWS Bedrock integration
 */

class ChatClient {
    constructor(apiBaseUrl = '/api', language = 'en') {
        console.log('🔧 ChatClient constructor called');
        this.apiUrl = apiBaseUrl;
        this.language = language;
        this.sessionId = this.generateSessionId();
        this.isOpen = false;
        this.isConnected = false;
        this.messageHistory = [];
        this.retryCount = 0;
        this.maxRetries = 3;
        this.retryDelay = 1000; // 1 second
        
        // WebSocket properties
        this.websocket = null;
        this.reconnectAttempts = 0;
        this.maxReconnectAttempts = 5;
        this.reconnectDelay = 1000;
        this.currentStreamingMessage = null;
        this.streamingMessageElement = null;
        
        // Tool feedback deduplication
        this.lastToolFeedbackMessage = null;
        this.toolFeedbackCount = 0;
        
        // DOM elements
        this.chatWidget = null;
        this.chatToggle = null;
        this.chatWindow = null;
        this.chatMessages = null;
        this.chatInput = null;
        this.chatSend = null;
        this.chatForm = null;
        this.chatStatus = null;
        this.typingIndicator = null;
        this.chatMinimize = null;
        
        console.log('🔧 ChatClient properties initialized');
        
        // Initialize when DOM is ready
        if (document.readyState === 'loading') {
            console.log('🔧 DOM still loading, adding event listener');
            document.addEventListener('DOMContentLoaded', () => this.init());
        } else {
            console.log('🔧 DOM ready, initializing immediately');
            this.init();
        }
    }
    
    /**
     * Initialize the chat widget
     */
    init() {
        console.log('🔧 ChatClient.init() called');
        
        try {
            this.bindElements();
            console.log('🔧 Elements bound successfully');
            
            this.bindEvents();
            console.log('🔧 Events bound successfully');
            
            // Get initial language from existing i18n system or default
            this.language = (window.i18n && window.i18n.getCurrentLanguage()) || 
                           document.documentElement.lang || 'en';
            
            this.updateLanguage(this.language);
            console.log('🔧 Language updated to:', this.language);
            
            // Initialize WebSocket connection
            this.initWebSocket();
            console.log('🔧 WebSocket initialization started');
            
            // Listen for language changes from the main i18n system
            this.setupI18nIntegration();
            console.log('🔧 i18n integration setup complete');
            
            console.log('✅ Chat widget initialized successfully');
        } catch (error) {
            console.error('❌ Error during chat widget initialization:', error);
        }
    }
    
    /**
     * Initialize WebSocket connection
     */
    initWebSocket() {
        console.log('🔧 Initializing WebSocket connection...');
        this.updateConnectionStatus('connecting');
        
        try {
            // Create WebSocket URL
            const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
            const wsUrl = `${protocol}//${window.location.host}/ws/chat?session_id=${this.sessionId}`;
            console.log('🔧 WebSocket URL:', wsUrl);
            
            this.websocket = new WebSocket(wsUrl);
            
            this.websocket.onopen = (event) => {
                console.log('✅ WebSocket connected');
                this.updateConnectionStatus('connected');
                this.reconnectAttempts = 0;
            };
            
            this.websocket.onmessage = (event) => {
                console.log('📨 WebSocket message received:', event.data);
                this.handleWebSocketMessage(event);
            };
            
            this.websocket.onclose = (event) => {
                console.log('🔌 WebSocket disconnected:', event.code, event.reason);
                this.updateConnectionStatus('disconnected');
                this.handleWebSocketClose(event);
            };
            
            this.websocket.onerror = (error) => {
                console.error('❌ WebSocket error:', error);
                this.updateConnectionStatus('disconnected');
            };
            
        } catch (error) {
            console.error('❌ Failed to initialize WebSocket:', error);
            this.updateConnectionStatus('disconnected');
            this.scheduleReconnect();
        }
    }
    
    /**
     * Handle incoming WebSocket messages
     */
    handleWebSocketMessage(event) {
        try {
            const data = JSON.parse(event.data);
            
            switch (data.type) {
                case 'welcome':
                    this.addMessage(data.content, 'assistant welcome');
                    break;
                    
                case 'typing':
                    this.showTypingIndicator();
                    break;
                    
                case 'chunk':
                    this.handleStreamingChunk(data.content);
                    break;
                    
                case 'complete':
                    this.completeStreamingMessage();
                    this.hideTypingIndicator();
                    break;
                    
                case 'error':
                    this.hideTypingIndicator();
                    this.completeStreamingMessage();
                    this.addMessage(data.content, 'error');
                    break;
                    
                default:
                    console.warn('Unknown message type:', data.type);
            }
        } catch (error) {
            console.error('Error parsing WebSocket message:', error);
        }
    }
    
    /**
     * Handle streaming message chunks
     */
    handleStreamingChunk(chunk) {
        // Skip tool feedback messages entirely - don't display them
        if (chunk.startsWith('__TOOL_FEEDBACK__')) {
            return; // Just ignore these messages completely
        }
        
        if (!this.streamingMessageElement) {
            // Create new streaming message element
            this.streamingMessageElement = this.createStreamingMessageElement();
            this.currentStreamingMessage = '';
        }
        
        // Append chunk to current message
        this.currentStreamingMessage += chunk;
        
        // Update the message content with streaming text - use textContent for real-time streaming
        const messageContent = this.streamingMessageElement.querySelector('.message-content');
        if (messageContent) {
            // For true streaming, update the text content directly without markdown processing
            // We'll process markdown only when the message is complete
            messageContent.textContent = this.currentStreamingMessage;
        }
        
        // Scroll to bottom to show new content
        this.scrollToBottom();
    }
    
    /**
     * Create a new streaming message element
     */
    createStreamingMessageElement() {
        if (!this.chatMessages) return null;
        
        const messageElement = document.createElement('div');
        messageElement.className = 'message assistant streaming';
        messageElement.setAttribute('role', 'listitem');
        
        const messageContent = document.createElement('div');
        messageContent.className = 'message-content';
        
        const messageTime = document.createElement('div');
        messageTime.className = 'message-time';
        messageTime.textContent = this.formatTime(new Date());
        
        // Add streaming indicator
        const streamingIndicator = document.createElement('div');
        streamingIndicator.className = 'streaming-indicator';
        streamingIndicator.innerHTML = '<span class="streaming-cursor">|</span>';
        
        messageElement.appendChild(messageContent);
        messageElement.appendChild(streamingIndicator);
        messageElement.appendChild(messageTime);
        
        this.chatMessages.appendChild(messageElement);
        this.scrollToBottom();
        
        return messageElement;
    }
    
    /**
     * Show tool feedback message as a temporary notification
     */
    showToolFeedback(message) {
        if (!this.chatMessages) return;
        
        console.log('💭 Showing tool feedback:', message); // Debug log
        
        // Create a temporary tool feedback element
        const feedbackElement = document.createElement('div');
        feedbackElement.className = 'message system tool-feedback';
        feedbackElement.setAttribute('role', 'status');
        feedbackElement.setAttribute('aria-live', 'polite');
        
        const feedbackContent = document.createElement('div');
        feedbackContent.className = 'message-content';
        feedbackContent.innerHTML = `<span style="color: #8B5CF6;">💭</span> <em>${message}</em>`;
        
        const feedbackTime = document.createElement('div');
        feedbackTime.className = 'message-time';
        feedbackTime.textContent = this.formatTime(new Date());
        
        feedbackElement.appendChild(feedbackContent);
        feedbackElement.appendChild(feedbackTime);
        
        // Add to chat messages
        this.chatMessages.appendChild(feedbackElement);
        this.scrollToBottom();
        
        // Fade the feedback message after 4 seconds to show it was a thinking step
        setTimeout(() => {
            if (feedbackElement.parentNode) {
                feedbackElement.style.opacity = '0.6';
                feedbackElement.style.transform = 'scale(0.98)';
            }
        }, 4000);
    }
    
    /**
     * Complete the streaming message
     */
    completeStreamingMessage() {
        if (this.streamingMessageElement && this.currentStreamingMessage) {
            // Remove streaming class and indicator
            this.streamingMessageElement.classList.remove('streaming');
            const streamingIndicator = this.streamingMessageElement.querySelector('.streaming-indicator');
            if (streamingIndicator) {
                streamingIndicator.remove();
            }
            
            // Now apply markdown formatting to the complete message
            const messageContent = this.streamingMessageElement.querySelector('.message-content');
            if (messageContent) {
                messageContent.innerHTML = this.formatMarkdown(this.currentStreamingMessage);
            }
            
            // Add to message history
            this.messageHistory.push({
                content: this.currentStreamingMessage,
                sender: 'assistant',
                timestamp: new Date().toISOString()
            });
            
            // Announce to screen readers
            this.announceToScreenReader(this.currentStreamingMessage);
            
            // Reset streaming state
            this.streamingMessageElement = null;
            this.currentStreamingMessage = null;
        }
        
        // Reset tool feedback deduplication for next message
        this.lastToolFeedbackMessage = null;
        this.toolFeedbackCount = 0;
    }
    
    /**
     * Handle WebSocket close event
     */
    handleWebSocketClose(event) {
        this.isConnected = false;
        
        // Complete any ongoing streaming message
        this.completeStreamingMessage();
        this.hideTypingIndicator();
        
        // Attempt to reconnect if not a normal closure
        if (event.code !== 1000 && this.reconnectAttempts < this.maxReconnectAttempts) {
            this.scheduleReconnect();
        }
    }
    
    /**
     * Schedule WebSocket reconnection
     */
    scheduleReconnect() {
        if (this.reconnectAttempts >= this.maxReconnectAttempts) {
            console.log('Max reconnection attempts reached');
            this.addMessage(this.getTranslation('chat_connection_failed'), 'error');
            return;
        }
        
        this.reconnectAttempts++;
        const delay = this.reconnectDelay * Math.pow(2, this.reconnectAttempts - 1); // Exponential backoff
        
        console.log(`Scheduling reconnection attempt ${this.reconnectAttempts} in ${delay}ms`);
        
        setTimeout(() => {
            if (!this.isConnected) {
                console.log(`Reconnection attempt ${this.reconnectAttempts}`);
                this.initWebSocket();
            }
        }, delay);
    }
    
    /**
     * Send message via WebSocket
     */
    sendMessageViaWebSocket(message) {
        if (!this.websocket || this.websocket.readyState !== WebSocket.OPEN) {
            throw new Error('WebSocket not connected');
        }
        
        const messageData = {
            message: message,
            language: this.language
        };
        
        this.websocket.send(JSON.stringify(messageData));
    }
    setupI18nIntegration() {
        // Listen for language changes from the main language selector
        const languageSelect = document.getElementById('languageSelect');
        if (languageSelect) {
            // Store original event listener
            const originalListener = languageSelect.onchange;
            
            // Add our listener
            languageSelect.addEventListener('change', (e) => {
                const newLanguage = e.target.value;
                if (newLanguage !== this.language) {
                    this.switchLanguage(newLanguage);
                }
            });
        }
        
        // Listen for programmatic language changes
        if (window.i18n) {
            const originalSwitchLanguage = window.i18n.switchLanguage;
            window.i18n.switchLanguage = (language) => {
                originalSwitchLanguage.call(window.i18n, language);
                if (language !== this.language) {
                    this.switchLanguage(language);
                }
            };
        }
    }
    
    /**
     * Bind DOM elements
     */
    bindElements() {
        this.chatWidget = document.getElementById('chatWidget');
        this.chatToggle = document.getElementById('chatToggle');
        this.chatWindow = document.getElementById('chatWindow');
        this.chatMessages = document.getElementById('chatMessages');
        this.chatInput = document.getElementById('chatInput');
        this.chatSend = document.getElementById('chatSend');
        this.chatForm = document.getElementById('chatForm');
        this.chatStatus = document.getElementById('chatStatus');
        this.typingIndicator = document.getElementById('typingIndicator');
        this.chatMinimize = document.getElementById('chatMinimize');
        
        if (!this.chatWidget) {
            console.error('Chat widget elements not found');
            return;
        }
    }
    
    /**
     * Bind event listeners
     */
    bindEvents() {
        // Toggle chat window
        if (this.chatToggle) {
            this.chatToggle.addEventListener('click', () => this.toggleChat());
        }
        
        // Close chat window
        if (this.chatMinimize) {
            this.chatMinimize.addEventListener('click', () => this.closeChat());
        }
        
        // Send message on form submit
        if (this.chatForm) {
            this.chatForm.addEventListener('submit', (e) => this.handleSubmit(e));
        }
        
        // Send message on button click
        if (this.chatSend) {
            this.chatSend.addEventListener('click', (e) => {
                e.preventDefault();
                this.sendMessage();
            });
        }
        
        // Enable/disable send button based on input
        if (this.chatInput) {
            this.chatInput.addEventListener('input', () => this.updateSendButton());
            this.chatInput.addEventListener('keypress', (e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    this.sendMessage();
                }
            });
        }
        
        // Network connectivity monitoring
        window.addEventListener('online', () => this.handleNetworkChange());
        window.addEventListener('offline', () => this.handleNetworkChange());
        
        // Page visibility change (for reconnection when tab becomes active)
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden && !this.isConnected) {
                this.checkConnection();
            }
        });
        
        // Keyboard navigation
        document.addEventListener('keydown', (e) => this.handleKeydown(e));
    }
    
    /**
     * Handle form submission
     */
    handleSubmit(e) {
        e.preventDefault();
        this.sendMessage();
    }
    
    /**
     * Handle keyboard shortcuts
     */
    handleKeydown(e) {
        // Escape key closes chat
        if (e.key === 'Escape' && this.isOpen) {
            this.closeChat();
        }
    }
    
    /**
     * Toggle chat window open/closed
     */
    toggleChat() {
        if (this.isOpen) {
            this.closeChat();
        } else {
            this.openChat();
        }
    }
    
    /**
     * Open chat window
     */
    openChat() {
        if (!this.chatWidget || !this.chatWindow) return;
        
        this.isOpen = true;
        this.chatWidget.classList.add('open');
        this.chatWindow.setAttribute('aria-hidden', 'false');
        this.chatToggle.setAttribute('aria-expanded', 'true');
        
        // Focus on input field
        setTimeout(() => {
            if (this.chatInput) {
                this.chatInput.focus();
            }
        }, 300); // Wait for animation
        
        // Scroll to bottom
        this.scrollToBottom();
    }
    
    /**
     * Close chat window
     */
    closeChat() {
        if (!this.chatWidget || !this.chatWindow) return;
        
        this.isOpen = false;
        this.chatWidget.classList.remove('open');
        this.chatWindow.setAttribute('aria-hidden', 'true');
        this.chatToggle.setAttribute('aria-expanded', 'false');
        
        // Return focus to toggle button
        if (this.chatToggle) {
            this.chatToggle.focus();
        }
    }
    
    /**
     * Send a message
     */
    async sendMessage() {
        const message = this.chatInput?.value?.trim();
        if (!message || !this.isConnected) return;
        
        // Clear input and disable send button
        this.chatInput.value = '';
        this.updateSendButton();
        
        // Add user message to UI
        this.addMessage(message, 'user');
        
        try {
            // Send message via WebSocket for streaming response
            this.sendMessageViaWebSocket(message);
            
            // Reset retry count on success
            this.retryCount = 0;
            
        } catch (error) {
            console.error('Error sending message:', error);
            this.hideTypingIndicator();
            this.completeStreamingMessage();
            this.handleMessageError(error);
        }
    }
    
    /**
     * Handle message sending errors
     */
    handleMessageError(error) {
        let errorMessage;
        let shouldRetry = false;
        
        if (error.message.includes('WebSocket not connected') || error.message.includes('NetworkError')) {
            errorMessage = this.getTranslation('chat_error_network');
            shouldRetry = true;
        } else if (error.message.includes('500')) {
            errorMessage = this.getTranslation('chat_error_server');
            shouldRetry = true;
        } else if (error.message.includes('429')) {
            errorMessage = this.getTranslation('chat_error_rate_limit');
            shouldRetry = true;
        } else if (error.message.includes('401') || error.message.includes('403')) {
            errorMessage = this.getTranslation('chat_error_auth');
            shouldRetry = false;
        } else if (error.message.includes('400')) {
            errorMessage = this.getTranslation('chat_error_invalid_request');
            shouldRetry = false;
        } else {
            errorMessage = this.getTranslation('chat_error_general');
            shouldRetry = true;
        }
        
        this.addMessage(errorMessage, 'error');
        
        // Show retry option for retryable errors
        if (shouldRetry && this.reconnectAttempts < this.maxReconnectAttempts) {
            this.showRetryOption();
        }
        
        // Try to reconnect for WebSocket errors
        if (shouldRetry && (!this.websocket || this.websocket.readyState !== WebSocket.OPEN)) {
            this.scheduleReconnect();
        }
    }
    
    /**
     * Show retry option to user
     */
    showRetryOption() {
        const retryContainer = document.createElement('div');
        retryContainer.className = 'message system retry-option';
        retryContainer.setAttribute('role', 'listitem');
        
        const retryContent = document.createElement('div');
        retryContent.className = 'message-content';
        
        const retryText = document.createElement('span');
        retryText.textContent = this.getTranslation('chat_retry_prompt');
        
        const retryButton = document.createElement('button');
        retryButton.className = 'retry-button';
        retryButton.textContent = this.getTranslation('chat_retry_button');
        retryButton.setAttribute('aria-label', this.getTranslation('chat_retry_aria_label'));
        
        retryButton.addEventListener('click', () => {
            retryContainer.remove();
            this.retryLastMessage();
        });
        
        retryContent.appendChild(retryText);
        retryContent.appendChild(retryButton);
        retryContainer.appendChild(retryContent);
        
        if (this.chatMessages) {
            this.chatMessages.appendChild(retryContainer);
            this.scrollToBottom();
        }
        
        // Auto-remove after 30 seconds
        setTimeout(() => {
            if (retryContainer.parentNode) {
                retryContainer.remove();
            }
        }, 30000);
    }
    
    /**
     * Retry the last user message
     */
    async retryLastMessage() {
        const lastUserMessage = this.messageHistory
            .slice()
            .reverse()
            .find(msg => msg.sender === 'user');
        
        if (lastUserMessage) {
            try {
                // Ensure WebSocket is connected
                if (!this.websocket || this.websocket.readyState !== WebSocket.OPEN) {
                    await this.ensureWebSocketConnection();
                }
                
                this.sendMessageViaWebSocket(lastUserMessage.content);
                this.retryCount = 0;
            } catch (error) {
                this.handleMessageError(error);
            }
        }
    }
    
    /**
     * Ensure WebSocket connection is established
     */
    async ensureWebSocketConnection() {
        return new Promise((resolve, reject) => {
            if (this.websocket && this.websocket.readyState === WebSocket.OPEN) {
                resolve();
                return;
            }
            
            // Initialize WebSocket if not exists or closed
            this.initWebSocket();
            
            // Wait for connection
            const checkConnection = () => {
                if (this.websocket && this.websocket.readyState === WebSocket.OPEN) {
                    resolve();
                } else if (this.websocket && this.websocket.readyState === WebSocket.CLOSED) {
                    reject(new Error('WebSocket connection failed'));
                } else {
                    setTimeout(checkConnection, 100);
                }
            };
            
            setTimeout(checkConnection, 100);
            
            // Timeout after 5 seconds
            setTimeout(() => {
                reject(new Error('WebSocket connection timeout'));
            }, 5000);
        });
    }
    
    /**
     * Handle network connectivity changes
     */
    handleNetworkChange() {
        if (navigator.onLine) {
            console.log('Network connection restored');
            this.checkConnection();
        } else {
            console.log('Network connection lost');
            this.updateConnectionStatus('disconnected');
            const offlineMessage = this.getTranslation('chat_offline_message');
            this.addMessage(offlineMessage, 'system');
        }
    }
    
    /**
     * Add a message to the chat
     */
    addMessage(content, sender, timestamp = null) {
        if (!this.chatMessages) return;
        
        const messageElement = document.createElement('div');
        messageElement.className = `message ${sender}`;
        messageElement.setAttribute('role', 'listitem');
        
        const messageContent = document.createElement('div');
        messageContent.className = 'message-content';
        
        // Handle markdown formatting for assistant messages
        if (sender === 'assistant') {
            messageContent.innerHTML = this.formatMarkdown(content);
        } else {
            messageContent.textContent = content;
        }
        
        const messageTime = document.createElement('div');
        messageTime.className = 'message-time';
        messageTime.textContent = timestamp || this.formatTime(new Date());
        
        messageElement.appendChild(messageContent);
        messageElement.appendChild(messageTime);
        
        // Add to message history
        this.messageHistory.push({
            content,
            sender,
            timestamp: timestamp || new Date().toISOString()
        });
        
        // Add to DOM
        this.chatMessages.appendChild(messageElement);
        
        // Scroll to bottom
        this.scrollToBottom();
        
        // Announce to screen readers
        if (sender === 'assistant') {
            this.announceToScreenReader(content);
        }
    }
    
    /**
     * Format markdown content for display
     */
    formatMarkdown(content) {
        // Basic markdown formatting
        return content
            .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
            .replace(/\*(.*?)\*/g, '<em>$1</em>')
            .replace(/`(.*?)`/g, '<code>$1</code>')
            .replace(/\n/g, '<br>')
            .replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
    }
    
    /**
     * Show welcome message
     */
    showWelcomeMessage() {
        const welcomeMessage = this.getTranslation('chat_welcome_message');
        this.addMessage(welcomeMessage, 'assistant welcome');
    }
    
    /**
     * Show typing indicator
     */
    showTypingIndicator() {
        if (this.typingIndicator) {
            this.typingIndicator.style.display = 'flex';
            this.scrollToBottom();
        }
    }
    
    /**
     * Hide typing indicator
     */
    hideTypingIndicator() {
        if (this.typingIndicator) {
            this.typingIndicator.style.display = 'none';
        }
    }
    
    /**
     * Update send button state
     */
    updateSendButton() {
        if (!this.chatSend || !this.chatInput) return;
        
        const hasText = this.chatInput.value.trim().length > 0;
        const isConnected = this.isConnected;
        
        this.chatSend.disabled = !hasText || !isConnected;
    }
    
    /**
     * Scroll chat messages to bottom
     */
    scrollToBottom() {
        if (this.chatMessages) {
            setTimeout(() => {
                this.chatMessages.scrollTop = this.chatMessages.scrollHeight;
            }, 100);
        }
    }
    
    /**
     * Switch language
     */
    async switchLanguage(newLanguage) {
        if (newLanguage === this.language) return;
        
        const oldLanguage = this.language;
        this.language = newLanguage;
        
        try {
            // Update UI language
            this.updateLanguage(newLanguage);
            
            // Add language switch message
            const switchMessage = this.getTranslation('chat_language_switched');
            this.addMessage(switchMessage, 'system');
            
        } catch (error) {
            console.error('Error switching language:', error);
            // Revert language on error
            this.language = oldLanguage;
            this.updateLanguage(oldLanguage);
        }
    }
    
    /**
     * Update UI language
     */
    updateLanguage(language) {
        // Update all elements with data-i18n attributes
        const i18nElements = document.querySelectorAll('[data-i18n]');
        i18nElements.forEach(element => {
            const key = element.getAttribute('data-i18n');
            const translation = this.getTranslation(key);
            if (translation) {
                element.textContent = translation;
            }
        });
        
        // Update placeholder text
        const placeholderElements = document.querySelectorAll('[data-i18n-placeholder]');
        placeholderElements.forEach(element => {
            const key = element.getAttribute('data-i18n-placeholder');
            const translation = this.getTranslation(key);
            if (translation) {
                element.placeholder = translation;
            }
        });
    }
    
    /**
     * Get translation for a key
     */
    getTranslation(key) {
        // Use the existing i18n system if available
        if (window.i18nData && window.i18nData[this.language] && window.i18nData[this.language][key]) {
            return window.i18nData[this.language][key];
        }
        
        // Fallback to built-in translations
        const translations = {
            en: {
                chat_welcome_message: "Hello! I'm here to help you with our products. How can I assist you today?",
                chat_error_network: "Network error. Please check your connection and try again.",
                chat_error_server: "Server error. Please try again in a moment.",
                chat_error_general: "Something went wrong. Please try again.",
                chat_error_rate_limit: "Too many requests. Please wait a moment and try again.",
                chat_error_auth: "Authentication error. Please refresh the page.",
                chat_error_invalid_request: "Invalid request. Please try rephrasing your message.",
                chat_language_switched: "Language switched successfully.",
                chat_reconnecting: "Reconnecting...",
                chat_reconnected: "Reconnected successfully.",
                chat_connection_failed: "Connection failed. Please refresh the page to try again.",
                chat_retry_prompt: "Message failed to send.",
                chat_retry_button: "Retry",
                chat_retry_aria_label: "Retry sending message",
                chat_offline_message: "You're currently offline. Messages will be sent when connection is restored.",
                chat_status_online: "Online",
                chat_status_connecting: "Connecting...",
                chat_status_offline: "Offline"
            },
            es: {
                chat_welcome_message: "¡Hola! Estoy aquí para ayudarte con nuestros productos. ¿Cómo puedo asistirte hoy?",
                chat_error_network: "Error de red. Por favor verifica tu conexión e intenta de nuevo.",
                chat_error_server: "Error del servidor. Por favor intenta de nuevo en un momento.",
                chat_error_general: "Algo salió mal. Por favor intenta de nuevo.",
                chat_error_rate_limit: "Demasiadas solicitudes. Por favor espera un momento e intenta de nuevo.",
                chat_error_auth: "Error de autenticación. Por favor recarga la página.",
                chat_error_invalid_request: "Solicitud inválida. Por favor intenta reformular tu mensaje.",
                chat_language_switched: "Idioma cambiado exitosamente.",
                chat_reconnecting: "Reconectando...",
                chat_reconnected: "Reconectado exitosamente.",
                chat_connection_failed: "Conexión fallida. Por favor recarga la página para intentar de nuevo.",
                chat_retry_prompt: "El mensaje no se pudo enviar.",
                chat_retry_button: "Reintentar",
                chat_retry_aria_label: "Reintentar envío de mensaje",
                chat_offline_message: "Estás desconectado. Los mensajes se enviarán cuando se restaure la conexión.",
                chat_status_online: "En línea",
                chat_status_connecting: "Conectando...",
                chat_status_offline: "Desconectado"
            }
        };
        
        return translations[this.language]?.[key] || translations.en[key] || key;
    }
    
    /**
     * Update connection status
     */
    updateConnectionStatus(status) {
        this.isConnected = status === 'connected';
        
        if (this.chatStatus) {
            this.chatStatus.className = `chat-status ${status}`;
            
            let statusText;
            switch (status) {
                case 'connected':
                    statusText = this.getTranslation('chat_status_online') || 'Online';
                    break;
                case 'connecting':
                    statusText = this.getTranslation('chat_status_connecting') || 'Connecting...';
                    break;
                case 'disconnected':
                    statusText = this.getTranslation('chat_status_offline') || 'Offline';
                    break;
                default:
                    statusText = this.getTranslation('chat_status_offline') || 'Offline';
            }
            
            this.chatStatus.textContent = statusText;
        }
        
        // Update send button state
        this.updateSendButton();
    }
    
    /**
     * Check connection status
     */
    async checkConnection() {
        // For WebSocket, check the connection state
        if (this.websocket && this.websocket.readyState === WebSocket.OPEN) {
            this.updateConnectionStatus('connected');
            return;
        }
        
        // Try to reconnect WebSocket
        try {
            this.updateConnectionStatus('connecting');
            await this.ensureWebSocketConnection();
            
            // Show reconnected message if we were disconnected
            if (this.reconnectAttempts > 0) {
                const reconnectedMessage = this.getTranslation('chat_reconnected') || 'Reconnected successfully.';
                this.addMessage(reconnectedMessage, 'system');
                this.reconnectAttempts = 0;
            }
        } catch (error) {
            console.error('Connection check failed:', error);
            this.updateConnectionStatus('disconnected');
        }
    }
    
    /**
     * Format timestamp for display
     */
    formatTime(date) {
        return date.toLocaleTimeString(this.language === 'es' ? 'es-ES' : 'en-US', {
            hour: '2-digit',
            minute: '2-digit'
        });
    }
    
    /**
     * Generate unique session ID
     */
    generateSessionId() {
        return 'chat_' + Date.now() + '_' + Math.random().toString(36).substr(2, 9);
    }
    
    /**
     * Announce message to screen readers
     */
    announceToScreenReader(message) {
        const announcement = document.createElement('div');
        announcement.setAttribute('aria-live', 'polite');
        announcement.setAttribute('aria-atomic', 'true');
        announcement.className = 'sr-only';
        announcement.textContent = `Assistant: ${message}`;
        
        document.body.appendChild(announcement);
        
        // Remove after announcement
        setTimeout(() => {
            document.body.removeChild(announcement);
        }, 1000);
    }
    
    /**
     * Clear chat session
     */
    async clearSession() {
        try {
            await fetch(`${this.apiUrl}/chat/session/${this.sessionId}`, {
                method: 'DELETE'
            });
            
            // Clear UI
            if (this.chatMessages) {
                this.chatMessages.innerHTML = '';
            }
            
            // Reset session
            this.sessionId = this.generateSessionId();
            this.messageHistory = [];
            
            // Show welcome message
            this.showWelcomeMessage();
            
        } catch (error) {
            console.error('Error clearing session:', error);
        }
    }
    
    /**
     * Get session history
     */
    async getSessionHistory() {
        try {
            const response = await fetch(`${this.apiUrl}/chat/session/${this.sessionId}`);
            if (response.ok) {
                const sessionData = await response.json();
                return sessionData.messages || [];
            }
        } catch (error) {
            console.error('Error getting session history:', error);
        }
        return [];
    }
}

// Initialize chat client when script loads
console.log('🚀 Initializing chat client...');
try {
    window.chatClient = new ChatClient();
    console.log('✅ Chat client initialized successfully');
} catch (error) {
    console.error('❌ Failed to initialize chat client:', error);
}

// Export for testing
if (typeof module !== 'undefined' && module.exports) {
    module.exports = ChatClient;
}