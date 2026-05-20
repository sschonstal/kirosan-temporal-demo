/**
 * Kirosan - Internationalization (i18n) Module
 * Handles language switching and content translation
 */

// Global i18n object to store translations
let i18nData = {};
let currentLanguage = 'en';

/**
 * Load translations from the API endpoint
 */
async function loadTranslations() {
    try {
        // Load both English and Spanish translations
        const [enResponse, esResponse] = await Promise.all([
            fetch('/api/i18n/en'),
            fetch('/api/i18n/es')
        ]);
        
        if (!enResponse.ok || !esResponse.ok) {
            throw new Error('Failed to load translations');
        }
        
        i18nData = {
            en: await enResponse.json(),
            es: await esResponse.json()
        };
        
        // Update the global reference
        window.i18nData = i18nData;
        
        console.log('Translations loaded successfully');
    } catch (error) {
        console.error('Error loading translations:', error);
        // Fallback to English if loading fails
        i18nData = { en: {} };
    }
}

/**
 * Get the saved language preference from localStorage
 * @returns {string} Language code (default: 'en')
 */
function getSavedLanguage() {
    const saved = localStorage.getItem('kirosan_language');
    return saved || 'en';
}

/**
 * Save language preference to localStorage
 * @param {string} language - Language code to save
 */
function saveLanguage(language) {
    localStorage.setItem('kirosan_language', language);
    console.log(`Language preference saved: ${language}`);
}

/**
 * Apply translations to all elements with data-i18n attribute
 * @param {string} language - Language code to apply
 */
function applyTranslations(language) {
    // Validate language exists in translations
    if (!i18nData[language]) {
        console.warn(`Language '${language}' not found, falling back to English`);
        language = 'en';
    }

    const translations = i18nData[language];
    
    // Find all elements with data-i18n attribute
    const elements = document.querySelectorAll('[data-i18n]');
    
    elements.forEach(element => {
        const key = element.getAttribute('data-i18n');
        
        if (translations[key]) {
            // Update text content
            element.textContent = translations[key];
        } else {
            console.warn(`Translation key '${key}' not found for language '${language}'`);
        }
    });
    
    // Find all elements with data-i18n-placeholder attribute
    const placeholderElements = document.querySelectorAll('[data-i18n-placeholder]');
    
    placeholderElements.forEach(element => {
        const key = element.getAttribute('data-i18n-placeholder');
        
        if (translations[key]) {
            // Update placeholder attribute
            element.placeholder = translations[key];
        } else {
            console.warn(`Translation key '${key}' not found for language '${language}'`);
            // Provide fallback placeholder
            if (key === 'chat_input_placeholder') {
                element.placeholder = language === 'es' ? 'Escribe tu mensaje...' : 'Type your message...';
            }
        }
    });
    
    // Update HTML lang attribute
    document.documentElement.lang = language;
    
    currentLanguage = language;
    console.log(`Applied translations for language: ${language}`);
}

/**
 * Switch to a different language
 * @param {string} language - Language code to switch to
 */
function switchLanguage(language) {
    applyTranslations(language);
    saveLanguage(language);
    
    // Update the dropdown selection
    const languageSelect = document.getElementById('languageSelect');
    if (languageSelect) {
        languageSelect.value = language;
    }
}

/**
 * Initialize the i18n system
 */
async function initializeI18n() {
    // Load translations
    await loadTranslations();
    
    // Get saved language preference or default to English
    const savedLanguage = getSavedLanguage();
    
    // Apply translations
    applyTranslations(savedLanguage);
    
    // Set up language selector
    const languageSelect = document.getElementById('languageSelect');
    if (languageSelect) {
        // Set initial value
        languageSelect.value = savedLanguage;
        
        // Add change event listener
        languageSelect.addEventListener('change', (event) => {
            const selectedLanguage = event.target.value;
            switchLanguage(selectedLanguage);
        });
    }
    
    console.log('i18n system initialized');
}

// Initialize when DOM is ready
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initializeI18n);
} else {
    // DOM is already ready
    initializeI18n();
}

// Export functions for potential external use
window.i18n = {
    switchLanguage,
    getCurrentLanguage: () => currentLanguage,
    getSupportedLanguages: () => Object.keys(i18nData),
    getTranslation: (key) => i18nData[currentLanguage]?.[key] || i18nData['en']?.[key] || key
};

// Also expose the raw translation data for backward compatibility
window.i18nData = i18nData;
