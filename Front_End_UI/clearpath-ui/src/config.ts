/**
 * Application Configuration
 * Manages API endpoints for different environments
 */

// Determine environment
const isDevelopment = import.meta.env.DEV;
const isProduction = import.meta.env.PROD;

/**
 * API Base URL
 * - Development: http://localhost:8000
 * - Production: Use environment variable or window.location.origin
 * - Local Docker: http://localhost:8000 (when running on port 3001)
 */
const getApiBaseUrl = () => {
  const port = window.location.port;
  const hostname = window.location.hostname;

  // Local development (localhost ports) - prioritize this
  if (hostname === 'localhost' || hostname === '127.0.0.1') {
    if (port === '3001' || port === '3002' || port === '5173' || port === '5174' || port === '5175') {
      return 'http://localhost:8000';
    }
  }

  // AWS/Production - use same origin (nginx handles routing to backend)
  // Note: Does NOT include port 3002 (that's dev on localhost)
  if (port === '' || port === '80' || port === '443') {
    // Use same origin - nginx routes API calls to backend
    return window.location.origin;
  }

  // Production build with proper domain (nginx handles routing)
  if (isProduction) {
    return window.location.origin;
  }

  // Development fallback
  return 'http://localhost:8000';
};

export const API_BASE_URL = getApiBaseUrl();

/**
 * Full API URL with version
 */
export const API_URL = API_BASE_URL;

/**
 * Environment flag
 */
export const IS_PRODUCTION = isProduction;
export const IS_DEVELOPMENT = isDevelopment;

/**
 * App Version
 */
export const APP_VERSION = '0.1.0';

/**
 * App Name
 */
export const APP_NAME = 'ClarionLabs.AI';

/**
 * Enable debug logging
 */
export const DEBUG = isDevelopment;

// Log configuration in development
if (DEBUG) {
  console.log('🔧 App Configuration:', {
    API_BASE_URL,
    API_URL,
    IS_PRODUCTION,
    IS_DEVELOPMENT,
    APP_VERSION,
  });
}
