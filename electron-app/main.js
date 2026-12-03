const { app, BrowserWindow, shell, dialog, ipcMain } = require('electron');
const path = require('path');

// Fix taskbar icon grouping on Windows OS
if (process.platform === 'win32') {
    app.setAppUserModelId('com.baybay.gestionlocative');
}

// Hardware acceleration enabled for GPU rendering & high performance UI
const fs = require('fs');
const https = require('https');
const { spawn } = require('child_process');
const net = require('net');

// Configuration
const APP_NAME = 'Bay Bay';
let CLOUD_URL = 'https://baybay.mb-site.com'; // URL par défaut du serveur Cloud
let BACKEND_PORT = 5001;
let BACKEND_HOST = 'localhost';

// Charger config.json s'il existe pour pouvoir écraser l'URL si besoin
try {
    const configPath = path.join(__dirname, 'config.json');
    if (fs.existsSync(configPath)) {
        const configData = JSON.parse(fs.readFileSync(configPath, 'utf8'));
        if (configData.CLOUD_URL) {
            CLOUD_URL = configData.CLOUD_URL;
        }
        if (configData.BACKEND_PORT) {
            BACKEND_PORT = configData.BACKEND_PORT;
        }
        if (configData.BACKEND_HOST) {
            BACKEND_HOST = configData.BACKEND_HOST;
        }
    }
} catch (e) {
    console.error('Erreur chargement config.json:', e.message);
}

// Charger theme_config.json pour mémoriser le thème de l'application
let appTheme = 'dark';
const themeConfigPath = path.join(app.getPath('userData'), 'theme_config.json');
try {
    if (fs.existsSync(themeConfigPath)) {
        const data = JSON.parse(fs.readFileSync(themeConfigPath, 'utf8'));
        if (data.theme) {
            appTheme = data.theme;
        }
    }
} catch (e) {
    console.error('Erreur chargement theme_config.json:', e.message);
}

let mainWindow;
let windowLoaded = false;
let minTimePassed = false;

function checkAndShow() {
    if (windowLoaded && minTimePassed) {
        if (splashWindow && !splashWindow.isDestroyed()) {
            splashWindow.close();
        }
        if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.show();
            mainWindow.focus();
        }
    }
}

// Fonction utilitaire pour tester si le serveur Cloud est joignable de manière asynchrone rapide
function checkUrlReachable(urlStr, timeoutMs) {
    return new Promise((resolve) => {
        try {
            const parsed = new URL(urlStr);
            const port = parsed.port || (parsed.protocol === 'https:' ? 443 : 80);
            const host = parsed.hostname;
            
            const socket = new net.Socket();
            let resolved = false;
            
            socket.setTimeout(timeoutMs);
            
            socket.on('connect', () => {
                socket.destroy();
                if (!resolved) {
                    resolved = true;
                    resolve(true);
                }
            });
            
            socket.on('timeout', () => {
                socket.destroy();
                if (!resolved) {
                    resolved = true;
                    resolve(false);
                }
            });
            
            socket.on('error', () => {
                socket.destroy();
                if (!resolved) {
                    resolved = true;
                    resolve(false);
                }
            });
            
            socket.connect(port, host);
        } catch (e) {
            resolve(false);
        }
    });
}

