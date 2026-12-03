/**
 * Gestionnaire de Cookies Conforme CNIL - Design Natif CodyHouse (mb-site.com)
 */

(function () {
  'use strict';

  var STORAGE_KEY = 'mb_cookie_consent';
  var COOKIE_NAME = 'mb_cookie_consent';
  var VALIDITY_DAYS = 180; // 6 mois recommandés par la CNIL
  var VALIDITY_MS = VALIDITY_DAYS * 24 * 60 * 60 * 1000;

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
      console.warn('[CookieConsent] Erreur lecture consentement:', e);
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
      console.warn('[CookieConsent] Erreur enregistrement consentement:', e);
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
    if (document.getElementById('cc-banner-root')) return;

    var privacyUrl = 'politique-de-confidentialite.html';
    var shieldSvg = '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M8 1.5L2.5 3.8v4.2c0 3.5 2.3 5.8 5.5 6.5 3.2-.7 5.5-3 5.5-6.5V3.8L8 1.5z"/><polyline points="5.5 8 7.2 9.7 10.8 6.2"/></svg>';

    var container = document.createElement('div');
    container.id = 'cc-banner-root';
    container.innerHTML = [
      '<!-- Bandeau 1er niveau -->',
      '<div id="cc-banner-wrapper" class="cc-banner-wrapper cc-hidden" data-theme="dark" role="region" aria-label="Gestion des cookies">',
      '  <div class="cc-banner">',
      '    <div class="cc-banner__grid">',
      '      <div class="cc-banner__content">',
      '        <div class="cc-banner__header">',
      '          <span class="cc-banner__badge" aria-hidden="true">' + shieldSvg + '</span>',
      '          <h3 class="cc-banner__title">Respect de votre <em>vie privée</em></h3>',
      '        </div>',
      '        <p class="cc-banner__desc">',
      '          Nous utilisons des cookies strictement nécessaires au fonctionnement et à la sécurité du site. Avec votre accord, des traceurs optionnels peuvent être activés pour mesurer l\'audience. Vous pouvez accepter, refuser ou personnaliser votre choix (conservé 6 mois). Consultez notre <a href="' + privacyUrl + '">Politique de Confidentialité</a>.',
      '        </p>',
      '      </div>',
      '      <div class="cc-banner__actions">',
      '        <button type="button" id="cc-btn-accept" class="cc-btn cc-btn--primary">Tout accepter</button>',
      '        <button type="button" id="cc-btn-reject" class="cc-btn cc-btn--subtle">Tout refuser</button>',
      '        <button type="button" id="cc-btn-customize" class="cc-btn cc-btn--subtle">Personnaliser</button>',
      '      </div>',
      '    </div>',
      '  </div>',
      '</div>',

      '<!-- Modal de personnalisation 2ème niveau -->',
      '<div id="cc-modal-backdrop" class="cc-modal-backdrop cc-hidden" data-theme="dark" role="dialog" aria-modal="true" aria-labelledby="cc-modal-title">',
      '  <div class="cc-modal">',
      '    <div class="cc-modal__header">',
      '      <div style="display:flex;align-items:center;gap:0.65rem;">',
      '        <span class="cc-banner__badge" aria-hidden="true">' + shieldSvg + '</span>',
      '        <h3 id="cc-modal-title" class="cc-modal__title">Préférences des <em>Cookies</em></h3>',
      '      </div>',
      '      <button type="button" id="cc-modal-close" class="cc-modal__close" aria-label="Fermer">',
      '        <svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><line x1="2" y1="2" x2="12" y2="12"/><line x1="12" y1="2" x2="2" y2="12"/></svg>',
      '      </button>',
      '    </div>',
      '    <div class="cc-modal__body">',
      '      <p class="cc-modal__intro">',
      '        Conformément aux directives de la CNIL, aucun script non essentiel n\'est exécuté sans votre accord préalable. Vos choix sont mémorisés pendant <strong>6 mois</strong> et modifiables à tout moment en bas de page.',
      '      </p>',
      '      ',
      '      <!-- Catégorie 01 : Strictement nécessaires -->',
      '      <div class="cc-category">',
      '        <div class="cc-category__header">',
      '          <div class="cc-category__title-group">',
      '            <span class="cc-category__num">01</span>',
      '            <h4 class="cc-category__title">Cookies strictement nécessaires</h4>',
      '            <span class="cc-badge-active">Toujours actif</span>',
      '          </div>',
      '          <label class="cc-switch" title="Ces cookies sont indispensables">',
      '            <input type="checkbox" checked disabled>',
      '            <span class="cc-slider"></span>',
      '          </label>',
      '        </div>',
      '        <p class="cc-category__desc">',
      '          Indispensables à la navigation, à la sécurité (protection CSRF, anti-bot Cloudflare) et à la sauvegarde de votre choix de consentement.',
      '        </p>',
      '      </div>',
      '',
      '      <!-- Catégorie 02 : Mesure d\'audience -->',
      '      <div class="cc-category">',
      '        <div class="cc-category__header">',
      '          <div class="cc-category__title-group">',
      '            <span class="cc-category__num">02</span>',
      '            <h4 class="cc-category__title">Mesure d\'audience (Analytics)</h4>',
      '          </div>',
      '          <label class="cc-switch">',
      '            <input type="checkbox" id="cc-toggle-analytics">',
      '            <span class="cc-slider"></span>',
      '          </label>',
      '        </div>',
      '        <p class="cc-category__desc">',
      '          Permettent d\'établir des statistiques anonymisées de fréquentation pour améliorer l\'ergonomie et les performances du site.',
      '        </p>',
      '      </div>',
      '',
      '      <!-- Catégorie 03 : Marketing et contenus tiers -->',
      '      <div class="cc-category">',
      '        <div class="cc-category__header">',
      '          <div class="cc-category__title-group">',
      '            <span class="cc-category__num">03</span>',
      '            <h4 class="cc-category__title">Marketing &amp; Contenus tiers</h4>',
      '          </div>',
      '          <label class="cc-switch">',
      '            <input type="checkbox" id="cc-toggle-marketing">',
      '            <span class="cc-slider"></span>',
      '          </label>',
      '        </div>',
      '        <p class="cc-category__desc">',
      '          Permettent d\'afficher des contenus interactifs hébergés par des services tiers (lecteurs vidéo externes, intégrations sociales).',
      '        </p>',
      '      </div>',
      '    </div>',
      '    ',
      '    <div class="cc-modal__footer">',
      '      <button type="button" id="cc-btn-modal-reject" class="cc-btn cc-btn--subtle">Tout refuser</button>',
      '      <button type="button" id="cc-btn-modal-save" class="cc-btn cc-btn--subtle">Enregistrer mes choix</button>',
      '      <button type="button" id="cc-btn-modal-accept" class="cc-btn cc-btn--primary">Tout accepter</button>',
      '    </div>',
      '  </div>',
      '</div>'
    ].join('\n');

    document.body.appendChild(container);
    attachEvents();
  }

  function attachEvents() {
    var btnAccept = document.getElementById('cc-btn-accept');
    var btnReject = document.getElementById('cc-btn-reject');
    var btnCustomize = document.getElementById('cc-btn-customize');

    var btnModalAccept = document.getElementById('cc-btn-modal-accept');
    var btnModalReject = document.getElementById('cc-btn-modal-reject');
    var btnModalSave = document.getElementById('cc-btn-modal-save');
    var btnModalClose = document.getElementById('cc-modal-close');
    var modalBackdrop = document.getElementById('cc-modal-backdrop');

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
        var tAnalytics = document.getElementById('cc-toggle-analytics');
        var tMarketing = document.getElementById('cc-toggle-marketing');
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
      if (e.key === 'Escape' && modalBackdrop && !modalBackdrop.classList.contains('cc-hidden')) {
        hideModal();
      }
    });
  }

  function showBanner() {
    var banner = document.getElementById('cc-banner-wrapper');
    if (banner) banner.classList.remove('cc-hidden');
  }

  function hideBanner() {
    var banner = document.getElementById('cc-banner-wrapper');
    if (banner) banner.classList.add('cc-hidden');
  }

  function openModal() {
    var modal = document.getElementById('cc-modal-backdrop');
    if (!modal) return;

    var current = loadSavedConsent() || defaultConsent;
    var tAnalytics = document.getElementById('cc-toggle-analytics');
    var tMarketing = document.getElementById('cc-toggle-marketing');

    if (tAnalytics) tAnalytics.checked = Boolean(current.analytics);
    if (tMarketing) tMarketing.checked = Boolean(current.marketing);

    modal.classList.remove('cc-hidden');
  }

  function hideModal() {
    var modal = document.getElementById('cc-modal-backdrop');
    if (modal) modal.classList.add('cc-hidden');
  }

  function init() {
    buildUI();
    var consent = loadSavedConsent();
    if (consent) {
      applyConsent(consent);
      hideBanner();
    } else {
      showBanner();
    }
  }

  window.MBCookieConsent = {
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

  window.BayBayCookieConsent = window.MBCookieConsent;

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
