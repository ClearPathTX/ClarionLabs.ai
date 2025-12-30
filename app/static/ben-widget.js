/**
 * B.E.N. Eligibility Verification Widget
 *
 * Embeddable widget for quick insurance eligibility verification on intake pages.
 *
 * Usage:
 * <div id="ben-eligibility-widget"></div>
 * <script src="https://your-api-domain.com/static/ben-widget.js"
 *         data-api-url="https://your-api-domain.com"
 *         data-api-key="your-public-api-key"></script>
 */

(function() {
    'use strict';

    // Get configuration from script tag
    const scriptTag = document.currentScript;
    const apiUrl = scriptTag?.getAttribute('data-api-url') || window.location.origin;
    const apiKey = scriptTag?.getAttribute('data-api-key') || '';
    const containerId = scriptTag?.getAttribute('data-container') || 'ben-eligibility-widget';
    const theme = scriptTag?.getAttribute('data-theme') || 'light';

    // Styles
    const styles = `
        .ben-widget {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, sans-serif;
            max-width: 480px;
            margin: 0 auto;
            padding: 24px;
            border-radius: 12px;
            box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -1px rgba(0, 0, 0, 0.06);
        }
        .ben-widget.light {
            background: #ffffff;
            color: #1f2937;
        }
        .ben-widget.dark {
            background: #1f2937;
            color: #f9fafb;
        }
        .ben-widget-header {
            text-align: center;
            margin-bottom: 20px;
        }
        .ben-widget-title {
            font-size: 20px;
            font-weight: 600;
            margin: 0 0 8px 0;
        }
        .ben-widget-subtitle {
            font-size: 14px;
            opacity: 0.7;
            margin: 0;
        }
        .ben-widget-form {
            display: flex;
            flex-direction: column;
            gap: 16px;
        }
        .ben-widget-row {
            display: flex;
            gap: 12px;
        }
        .ben-widget-field {
            flex: 1;
        }
        .ben-widget-label {
            display: block;
            font-size: 13px;
            font-weight: 500;
            margin-bottom: 4px;
        }
        .ben-widget.dark .ben-widget-label {
            color: #d1d5db;
        }
        .ben-widget-input, .ben-widget-select {
            width: 100%;
            padding: 10px 12px;
            border: 1px solid #d1d5db;
            border-radius: 6px;
            font-size: 14px;
            box-sizing: border-box;
            transition: border-color 0.2s, box-shadow 0.2s;
        }
        .ben-widget.dark .ben-widget-input,
        .ben-widget.dark .ben-widget-select {
            background: #374151;
            border-color: #4b5563;
            color: #f9fafb;
        }
        .ben-widget-input:focus, .ben-widget-select:focus {
            outline: none;
            border-color: #3b82f6;
            box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.1);
        }
        .ben-widget-button {
            width: 100%;
            padding: 12px 16px;
            background: #3b82f6;
            color: white;
            border: none;
            border-radius: 6px;
            font-size: 15px;
            font-weight: 500;
            cursor: pointer;
            transition: background 0.2s;
        }
        .ben-widget-button:hover {
            background: #2563eb;
        }
        .ben-widget-button:disabled {
            background: #9ca3af;
            cursor: not-allowed;
        }
        .ben-widget-spinner {
            display: inline-block;
            width: 16px;
            height: 16px;
            border: 2px solid #ffffff;
            border-radius: 50%;
            border-top-color: transparent;
            animation: ben-spin 0.8s linear infinite;
            margin-right: 8px;
            vertical-align: middle;
        }
        @keyframes ben-spin {
            to { transform: rotate(360deg); }
        }
        .ben-widget-result {
            margin-top: 20px;
            padding: 16px;
            border-radius: 8px;
            display: none;
        }
        .ben-widget-result.active {
            display: block;
            background: #d1fae5;
            border: 1px solid #10b981;
        }
        .ben-widget-result.inactive {
            display: block;
            background: #fee2e2;
            border: 1px solid #ef4444;
        }
        .ben-widget-result.error {
            display: block;
            background: #fef3c7;
            border: 1px solid #f59e0b;
        }
        .ben-widget.dark .ben-widget-result.active {
            background: #064e3b;
            border-color: #10b981;
        }
        .ben-widget.dark .ben-widget-result.inactive {
            background: #7f1d1d;
            border-color: #ef4444;
        }
        .ben-widget.dark .ben-widget-result.error {
            background: #78350f;
            border-color: #f59e0b;
        }
        .ben-widget-result-icon {
            font-size: 24px;
            margin-bottom: 8px;
        }
        .ben-widget-result-title {
            font-size: 16px;
            font-weight: 600;
            margin: 0 0 8px 0;
        }
        .ben-widget-result-details {
            font-size: 13px;
            margin: 0;
            line-height: 1.5;
        }
        .ben-widget-footer {
            margin-top: 16px;
            text-align: center;
            font-size: 11px;
            opacity: 0.5;
        }
        .ben-widget-footer a {
            color: inherit;
        }
    `;

    // Common payers list
    const commonPayers = [
        { value: '', label: 'Select Insurance Company' },
        { value: 'AETNA', label: 'Aetna' },
        { value: 'ANTHEM', label: 'Anthem Blue Cross Blue Shield' },
        { value: 'BCBS', label: 'Blue Cross Blue Shield' },
        { value: 'CIGNA', label: 'Cigna' },
        { value: 'HUMANA', label: 'Humana' },
        { value: 'KAISER', label: 'Kaiser Permanente' },
        { value: 'MEDICAID', label: 'Medicaid' },
        { value: 'MEDICARE', label: 'Medicare' },
        { value: 'OPTUM', label: 'Optum / UnitedHealthcare' },
        { value: 'TRICARE', label: 'Tricare' },
        { value: 'OTHER', label: 'Other' },
    ];

    // Widget HTML template
    function createWidgetHTML() {
        const payerOptions = commonPayers.map(p =>
            `<option value="${p.value}">${p.label}</option>`
        ).join('');

        return `
            <div class="ben-widget ${theme}">
                <div class="ben-widget-header">
                    <h3 class="ben-widget-title">Verify Your Insurance</h3>
                    <p class="ben-widget-subtitle">Quick eligibility check for treatment coverage</p>
                </div>

                <form class="ben-widget-form" id="ben-widget-form">
                    <div class="ben-widget-row">
                        <div class="ben-widget-field">
                            <label class="ben-widget-label">First Name *</label>
                            <input type="text" class="ben-widget-input" name="firstName" required placeholder="John">
                        </div>
                        <div class="ben-widget-field">
                            <label class="ben-widget-label">Last Name *</label>
                            <input type="text" class="ben-widget-input" name="lastName" required placeholder="Smith">
                        </div>
                    </div>

                    <div class="ben-widget-field">
                        <label class="ben-widget-label">Date of Birth *</label>
                        <input type="date" class="ben-widget-input" name="dob" required>
                    </div>

                    <div class="ben-widget-field">
                        <label class="ben-widget-label">Insurance Company *</label>
                        <select class="ben-widget-select" name="payer" required>
                            ${payerOptions}
                        </select>
                    </div>

                    <div class="ben-widget-field" id="other-payer-field" style="display: none;">
                        <label class="ben-widget-label">Insurance Company Name *</label>
                        <input type="text" class="ben-widget-input" name="otherPayer" placeholder="Enter insurance name">
                    </div>

                    <div class="ben-widget-field">
                        <label class="ben-widget-label">Member ID *</label>
                        <input type="text" class="ben-widget-input" name="memberId" required placeholder="ABC123456789">
                    </div>

                    <div class="ben-widget-field">
                        <label class="ben-widget-label">Phone Number</label>
                        <input type="tel" class="ben-widget-input" name="phone" placeholder="(555) 123-4567">
                    </div>

                    <button type="submit" class="ben-widget-button" id="ben-submit-btn">
                        Verify Eligibility
                    </button>
                </form>

                <div class="ben-widget-result" id="ben-widget-result">
                    <div class="ben-widget-result-icon" id="ben-result-icon"></div>
                    <h4 class="ben-widget-result-title" id="ben-result-title"></h4>
                    <p class="ben-widget-result-details" id="ben-result-details"></p>
                </div>

                <div class="ben-widget-footer">
                    Powered by <a href="https://clearpathtx.com" target="_blank">B.E.N.</a>
                </div>
            </div>
        `;
    }

    // Initialize widget
    function initWidget() {
        const container = document.getElementById(containerId);
        if (!container) {
            console.error(`B.E.N. Widget: Container #${containerId} not found`);
            return;
        }

        // Inject styles
        const styleEl = document.createElement('style');
        styleEl.textContent = styles;
        document.head.appendChild(styleEl);

        // Inject HTML
        container.innerHTML = createWidgetHTML();

        // Setup event listeners
        const form = document.getElementById('ben-widget-form');
        const payerSelect = form.querySelector('[name="payer"]');
        const otherPayerField = document.getElementById('other-payer-field');

        // Toggle other payer field
        payerSelect.addEventListener('change', function() {
            otherPayerField.style.display = this.value === 'OTHER' ? 'block' : 'none';
            const otherInput = otherPayerField.querySelector('input');
            otherInput.required = this.value === 'OTHER';
        });

        // Form submission
        form.addEventListener('submit', handleSubmit);
    }

    // Handle form submission
    async function handleSubmit(e) {
        e.preventDefault();

        const form = e.target;
        const submitBtn = document.getElementById('ben-submit-btn');
        const resultDiv = document.getElementById('ben-widget-result');

        // Get form data
        const formData = new FormData(form);
        const data = {
            first_name: formData.get('firstName'),
            last_name: formData.get('lastName'),
            date_of_birth: formData.get('dob'),
            payer_name: formData.get('payer') === 'OTHER'
                ? formData.get('otherPayer')
                : formData.get('payer'),
            member_id: formData.get('memberId'),
            phone: formData.get('phone') || null,
            source: 'widget',
            source_url: window.location.href,
        };

        // Show loading state
        submitBtn.disabled = true;
        submitBtn.innerHTML = '<span class="ben-widget-spinner"></span>Checking...';
        resultDiv.className = 'ben-widget-result';

        try {
            const response = await fetch(`${apiUrl}/api/ben/widget/verify`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    ...(apiKey && { 'X-Widget-Key': apiKey }),
                },
                body: JSON.stringify(data),
            });

            const result = await response.json();

            if (!response.ok) {
                throw new Error(result.detail || 'Verification failed');
            }

            showResult(result);

        } catch (error) {
            showError(error.message);
        } finally {
            submitBtn.disabled = false;
            submitBtn.innerHTML = 'Verify Eligibility';
        }
    }

    // Show verification result
    function showResult(result) {
        const resultDiv = document.getElementById('ben-widget-result');
        const iconEl = document.getElementById('ben-result-icon');
        const titleEl = document.getElementById('ben-result-title');
        const detailsEl = document.getElementById('ben-result-details');

        if (result.is_active) {
            resultDiv.className = 'ben-widget-result active';
            iconEl.textContent = '✓';
            titleEl.textContent = 'Coverage Active';

            let details = `Plan: ${result.plan_name || 'N/A'}`;
            if (result.network_status) {
                details += `<br>Network: ${result.network_status}`;
            }
            if (result.plan_type) {
                details += `<br>Type: ${result.plan_type}`;
            }
            if (result.deductible_remaining !== undefined) {
                details += `<br>Deductible Remaining: $${result.deductible_remaining}`;
            }
            detailsEl.innerHTML = details;
        } else {
            resultDiv.className = 'ben-widget-result inactive';
            iconEl.textContent = '✗';
            titleEl.textContent = 'Coverage Not Active';
            detailsEl.innerHTML = result.reason || 'Unable to verify coverage with the information provided. Please contact us for assistance.';
        }
    }

    // Show error
    function showError(message) {
        const resultDiv = document.getElementById('ben-widget-result');
        const iconEl = document.getElementById('ben-result-icon');
        const titleEl = document.getElementById('ben-result-title');
        const detailsEl = document.getElementById('ben-result-details');

        resultDiv.className = 'ben-widget-result error';
        iconEl.textContent = '!';
        titleEl.textContent = 'Verification Error';
        detailsEl.textContent = message || 'An error occurred. Please try again or contact us directly.';
    }

    // Initialize when DOM is ready
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initWidget);
    } else {
        initWidget();
    }

})();
