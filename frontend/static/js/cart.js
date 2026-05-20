/**
 * Cart page polling client for the Temporal Order Fulfillment demo.
 *
 * Loaded as a regular <script> from cart.html (no module syntax / no bundler).
 *
 * Responsibilities:
 *   1. POST a checkout request to /api/checkout when the user clicks Checkout.
 *   2. Poll GET /api/order-status/{order_id} every 1500ms.
 *   3. Diff the returned `steps` array by index against `renderedCount` and
 *      render only the new entries into #notificationBanner (newest on top).
 *   4. Stop polling once the workflow reaches a terminal status
 *      ("completed" or "failed") or the workflow id is unknown (HTTP 404).
 *   5. Allow the user to dismiss notifications via a delegated click handler.
 *
 * Security note: status `message` strings come from the server (workflow
 * status_steps). They are inserted via `textContent`, never `innerHTML`, so
 * any HTML-like content is rendered as plain text. Notification nodes are
 * built with `document.createElement` + `classList.add` so the `type` field
 * (which becomes part of a CSS class name) cannot inject markup either.
 */

// ---------------------------------------------------------------------------
// Module-level state
// ---------------------------------------------------------------------------

// setInterval handle for the active polling loop, or null when not polling.
let pollingTimerId = null;

// Number of status steps already rendered into the notification banner.
// Used to slice the latest server response: steps.slice(renderedCount).
let renderedCount = 0;

// The order_id returned by the most recent /api/checkout response.
let currentOrderId = null;

// Reference to the #notificationBanner element. Resolved on DOM ready.
let notificationBanner = null;

// Polling interval in milliseconds.
const POLL_INTERVAL_MS = 1500;


// ---------------------------------------------------------------------------
// Public functions
// ---------------------------------------------------------------------------

/**
 * Submit a checkout request and start polling for the resulting workflow's
 * status. Resets per-checkout UI state (clears the banner, zeroes the
 * rendered-count cursor) before the first poll fires.
 *
 * @param {string} scenario - "happy", "shipping_failure", or "card_declined"
 *   (must match a member of the `Scenario` StrEnum on the server).
 */
async function startCheckout(scenario) {
    try {
        const response = await fetch('/api/checkout', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ scenario: scenario })
        });

        if (!response.ok) {
            console.error('Checkout request failed: HTTP ' + response.status);
            return;
        }

        const json = await response.json();
        currentOrderId = json.order_id;
        renderedCount = 0;
        if (notificationBanner) {
            notificationBanner.innerHTML = '';
        }
        startPolling(currentOrderId);
    } catch (err) {
        console.error('Checkout request error:', err);
    }
}

/**
 * Begin polling /api/order-status/{orderId} every POLL_INTERVAL_MS.
 *
 * Each tick:
 *   - HTTP 200 + status === "running"          -> render new steps, keep polling
 *   - HTTP 200 + status in {completed, failed} -> render new steps, stop polling
 *   - HTTP 404                                 -> stop polling
 *   - HTTP 5xx or network error                -> log and keep polling
 *
 * @param {string} orderId
 */
function startPolling(orderId) {
    pollingTimerId = setInterval(async () => {
        try {
            const response = await fetch('/api/order-status/' + orderId);

            if (response.status === 404) {
                stopPolling();
                return;
            }

            if (response.status >= 500) {
                console.error('Order status poll failed: HTTP ' + response.status);
                return; // keep polling
            }

            if (!response.ok) {
                console.error('Order status poll returned unexpected HTTP ' + response.status);
                return; // keep polling on other non-2xx responses
            }

            const json = await response.json();
            const steps = Array.isArray(json.steps) ? json.steps : [];

            if (json.status === 'running') {
                renderNewSteps(steps);
            } else if (json.status === 'completed' || json.status === 'failed') {
                renderNewSteps(steps);
                stopPolling();
            }
        } catch (err) {
            // Network error or JSON parse error: log and keep polling so a
            // transient blip doesn't kill the UI's connection to the workflow.
            console.error('Order status poll error:', err);
        }
    }, POLL_INTERVAL_MS);
}

/**
 * Stop the active polling loop, if any. Safe to call multiple times.
 */
function stopPolling() {
    if (pollingTimerId) {
        clearInterval(pollingTimerId);
    }
    pollingTimerId = null;
}

/**
 * Render any newly-arrived status steps into the notification banner. The
 * server returns the full steps list every poll; we slice off the suffix we
 * have not yet shown, then prepend each entry so the newest notification sits
 * on top of the stack.
 *
 * @param {Array<{event: string, message: string, type: string, timestamp: string}>} steps
 */
function renderNewSteps(steps) {
    if (!notificationBanner) {
        return;
    }
    const newEntries = steps.slice(renderedCount);
    for (const step of newEntries) {
        const node = buildNotificationNode(step);
        notificationBanner.prepend(node);
    }
    renderedCount = steps.length;
}

/**
 * Delegated click handler attached once to #notificationBanner. Removes the
 * closest .notification ancestor when its dismiss button is clicked.
 *
 * @param {Event} event
 */
function dismissNotification(event) {
    const target = event.target;
    if (target && target.classList && target.classList.contains('notification-dismiss')) {
        const notification = target.closest('.notification');
        if (notification) {
            notification.remove();
        }
    }
}


// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

/**
 * Build a notification DOM node for a single status step. Constructed via
 * createElement + classList + textContent so neither the message nor the type
 * field can inject HTML. The dismiss button uses a Unicode multiplication
 * sign as its glyph.
 *
 * @param {{message: string, type: string}} step
 * @returns {HTMLDivElement}
 */
function buildNotificationNode(step) {
    const node = document.createElement('div');
    node.classList.add('notification');

    // step.type is one of "success" | "warning" | "error". Falling back to
    // a generic class avoids a malformed selector if the server ever sends
    // an unexpected value.
    const type = typeof step.type === 'string' ? step.type : '';
    if (type) {
        node.classList.add('notification--' + type);
    }

    const messageSpan = document.createElement('span');
    messageSpan.classList.add('notification-message');
    messageSpan.textContent = step.message != null ? String(step.message) : '';
    node.appendChild(messageSpan);

    const dismissButton = document.createElement('button');
    dismissButton.classList.add('notification-dismiss');
    dismissButton.setAttribute('type', 'button');
    dismissButton.setAttribute('aria-label', 'Dismiss notification');
    dismissButton.textContent = '\u00D7'; // multiplication sign (×)
    node.appendChild(dismissButton);

    return node;
}


// ---------------------------------------------------------------------------
// DOM ready wiring
// ---------------------------------------------------------------------------

function initCartPage() {
    notificationBanner = document.getElementById('notificationBanner');
    const checkoutButton = document.getElementById('checkoutButton');

    if (notificationBanner) {
        // Single delegated click handler for all current and future
        // notification dismiss buttons.
        notificationBanner.addEventListener('click', dismissNotification);
    }

    if (checkoutButton) {
        checkoutButton.addEventListener('click', () => {
            const checked = document.querySelector('input[name="scenario"]:checked');
            if (!checked) {
                console.error('No scenario selected');
                return;
            }
            startCheckout(checked.value);
        });
    }
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initCartPage);
} else {
    initCartPage();
}
