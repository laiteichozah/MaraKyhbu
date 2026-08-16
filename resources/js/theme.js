/**
 * Light/dark theme toggle. The initial theme is already rendered
 * server-side (SkinMara::getEffectiveTheme — saved user preference, or
 * the wiki's MaraDefaultTheme) via data-mk-theme on .mk-root, so this
 * only needs to: (a) apply a logged-out visitor's locally stored choice
 * if it differs, and (b) handle clicks on the toggle button.
 */
const STORAGE_KEY = 'mkTheme';

function getRoot() {
	return document.querySelector( '.mk-root' );
}

function getStored() {
	try {
		return mw.storage.get( STORAGE_KEY ) || null;
	} catch ( e ) {
		return null;
	}
}

function setStored( value ) {
	try {
		mw.storage.set( STORAGE_KEY, value );
	} catch ( e ) {
		// Storage unavailable (private browsing, quota, etc.) — the
		// choice just won't persist across page loads.
	}
}

function isCurrentlyDark( root ) {
	const current = root.getAttribute( 'data-mk-theme' );
	if ( current === 'dark' ) {
		return true;
	}
	if ( current === 'light' ) {
		return false;
	}
	return window.matchMedia && window.matchMedia( '(prefers-color-scheme: dark)' ).matches;
}

function init() {
	const root = getRoot();
	if ( !root ) {
		return;
	}

	const stored = getStored();
	if ( stored && stored !== root.getAttribute( 'data-mk-theme' ) ) {
		root.setAttribute( 'data-mk-theme', stored );
	}

	const toggle = document.getElementById( 'mk-theme-toggle' );
	if ( !toggle ) {
		return;
	}

	toggle.addEventListener( 'click', () => {
		const next = isCurrentlyDark( root ) ? 'light' : 'dark';
		root.setAttribute( 'data-mk-theme', next );
		setStored( next );
	} );
}

module.exports = { init: init };