function getConnectionErrorPage() {
    const isDark = appTheme !== 'light';
    const bg = isDark ? '#0b131a' : '#F2EFF6';
    const cardBg = isDark ? 'rgba(255,255,255,0.06)' : 'rgba(255,255,255,0.7)';
    const cardBorder = isDark ? 'rgba(255,255,255,0.1)' : 'rgba(0,0,0,0.08)';
    const titleColor = isDark ? '#f3f7ff' : '#121214';
    const textColor = isDark ? 'rgba(203,213,225,0.8)' : '#5C5C64';
    const btnBg = isDark ? 'linear-gradient(135deg,#4fafd9 0%,#1f5fb6 100%)' : 'linear-gradient(135deg,rgba(168,85,247,0.8) 0%,rgba(192,132,252,0.4) 100%)';
    const btnShadow = isDark ? 'rgba(31,95,182,0.4)' : 'rgba(168,85,247,0.25)';

    return `data:text/html;charset=utf-8,${encodeURIComponent(`<!DOCTYPE html>
<html><head><meta charset="UTF-8"><style>
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:100%;height:100%;background:${bg};display:flex;justify-content:center;align-items:center;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;-webkit-app-region:drag}
.card{background:${cardBg};border:1px solid ${cardBorder};border-radius:20px;padding:40px;max-width:420px;text-align:center;box-shadow:0 10px 40px rgba(0,0,0,0.15);-webkit-app-region:no-drag}
.icon{font-size:48px;margin-bottom:16px}
h1{font-size:20px;font-weight:700;color:${titleColor};margin-bottom:8px}
p{font-size:14px;color:${textColor};line-height:1.6;margin-bottom:24px}
.btn{display:inline-block;padding:12px 32px;border-radius:12px;font-size:14px;font-weight:600;cursor:pointer;border:1px solid rgba(255,255,255,0.25);color:#fff;background:${btnBg};box-shadow:0 4px 15px ${btnShadow};text-decoration:none;transition:all 0.2s ease}
.btn:hover{transform:translateY(-1px);filter:brightness(1.1)}
.url{font-size:12px;color:${textColor};opacity:0.6;margin-top:16px;word-break:break-all}
</style></head><body>
<div class="card">
<div class="icon">📡</div>
<h1>Connexion impossible</h1>
<p>Impossible de se connecter au serveur Bay Bay.<br>Vérifiez votre connexion internet et réessayez.</p>
<a class="btn" href="${escapeHtml(CLOUD_URL)}">Réessayer</a>
<div class="url">${escapeHtml(CLOUD_URL)}</div>
</div>
</body></html>`)}`;
}

