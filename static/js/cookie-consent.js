/**
 * Gestionnaire de Cookies Conforme CNIL - Design Natif BayBay (baybay.mb-site.com)
 */

(function () {
  'use strict';

  var STORAGE_KEY = 'baybay_cookie_consent';
  var COOKIE_NAME = 'baybay_cookie_consent';
  var VALIDITY_DAYS = 180; // 6 mois recommandés par la CNIL
  var VALIDITY_MS = VALIDITY_DAYS * 24 * 60 * 60 * 1000;

  var isDesktopApp = Boolean(
    window.electronAPI ||
    navigator.userAgent.includes('BayBayDesktop') ||
    navigator.userAgent.includes('Electron') ||
    document.cookie.includes('baybay_is_desktop=1')
  );

  var defaultConsent = {
    necessary: true,
    analytics: false,
    marketing: false,
    timestamp: null,
    version: '1.0'
  };

  function getCookie(name) {
    var match = document.cookie.match(new RegExp('(^|;\\s*)(' + name + ')=([^;]*)'));
    return match ? decodeURIComponent(match[3]) : null;
  }

  function setCookie(name, value, days) {
    var expires = '';
    if (days) {
      var date = new Date();
      date.setTime(date.getTime() + (days * 24 * 60 * 60 * 1000));
      expires = '; expires=' + date.toUTCString();
    }
    var secure = location.protocol === 'https:' ? '; Secure' : '';
    document.cookie = name + '=' + encodeURIComponent(value) + expires + '; path=/; SameSite=Lax' + secure;
  }

  function loadSavedConsent() {
    try {
      var raw = localStorage.getItem(STORAGE_KEY) || getCookie(COOKIE_NAME);
      if (!raw) return null;
      var parsed = JSON.parse(raw);
      if (parsed && parsed.timestamp && (Date.now() - parsed.timestamp < VALIDITY_MS)) {
        return parsed;
      }
    } catch (e) {
      console.warn('[BayBayCookieConsent] Erreur lecture:', e);
    }
    return null;
  }

  function saveConsent(consent) {
    consent.necessary = true;
    consent.timestamp = Date.now();
    try {
      var serialized = JSON.stringify(consent);
      localStorage.setItem(STORAGE_KEY, serialized);
      setCookie(COOKIE_NAME, serialized, VALIDITY_DAYS);
    } catch (e) {
      console.warn('[BayBayCookieConsent] Erreur enregistrement:', e);
    }
    applyConsent(consent);
    hideBanner();
    hideModal();

    window.dispatchEvent(new CustomEvent('cookieConsentUpdated', { detail: consent }));
  }

  function applyConsent(consent) {
    var scripts = document.querySelectorAll('script[type="text/plain"][data-cookie-category]');
    scripts.forEach(function (script) {
      var cat = script.getAttribute('data-cookie-category');
      if (consent[cat] === true) {
        var newScript = document.createElement('script');
        Array.from(script.attributes).forEach(function (attr) {
          if (attr.name !== 'type' && attr.name !== 'data-cookie-category') {
            newScript.setAttribute(attr.name, attr.value);
          }
        });
        newScript.type = 'text/javascript';
        newScript.text = script.text;
        script.parentNode.insertBefore(newScript, script);
        script.parentNode.removeChild(script);
      }
    });

    if (window.gtag) {
      window.gtag('consent', 'update', {
        analytics_storage: consent.analytics ? 'granted' : 'denied',
        ad_storage: consent.marketing ? 'granted' : 'denied'
      });
    }
  }

  function buildUI() {
    if (document.getElementById('bb-cc-banner-root') || isDesktopApp) return;

    var privacyUrl = '/politique-de-confidentialite';
    var shieldSvg = '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M8 1.5L2.5 3.8v4.2c0 3.5 2.3 5.8 5.5 6.5 3.2-.7 5.5-3 5.5-6.5V3.8L8 1.5z"/><polyline points="5.5 8 7.2 9.7 10.8 6.2"/></svg>';

    var container = document.createElement('div');
    container.id = 'bb-cc-banner-root';
    container.innerHTML = [
      '<!-- Bandeau 1er niveau -->',
      '<div id="bb-cc-banner-wrapper" class="bb-cc-banner-wrapper bb-cc-hidden" data-theme="dark" role="region" aria-label="Gestion des cookies BayBay">',
      '  <div class="bb-cc-banner">',
      '    <div class="bb-cc-banner__grid">',
      '      <div class="bb-cc-banner__content">',
      '        <div class="bb-cc-banner__header">',
      '          <span class="bb-cc-banner__badge" aria-hidden="true">' + shieldSvg + '</span>',
      '          <h3 class="bb-cc-banner__title">Protection de vos <em>données</em> &amp; <em>Cookies</em></h3>',
      '        </div>',
      '        <p class="bb-cc-banner__desc">',
      '          BayBay utilise des cookies strictement nécessaires à la sécurité de vos sessions, à la protection CSRF et à la gestion de vos espaces locatifs. Avec votre accord, des traceurs optionnels peuvent être activés (conservés 6 mois). Consultez notre <a href="' + privacyUrl + '">Politique de Confidentialité</a>.',
      '        </p>',
      '      </div>',
      '      <div class="bb-cc-banner__actions">',
      '        <button type="button" id="bb-cc-btn-accept" class="bb-cc-btn bb-cc-btn--primary">Tout accepter</button>',
      '        <button type="button" id="bb-cc-btn-reject" class="bb-cc-btn bb-cc-btn--subtle">Tout refuser</button>',
      '        <button type="button" id="bb-cc-btn-customize" class="bb-cc-btn bb-cc-btn--subtle">Personnaliser</button>',
      '      </div>',
      '    </div>',
      '  </div>',
      '</div>',

      '<!-- Modal de personnalisation 2ème niveau -->',
      '<div id="bb-cc-modal-backdrop" class="bb-cc-modal-backdrop bb-cc-hidden" data-theme="dark" role="dialog" aria-modal="true" aria-labelledby="bb-cc-modal-title">',
      '  <div class="bb-cc-modal">',
      '    <div class="bb-cc-modal__header">',
      '      <div style="display:flex;align-items:center;gap:0.65rem;">',
      '        <span class="bb-cc-banner__badge" aria-hidden="true">' + shieldSvg + '</span>',
      '        <h3 id="bb-cc-modal-title" class="bb-cc-modal__title">Préférences des <em>Cookies</em></h3>',
      '      </div>',
      '      <button type="button" id="bb-cc-modal-close" class="bb-cc-modal__close" aria-label="Fermer">',
      '        <svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><line x1="2" y1="2" x2="12" y2="12"/><line x1="12" y1="2" x2="2" y2="12"/></svg>',
      '      </button>',
      '    </div>',
      '    <div class="bb-cc-modal__body">',
      '      <p class="bb-cc-modal__intro">',
      '        Conformément aux directives de la CNIL, vous pouvez activer ou désactiver les différentes catégories de cookies ci-dessous. Vos choix sont conservés pendant <strong>6 mois</strong> et modifiables à tout moment en bas de page.',
      '      </p>',
      '      ',
      '      <!-- Catégorie 01 : Strictement nécessaires -->',
      '      <div class="bb-cc-category">',
      '        <div class="bb-cc-category__header">',
      '          <div class="bb-cc-category__title-group">',
      '            <span class="bb-cc-category__num">01</span>',
      '            <h4 class="bb-cc-category__title">Cookies strictement nécessaires</h4>',
      '            <span class="bb-cc-badge-active">Toujours actif</span>',
      '          </div>',
      '          <label class="bb-cc-switch" title="Indispensable au fonctionnement de l\'application">',
      '            <input type="checkbox" checked disabled>',
      '            <span class="bb-cc-slider"></span>',
      '          </label>',
      '        </div>',
      '        <p class="bb-cc-category__desc">',
      '          Indispensables à l\'authentification de votre compte, à la protection anti-CSRF, à la sécurité anti-bot Cloudflare Turnstile et à la sauvegarde de votre consentement.',
      '        </p>',
      '      </div>',
      '',
      '      <!-- Catégorie 02 : Mesure d\'audience -->',
      '      <div class="bb-cc-category">',
      '        <div class="bb-cc-category__header">',
      '          <div class="bb-cc-category__title-group">',
      '            <span class="bb-cc-category__num">02</span>',
      '            <h4 class="bb-cc-category__title">Mesure d\'audience (Analytics)</h4>',
      '          </div>',
      '          <label class="bb-cc-switch">',
      '            <input type="checkbox" id="bb-cc-toggle-analytics">',
      '            <span class="bb-cc-slider"></span>',
      '          </label>',
      '        </div>',
      '        <p class="bb-cc-category__desc">',
      '          Permettent d\'analyser la fluidité d\'utilisation et d\'optimiser la génération des quittances ALUR et des bilans locatifs de manière strictement anonymisée.',
      '        </p>',
      '      </div>',
      '',
      '      <!-- Catégorie 03 : Marketing et contenus tiers -->',
      '      <div class="bb-cc-category">',
      '        <div class="bb-cc-category__header">',
      '          <div class="bb-cc-category__title-group">',
      '            <span class="bb-cc-category__num">03</span>',
      '            <h4 class="bb-cc-category__title">Marketing &amp; Contenus tiers</h4>',
      '          </div>',
      '          <label class="bb-cc-switch">',
      '            <input type="checkbox" id="bb-cc-toggle-marketing">',
      '            <span class="bb-cc-slider"></span>',
      '          </label>',
      '        </div>',
      '        <p class="bb-cc-category__desc">',
      '          Permettent l\'affichage de modules multimédias externes ou le suivi d\'informations relatives aux mises à jour logicielles.',
      '        </p>',
      '      </div>',
      '    </div>',
      '    ',
      '    <div class="bb-cc-modal__footer">',
      '      <button type="button" id="bb-cc-btn-modal-reject" class="bb-cc-btn bb-cc-btn--subtle">Tout refuser</button>',
      '      <button type="button" id="bb-cc-btn-modal-save" class="bb-cc-btn bb-cc-btn--subtle">Enregistrer mes choix</button>',
      '      <button type="button" id="bb-cc-btn-modal-accept" class="bb-cc-btn bb-cc-btn--primary">Tout accepter</button>',
      '    </div>',
      '  </div>',
      '</div>'
    ].join('\n');

    document.body.appendChild(container);
    attachEvents();
  }

  function attachEvents() {
    var btnAccept = document.getElementById('bb-cc-btn-accept');
    var btnReject = document.getElementById('bb-cc-btn-reject');
    var btnCustomize = document.getElementById('bb-cc-btn-customize');

    var btnModalAccept = document.getElementById('bb-cc-btn-modal-accept');
    var btnModalReject = document.getElementById('bb-cc-btn-modal-reject');
    var btnModalSave = document.getElementById('bb-cc-btn-modal-save');
    var btnModalClose = document.getElementById('bb-cc-modal-close');
    var modalBackdrop = document.getElementById('bb-cc-modal-backdrop');

    if (btnAccept) {
      btnAccept.addEventListener('click', function () {
        saveConsent({ necessary: true, analytics: true, marketing: true });
      });
    }

    if (btnReject) {
      btnReject.addEventListener('click', function () {
        saveConsent({ necessary: true, analytics: false, marketing: false });
      });
    }

    if (btnCustomize) {
      btnCustomize.addEventListener('click', function () {
        openModal();
      });
    }

    if (btnModalAccept) {
      btnModalAccept.addEventListener('click', function () {
        saveConsent({ necessary: true, analytics: true, marketing: true });
      });
    }

    if (btnModalReject) {
      btnModalReject.addEventListener('click', function () {
        saveConsent({ necessary: true, analytics: false, marketing: false });
      });
    }

    if (btnModalSave) {
      btnModalSave.addEventListener('click', function () {
        var tAnalytics = document.getElementById('bb-cc-toggle-analytics');
        var tMarketing = document.getElementById('bb-cc-toggle-marketing');
        saveConsent({
          necessary: true,
          analytics: Boolean(tAnalytics && tAnalytics.checked),
          marketing: Boolean(tMarketing && tMarketing.checked)
        });
      });
    }

    if (btnModalClose) {
      btnModalClose.addEventListener('click', hideModal);
    }

    if (modalBackdrop) {
      modalBackdrop.addEventListener('click', function (e) {
        if (e.target === modalBackdrop) hideModal();
      });
    }

    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && modalBackdrop && !modalBackdrop.classList.contains('bb-cc-hidden')) {
        hideModal();
      }
    });
  }

  function showBanner() {
    if (isDesktopApp) return;
    var banner = document.getElementById('bb-cc-banner-wrapper');
    if (banner) banner.classList.remove('bb-cc-hidden');
  }

  function hideBanner() {
    var banner = document.getElementById('bb-cc-banner-wrapper');
    if (banner) banner.classList.add('bb-cc-hidden');
  }

  function openModal() {
    var modal = document.getElementById('bb-cc-modal-backdrop');
    if (!modal) {
      buildUI();
      modal = document.getElementById('bb-cc-modal-backdrop');
    }
    if (!modal) return;

    var current = loadSavedConsent() || defaultConsent;
    var tAnalytics = document.getElementById('bb-cc-toggle-analytics');
    var tMarketing = document.getElementById('bb-cc-toggle-marketing');

    if (tAnalytics) tAnalytics.checked = Boolean(current.analytics);
    if (tMarketing) tMarketing.checked = Boolean(current.marketing);

    modal.classList.remove('bb-cc-hidden');
  }

  function hideModal() {
    var modal = document.getElementById('bb-cc-modal-backdrop');
    if (modal) modal.classList.add('bb-cc-hidden');
  }

  function init() {
    if (isDesktopApp) return;
    buildUI();
    var consent = loadSavedConsent();
    if (consent) {
      applyConsent(consent);
      hideBanner();
    } else {
      showBanner();
    }
  }

  window.BayBayCookieConsent = {
    open: openModal,
    close: hideModal,
    acceptAll: function () {
      saveConsent({ necessary: true, analytics: true, marketing: true });
    },
    rejectAll: function () {
      saveConsent({ necessary: true, analytics: false, marketing: false });
    },
    getConsent: loadSavedConsent
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
