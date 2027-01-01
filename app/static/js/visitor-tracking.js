(function () {
    "use strict";

    const API_URL = "http://127.0.0.1:8000/api/visitors/track";

    function getOrCreateId(key) {
        let value = localStorage.getItem(key);

        if (!value) {
            value = crypto.randomUUID();
            localStorage.setItem(key, value);
        }

        return value;
    }

    const visitorUUID = getOrCreateId("stjoseph_visitor_uuid");

    let sessionUUID = getOrCreateId("stjoseph_session_uuid");

    function getDeviceType() {
        const ua = navigator.userAgent;

        if (/tablet|ipad/i.test(ua)) return "tablet";
        if (/mobile|android|iphone/i.test(ua)) return "mobile";

        return "desktop";
    }

    function getBrowser() {
        const ua = navigator.userAgent;

        if (ua.includes("Edg/")) return "Edge";
        if (ua.includes("Chrome/")) return "Chrome";
        if (ua.includes("Firefox/")) return "Firefox";
        if (ua.includes("Safari/")) return "Safari";

        return "Other";
    }

    async function trackEvent(
        eventName,
        elementName = null,
        eventData = null
    ) {
        const payload = {
            visitor_uuid: visitorUUID,
            session_uuid: sessionUUID,
            event_name: eventName,
            page_url: window.location.href,
            landing_page: window.location.href,
            referrer_url: document.referrer || null,
            element_name: elementName,
            device_type: getDeviceType(),
            browser: getBrowser(),
            event_data: eventData
        };

        try {
            const response = await fetch(API_URL, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify(payload)
            });

            if (!response.ok) {
                console.error("Visitor tracking failed:", response.status);
                return;
            }

            const result = await response.json();

            if (result.session_uuid) {
                sessionUUID = result.session_uuid;
                localStorage.setItem(
                    "stjoseph_session_uuid",
                    sessionUUID
                );
            }

        } catch (error) {
            console.error("Visitor tracking error:", error);
        }
    }

    // Record a page visit.
    trackEvent("page_view", null, {
        page: window.location.pathname
    });

    // Track clicks on elements marked for tracking.
    document.addEventListener("click", function (event) {
        const element = event.target.closest("[data-track]");

        if (!element) return;

        trackEvent(
            "button_click",
            element.dataset.track,
            {
                button: element.dataset.track
            }
        );
    });

})();