function escapeHtml(str) {
    return String(str || '').replace(/[&<>"']/g, (ch) => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[ch]));
}

function safeOpenExternal(rawUrl) {
    try {
        const parsed = new URL(rawUrl);
        if (parsed.protocol === 'https:' || (parsed.protocol === 'http:' && (parsed.hostname === 'localhost' || parsed.hostname === '127.0.0.1'))) {
            shell.openExternal(parsed.toString());
        } else {
            console.warn('[Security] Blocked non-HTTPS external URL:', rawUrl);
        }
    } catch (e) {
        console.warn('[Security] Invalid external URL:', rawUrl);
    }
}

function isAllowedGitHubDownload(rawUrl) {
    try {
        const parsed = new URL(rawUrl);
        if (parsed.protocol !== 'https:') return false;
        const h = parsed.hostname.toLowerCase();
        return h === 'github.com' || h.endsWith('.githubusercontent.com');
    } catch (e) {
        return false;
    }
}

function getAppIconPath() {
    const candidates = [
        path.join(__dirname, 'build', 'icon.ico'),
        path.join(__dirname, 'door_logo.ico'),
        path.join(__dirname, 'icon.ico'),
        path.join(__dirname, 'door_logo.png')
    ];
    for (const p of candidates) {
        if (fs.existsSync(p)) return p;
    }
    return path.join(__dirname, 'door_logo.png');
}

function createMainWindow() {
    if (mainWindow) return mainWindow;
    const windowIcon = getAppIconPath();
    mainWindow = new BrowserWindow({
        width: 1400,
        height: 900,
        minWidth: 1000,
        minHeight: 600,
        show: false,
        frame: true,
        icon: windowIcon,
        backgroundColor: '#0f172a',
        autoHideMenuBar: true,
        webPreferences: {
            nodeIntegration: false,
            contextIsolation: true,
            sandbox: true,
            webSecurity: true,
            preload: path.join(__dirname, 'preload.js')
        },
        title: APP_NAME
    });
    try {
        mainWindow.setIcon(windowIcon);
    } catch (e) {}

    // Indiquer l'environnement Desktop dans l'UserAgent et les Headers HTTP (uniquement sur les origines BayBay)
    try {
        const defaultUa = mainWindow.webContents.getUserAgent();
        mainWindow.webContents.setUserAgent(defaultUa + ' BayBayDesktop/' + app.getVersion());
        const desktopFilter = {
            urls: [
                'https://baybay.mb-site.com/*',
                'https://mb-site.com/*',
                'http://127.0.0.1/*',
                'http://localhost/*'
            ]
        };
        mainWindow.webContents.session.webRequest.onBeforeSendHeaders(desktopFilter, (details, callback) => {
            details.requestHeaders['X-BayBay-Desktop'] = '1';
            callback({ requestHeaders: details.requestHeaders });
        });
    } catch (uaErr) {
        console.error('Error setting userAgent / headers:', uaErr);
    }

    // Track which URLs have already failed to prevent infinite cascade
    let failedUrls = new Set();

    // Raccourci F8 pour effacer la session (déconnexion forcée), F5 pour recharger
    mainWindow.webContents.on('before-input-event', (event, input) => {
        if (input.type !== 'keyDown') return;
        if (input.key === 'F8') {
            const session = mainWindow.webContents.session;
            session.clearStorageData().then(() => {
                console.log("Session et cookies effacés.");
                failedUrls.clear();
                mainWindow.loadURL(CLOUD_URL);
            });
        }
        if (input.key === 'F5') {
            failedUrls.clear();
            const curUrl = mainWindow.webContents.getURL();
            if (curUrl && curUrl.startsWith(CLOUD_URL)) {
                mainWindow.webContents.reloadIgnoringCache();
            } else {
                mainWindow.loadURL(CLOUD_URL);
            }
        }
    });

    function loadCloudOrFallback() {
        console.log(`Vérification de la disponibilité du serveur Cloud : ${CLOUD_URL}...`);
        checkUrlReachable(CLOUD_URL, 3000).then((isReachable) => {
            if (!mainWindow || mainWindow.isDestroyed()) return;
            if (isReachable) {
                console.log(`Le serveur Cloud est en ligne. Chargement de : ${CLOUD_URL}`);
                mainWindow.loadURL(CLOUD_URL);
            } else {
                console.log(`Le serveur Cloud est hors ligne. Affichage de l'écran d'erreur de connexion.`);
                showConnectionError();
            }
        });
    }

    function showConnectionError() {
        if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.loadURL(getConnectionErrorPage());
        }
    }

    loadCloudOrFallback();

    // Repli automatique en cas de problème de connexion
    mainWindow.webContents.on('did-fail-load', (event, errorCode, errorDescription, validatedURL) => {
        // Ignore aborted loads (e.g. when we navigate away before the page finishes)
        if (errorCode === -3) return;

        console.log(`Échec du chargement de l'URL : ${validatedURL} (Erreur ${errorCode}: ${errorDescription})`);
        failedUrls.add(validatedURL);

        // If Cloud URL failed, try local backend once
        const localUrl = `http://${BACKEND_HOST}:${BACKEND_PORT}`;
        if (validatedURL.startsWith(CLOUD_URL) && !failedUrls.has(localUrl)) {
            console.log(`Serveur Cloud inaccessible. Repli sur le serveur local : ${localUrl}...`);
            mainWindow.loadURL(localUrl);
        } else {
            // All options exhausted - show styled error page instead of white screen
            console.log(`Tous les serveurs sont inaccessibles. Affichage de la page d'erreur.`);
            showConnectionError();
        }
    });

    // Interception des téléchargements pour les ouvrir directement dans le navigateur externe (HTTPS uniquement)
    mainWindow.webContents.session.on('will-download', (event, item, webContents) => {
        const downloadUrl = item.getURL();
        event.preventDefault();
        safeOpenExternal(downloadUrl);
    });

    // Navigation interception
    mainWindow.webContents.on('will-navigate', (event, url) => {
        // Data URIs (page d'erreur)
        if (url.startsWith('data:')) {
            event.preventDefault();
            failedUrls.clear();
            loadCloudOrFallback();
            return;
        }

        // Si le lien est un fichier / PDF / export -> Ouvrir dans le navigateur externe
        if (url.includes('/pdf/') || url.includes('/uploads/') || url.endsWith('.pdf') || url.includes('download') || url.includes('/export/')) {
            event.preventDefault();
            safeOpenExternal(url);
            return;
        }

        // Ouvrir les domaines externes hors BayBay dans le navigateur (protege preload & session)
        try {
            const target = new URL(url);
            const cloudOrigin = new URL(CLOUD_URL).origin;
            const isLocal = target.hostname === '127.0.0.1' || target.hostname === 'localhost';
            if (target.origin !== cloudOrigin && !isLocal) {
                event.preventDefault();
                safeOpenExternal(url);
            }
        } catch (e) {
            event.preventDefault();
        }
    });

    mainWindow.webContents.setWindowOpenHandler(({ url }) => {
        safeOpenExternal(url);
        return { action: 'deny' };
    });

    mainWindow.on('closed', () => {
        mainWindow = null;
    });

    windowLoaded = false;
    minTimePassed = false;

    mainWindow.webContents.on('did-finish-load', () => {
        console.log("mainWindow: did-finish-load event fired.");
        // Always mark as loaded after a short delay to prevent white screen
        setTimeout(() => {
            if (!windowLoaded) {
                console.log("mainWindow: did-finish-load fallback triggered (no frontend-ready received).");
                windowLoaded = true;
                checkAndShow();
            }
        }, 2000);
    });

    setTimeout(() => {
        minTimePassed = true;
        checkAndShow();
    }, 900); // Affichage fluide sans blocage artificiel prolonge

    if (!app.isPackaged) {
        mainWindow.webContents.openDevTools();
    }

    mainWindow.setMenuBarVisibility(false);

    return mainWindow;
}

let splashWindow;
function createSplashWindow() {
    splashWindow = new BrowserWindow({
        width: 500,
        height: 420,
        frame: false,
        transparent: true,
        alwaysOnTop: true,
        resizable: false,
        hasShadow: true,
        show: false, // Hide initially to prevent a brief white screen flash before content loads
        icon: getAppIconPath(),
        webPreferences: {
            nodeIntegration: false,
            contextIsolation: true,
            sandbox: true,
            webSecurity: true
        }
    });

    const version = app.getVersion();
    splashWindow.loadFile(path.join(__dirname, 'splash.html'), { query: { version, theme: appTheme } });

    // Only show the splash screen once it has fully loaded to prevent white/blank rendering box
    splashWindow.once('ready-to-show', () => {
        if (splashWindow && !splashWindow.isDestroyed()) {
            splashWindow.show();
        }
    });

    splashWindow.on('closed', () => {
        splashWindow = null;
    });
}

function isNewerVersion(current, remote) {
    const cleanCurrent = current.replace(/^v/, '');
    const cleanRemote = remote.replace(/^v/, '');
    const currentParts = cleanCurrent.split('.').map(x => parseInt(x, 10) || 0);
    const remoteParts = cleanRemote.split('.').map(x => parseInt(x, 10) || 0);
    
    for (let i = 0; i < Math.max(currentParts.length, remoteParts.length); i++) {
        const c = currentParts[i] || 0;
        const r = remoteParts[i] || 0;
        if (r > c) return true;
        if (c > r) return false;
    }
    return false;
}

function checkViaWebRedirect(callback) {
    console.log('[Updater] Falling back to GitHub web redirect check...');
    const req = https.get('https://github.com/mlk0622/BayBay/releases/latest', { headers: { 'User-Agent': 'Mozilla/5.0' } }, (res) => {
        const location = res.headers.location;
        res.resume();
        if ((res.statusCode === 301 || res.statusCode === 302) && location) {
            const tag = location.split('/').pop();
            const currentVersion = app.getVersion();
            console.log(`[Updater] Web redirect: local=${currentVersion}, remote=${tag}`);
            if (tag && isNewerVersion(currentVersion, tag)) {
                const cleanTag = tag.replace(/^v/, '');
                const downloadUrl = `https://github.com/mlk0622/BayBay/releases/download/${tag}/Bay.Bay.Setup.${cleanTag}.exe`;
                console.log(`[Updater] Update found via web redirect: ${tag} -> ${downloadUrl}`);
                callback({
                    version: tag,
                    downloadUrl: downloadUrl,
                    assetName: `Bay.Bay.Setup.${cleanTag}.exe`,
                    notes: `Mise à jour vers ${tag}`
                });
                return;
            } else {
                console.log('[Updater] App is up to date (via web redirect).');
            }
        }
        callback(null);
    });
    req.on('error', (e) => {
        console.error('[Updater] Web redirect check failed:', e.message);
        callback(null);
    });
    req.setTimeout(8000, () => {
        req.destroy();
        callback(null);
    });
}

function checkForUpdates(callback) {
    console.log('[Updater] Checking for updates on GitHub...');
    const options = {
        hostname: 'api.github.com',
        path: '/repos/mlk0622/BayBay/releases/latest',
        headers: {
            'User-Agent': 'BayBay-Electron-App'
        },
        timeout: 8000
    };

    const req = https.get(options, (res) => {
        let data = '';
        res.on('data', (chunk) => { data += chunk; });
        res.on('end', () => {
            try {
                if (res.statusCode !== 200) {
                    console.log(`[Updater] GitHub API returned status ${res.statusCode}, trying web fallback...`);
                    checkViaWebRedirect(callback);
                    return;
                }
                const release = JSON.parse(data);
                const remoteVersion = release.tag_name;
                const currentVersion = app.getVersion();
                console.log(`[Updater] Local version: ${currentVersion}, Remote version: ${remoteVersion}`);
                
                if (remoteVersion && isNewerVersion(currentVersion, remoteVersion)) {
                    let downloadUrl = null;
                    let assetName = null;
                    if (release.assets && release.assets.length > 0) {
                        for (const asset of release.assets) {
                            const name = asset.name.toLowerCase();
                            if (name.endsWith('.exe') && (name.includes('setup') || name.includes('install') || name.includes('baybay'))) {
                                downloadUrl = asset.browser_download_url;
                                assetName = asset.name;
                                break;
                            }
                        }
                        if (!downloadUrl) {
                            for (const asset of release.assets) {
                                if (asset.name.toLowerCase().endsWith('.exe')) {
                                    downloadUrl = asset.browser_download_url;
                                    assetName = asset.name;
                                    break;
                                }
                            }
                        }
                    }
                    if (downloadUrl) {
                        console.log(`[Updater] New update available! Download URL: ${downloadUrl}`);
                        callback({
                            version: remoteVersion,
                            downloadUrl: downloadUrl,
                            assetName: assetName,
                            notes: release.body || ''
                        });
                    } else {
                        console.log('[Updater] No executable asset found in the latest release.');
                        callback(null);
                    }
                } else {
                    console.log('[Updater] App is up to date.');
                    callback(null);
                }
            } catch (e) {
                console.error('[Updater] Error parsing update check response, trying web fallback:', e);
                checkViaWebRedirect(callback);
            }
        });
    });

    let fallbackTriggered = false;
    function triggerFallback() {
        if (fallbackTriggered) return;
        fallbackTriggered = true;
        checkViaWebRedirect(callback);
    }

    req.on('error', (err) => {
        console.error('[Updater] Error checking for updates, trying web fallback:', err);
        triggerFallback();
    });

    req.on('timeout', () => {
        req.destroy();
        console.log('[Updater] Update check timed out, trying web fallback...');
        triggerFallback();
    });
}

function updateDownloadProgress(splashWindow, percent, downloadedSize, totalSize) {
    if (!splashWindow || splashWindow.isDestroyed()) return;
    const downloadedMB = (downloadedSize / (1024 * 1024)).toFixed(1);
    const totalMB = totalSize ? (totalSize / (1024 * 1024)).toFixed(1) : '?';
    const label = JSON.stringify(`Téléchargement : ${downloadedMB} Mo / ${totalMB} Mo (${percent}%)`);
    splashWindow.webContents.executeJavaScript(`
        (function() {
            const p = document.querySelector('.progress-bar-glow');
            if (p) {
                p.style.animation = 'none';
                p.style.transform = 'none';
                p.style.width = '${Math.min(100, Math.max(0, Number(percent) || 0))}%';
            }
            const txt = document.querySelector('.status-text');
            if (txt) {
                txt.textContent = ${label};
            }
        })();
    `).catch(() => {});
}

function showInstallingScreen(splashWindow) {
    if (!splashWindow || splashWindow.isDestroyed()) return;
    splashWindow.webContents.executeJavaScript(`
        (function() {
            const p = document.querySelector('.progress-bar-glow');
            if (p) {
                p.style.width = '100%';
                p.style.animation = 'fictive-loading 1.5s ease-in-out infinite';
            }
            const txt = document.querySelector('.status-text');
            if (txt) {
                txt.textContent = 'Installation de la mise à jour en cours...';
            }
        })();
    `).catch(() => {});
}

function downloadAndInstallUpdate(downloadUrl, splashWindow) {
    if (!isAllowedGitHubDownload(downloadUrl)) {
        dialog.showErrorBox('Erreur de sécurité', 'URL de téléchargement non autorisée.');
        createMainWindow();
        return;
    }

    const tempDir = app.getPath('temp');
    const fileName = 'BayBaySetupUpdate.exe';
    const filePath = path.join(tempDir, fileName);

    try {
        if (fs.existsSync(filePath)) fs.unlinkSync(filePath);
    } catch (e) {}

    const file = fs.createWriteStream(filePath);
    let aborted = false;

    function abortDownload(title, msg) {
        if (aborted) return;
        aborted = true;
        try { file.destroy(); } catch (e) {}
        try { if (fs.existsSync(filePath)) fs.unlinkSync(filePath); } catch (e) {}
        dialog.showErrorBox(title, msg);
        createMainWindow();
    }

    file.on('error', (err) => {
        abortDownload('Erreur disque', `Impossible d'écrire la mise à jour: ${err.message}`);
    });

    function download(url, redirectsLeft = 5) {
        if (!isAllowedGitHubDownload(url)) {
            abortDownload('Erreur de sécurité', 'Redirection vers un domaine non autorisé.');
            return;
        }
        const req = https.get(url, { headers: { 'User-Agent': 'BayBay-Electron-App' }, timeout: 30000 }, (response) => {
            if (response.statusCode === 301 || response.statusCode === 302 || response.statusCode === 307 || response.statusCode === 308) {
                response.resume();
                if (redirectsLeft <= 0 || !response.headers.location) {
                    abortDownload('Erreur de mise à jour', 'Trop de redirections lors du téléchargement.');
                    return;
                }
                download(response.headers.location, redirectsLeft - 1);
                return;
            }

            if (response.statusCode !== 200) {
                response.resume();
                abortDownload('Erreur de mise à jour', `Le serveur a renvoyé le statut ${response.statusCode}`);
                return;
            }

            const totalSizeHeader = response.headers['content-length'];
            const totalSize = totalSizeHeader ? parseInt(totalSizeHeader, 10) : 0;
            let downloadedSize = 0;
            let lastUiUpdate = 0;

            response.on('data', (chunk) => {
                downloadedSize += chunk.length;
                const now = Date.now();
                if (now - lastUiUpdate >= 150 || (totalSize > 0 && downloadedSize >= totalSize)) {
                    lastUiUpdate = now;
                    const percent = totalSize > 0 ? Math.round((downloadedSize / totalSize) * 100) : Math.min(99, Math.round((downloadedSize / (75 * 1024 * 1024)) * 100));
                    updateDownloadProgress(splashWindow, percent, downloadedSize, totalSize);
                }
            });

            response.pipe(file);

            file.on('finish', () => {
                if (aborted) return;
                file.close(() => {
                    if (aborted) return;
                    if (totalSize > 0 && downloadedSize !== totalSize) {
                        abortDownload('Erreur de téléchargement', 'Le fichier téléchargé est incomplet.');
                        return;
                    }
                    showInstallingScreen(splashWindow);
                    setTimeout(() => {
                        try {
                            const child = spawn(filePath, ['/S'], {
                                detached: true,
                                stdio: 'ignore',
                                windowsHide: true
                            });
                            child.unref();
                            // Quit immediately so all app.asar/exe file locks are released before NSIS writes
                            setTimeout(() => app.exit(0), 150);
                        } catch (e) {
                            abortDownload('Erreur de lancement', `Impossible de lancer l'installateur: ${e.message}`);
                        }
                    }, 350);
                });
            });
        });

        req.on('timeout', () => {
            req.destroy(new Error('Délai de téléchargement dépassé'));
        });

        req.on('error', (err) => {
            abortDownload('Erreur de téléchargement', `Impossible de télécharger la mise à jour: ${err.message}`);
        });
    }

    download(downloadUrl);
}

ipcMain.on('window-minimize', () => {
    if (mainWindow && !mainWindow.isDestroyed()) mainWindow.minimize();
});

ipcMain.on('window-maximize', () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
        if (mainWindow.isMaximized()) {
            mainWindow.unmaximize();
        } else {
            mainWindow.maximize();
        }
    }
});

