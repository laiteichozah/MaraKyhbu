/**
 * Light search enhancements. Suggestions themselves come from core's
 * mediawiki.searchSuggest module (a static dependency in skin.json) —
 * this file only adds a "/" focus shortcut and the mobile search toggle.
 */
function initShortcut() {
	document.addEventListener( 'keydown', function ( e ) {
		if ( e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey ) {
			return;
		}
		var active = document.activeElement;
		var tag = active && active.tagName;
		if ( tag === 'INPUT' || tag === 'TEXTAREA' || ( active && active.isContentEditable ) ) {
			return;
		}
		var input = document.getElementById( 'searchInput' );
		if ( input ) {
			e.preventDefault();
			input.focus();
		}
	} );
}

function initMobileToggle() {
	var toggle = document.getElementById( 'mk-mobile-search-toggle' );
	var wrap = document.getElementById( 'mk-header-search' );
	if ( !toggle || !wrap ) {
		return;
	}

	toggle.addEventListener( 'click', function () {
		var isOpen = wrap.classList.toggle( 'mk-is-open' );
		toggle.setAttribute( 'aria-expanded', isOpen ? 'true' : 'false' );
		if ( isOpen ) {
			var input = document.getElementById( 'searchInput' );
			if ( input ) {
				input.focus();
			}
		}
	} );
}

function init() {
	initShortcut();
	initMobileToggle();
}

module.exports = { init: init };
