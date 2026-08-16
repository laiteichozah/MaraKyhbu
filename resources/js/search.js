/**
 * Light search enhancements. Suggestions themselves come from core's
 * mediawiki.searchSuggest module (a static dependency in skin.json) —
 * this file only adds a "/" focus shortcut and the mobile search toggle.
 */
function initShortcut() {
	document.addEventListener( 'keydown', ( e ) => {
		if ( e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey ) {
			return;
		}
		const active = document.activeElement;
		const tag = active && active.tagName;
		if ( tag === 'INPUT' || tag === 'TEXTAREA' || ( active && active.isContentEditable ) ) {
			return;
		}
		const input = document.getElementById( 'searchInput' );
		if ( input ) {
			e.preventDefault();
			input.focus();
		}
	} );
}

function initMobileToggle() {
	const toggle = document.getElementById( 'mk-mobile-search-toggle' );
	const wrap = document.getElementById( 'mk-header-search' );
	if ( !toggle || !wrap ) {
		return;
	}

	toggle.addEventListener( 'click', () => {
		const isOpen = wrap.classList.toggle( 'mk-is-open' );
		toggle.setAttribute( 'aria-expanded', isOpen ? 'true' : 'false' );
		if ( isOpen ) {
			const input = document.getElementById( 'searchInput' );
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