ipcMain.on('window-close', () => {
    if (mainWindow && !mainWindow.isDestroyed()) mainWindow.close();
});

ipcMain.on('set-theme', (event, theme) => {
    if (theme !== 'light' && theme !== 'dark') return;
    appTheme = theme;
    try {
        fs.writeFileSync(themeConfigPath, JSON.stringify({ theme }), 'utf8');
        if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.setBackgroundColor(theme === 'light' ? '#F2EFF6' : '#0b131a');
        }
    } catch (e) {
        console.error('[Main] Impossible d\'enregistrer le thème:', e.message);
    }
});

const gotTheLock = app.requestSingleInstanceLock();
if (!gotTheLock) {
    app.quit();
} else {
    app.on('second-instance', () => {
        if (mainWindow) {
            if (mainWindow.isMinimized()) mainWindow.restore();
            mainWindow.focus();
        }
    });
}

app.whenReady().then(() => {
    if (!gotTheLock) return;
    console.log(`Démarrage de ${APP_NAME} en mode Cloud`);
    createSplashWindow();
    
    // Vérification rapide des mises à jour au démarrage (safe JSON.stringify sur version + notes)
    setTimeout(() => {
        let updateHandled = false;
        checkForUpdates((update) => {
            if (updateHandled) return;
            updateHandled = true;
            if (update && splashWindow && !splashWindow.isDestroyed()) {
                const versionEscaped = JSON.stringify(String(update.version || ''));
                const notesEscaped = JSON.stringify(String(update.notes || ''));
                splashWindow.webContents.executeJavaScript(`showUpdateModal(${versionEscaped}, ${notesEscaped})`).catch(() => {});
                
                splashWindow.once('page-title-updated', (event, title) => {
                    if (title === 'update-accept') {
                        downloadAndInstallUpdate(update.downloadUrl, splashWindow);
                    } else if (title === 'update-decline') {
                        createMainWindow();
                    }
                });
            } else {
                createMainWindow();
            }
        });
    }, 200);
});

ipcMain.on('frontend-ready', () => {
    console.log('[Main] Received frontend-ready signal from webapp.');
    windowLoaded = true;
    checkAndShow();
});

app.on('window-all-closed', () => {
    app.quit();
});

app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
        createMainWindow();
    }
});
