"""Browser stealth patches to avoid detection by Cloudflare, reCAPTCHA, etc."""

STEALTH_INIT_SCRIPT = """
// Fix webdriver detection
Object.defineProperty(navigator, 'webdriver', { get: () => undefined });

// Fix plugins
Object.defineProperty(navigator, 'plugins', {
    get: () => {
        const plugins = [
            { name: 'Chrome PDF Plugin', filename: 'internal-pdf-viewer' },
            { name: 'Chrome PDF Viewer', filename: 'mhjfbmdgcfjbbpaeojofohoefgiehjai' },
            { name: 'Native Client', filename: 'internal-nacl-plugin' },
        ];
        plugins.item = i => plugins[i];
        plugins.namedItem = name => plugins.find(p => p.name === name);
        plugins.refresh = () => {};
        return plugins;
    }
});

// Fix languages
Object.defineProperty(navigator, 'languages', { get: () => ['en-US', 'en'] });

// Fix Chrome runtime
window.chrome = { runtime: {}, csi: function(){}, loadTimes: function(){} };

// Fix permissions
if (navigator.permissions) {
    const origQuery = navigator.permissions.query;
    navigator.permissions.query = (params) => {
        if (params.name === 'notifications') {
            return Promise.resolve({ state: Notification.permission });
        }
        return origQuery.call(navigator.permissions, params);
    }
}

// Fix User-Agent Client Hints (reCAPTCHA / Cloudflare checks these)
if (navigator.userAgentData) {
    Object.defineProperty(navigator, 'userAgentData', {
        get: () => ({
            brands: [
                { brand: 'Chromium', version: '125' },
                { brand: 'Google Chrome', version: '125' },
                { brand: 'Not-A.Brand', version: '24' }
            ],
            mobile: false,
            platform: 'Windows',
            getHighEntropyValues: () => Promise.resolve({
                architecture: 'x86',
                bitness: '64',
                brands: [
                    { brand: 'Chromium', version: '125.0.6422.60' },
                    { brand: 'Google Chrome', version: '125.0.6422.60' },
                    { brand: 'Not-A.Brand', version: '24' }
                ],
                fullVersionList: [
                    { brand: 'Chromium', version: '125.0.6422.60' },
                    { brand: 'Google Chrome', version: '125.0.6422.60' },
                    { brand: 'Not-A.Brand', version: '24.0.0.0' }
                ],
                model: '',
                platform: '',
                platformVersion: '15.0.0',
                uaFullVersion: '125.0.6422.60',
            })
        })
    });
}
"""

CHROMIUM_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-sandbox",
    "--disable-features=UserAgentClientHint",
]
