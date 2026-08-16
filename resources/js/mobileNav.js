/**
 * Off-canvas mobile navigation drawer: open/close, focus trap, Escape to
 * close, backdrop click to close, and a body scroll lock while open.
 */
var CLOSE_TRANSITION_MS = 220;
var FOCUSABLE_SELECTOR =
	'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), ' +
	'textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

function init() {
	var toggle = document.getElementById( 'mk-mobile-toggle' );
	var nav = document.getElementById( 'mk-mobile-nav' );
	if ( !toggle || !nav ) {
		return;
	}

	var closeBtn = document.getElementById( 'mk-mobile-nav-close' );
	var backdrop = nav.querySelector( '[data-mk-mobile-backdrop]' );
	var lastFocused = null;

	function onKeydown( e ) {
		if ( e.key === 'Escape' ) {
			close();
			return;
		}
		if ( e.key !== 'Tab' ) {
			return;
		}
		var focusable = nav.querySelectorAll( FOCUSABLE_SELECTOR );
		if ( !focusable.length ) {
			return;
		}
		var first = focusable[ 0 ];
		var last = focusable[ focusable.length - 1 ];
		if ( e.shiftKey && document.activeElement === first ) {
			e.preventDefault();
			last.focus();
		} else if ( !e.shiftKey && document.activeElement === last ) {
			e.preventDefault();
			first.focus();
		}
	}

	function open() {
		lastFocused = document.activeElement;
		nav.hidden = false;
		// Reading offsetHeight forces layout so the class toggle below
		// starts a transition instead of jumping straight to open.
		// eslint-disable-next-line no-unused-expressions
		nav.offsetHeight;
		nav.classList.add( 'mk-is-open' );
		toggle.setAttribute( 'aria-expanded', 'true' );
		document.documentElement.classList.add( 'mk-scroll-locked' );
		document.addEventListener( 'keydown', onKeydown );

		var focusable = nav.querySelectorAll( FOCUSABLE_SELECTOR );
		if ( focusable.length ) {
			focusable[ 0 ].focus();
		}
	}

	function close() {
		nav.classList.remove( 'mk-is-open' );
		toggle.setAttribute( 'aria-expanded', 'false' );
		document.documentElement.classList.remove( 'mk-scroll-locked' );
		document.removeEventListener( 'keydown', onKeydown );

		window.setTimeout( function () {
			nav.hidden = true;
		}, CLOSE_TRANSITION_MS );

		if ( lastFocused && typeof lastFocused.focus === 'function' ) {
			lastFocused.focus();
		}
	}

	toggle.addEventListener( 'click', function () {
		if ( nav.classList.contains( 'mk-is-open' ) ) {
			close();
		} else {
			open();
		}
	} );

	if ( closeBtn ) {
		closeBtn.addEventListener( 'click', close );
	}

	if ( backdrop ) {
		backdrop.addEventListener( 'click', close );
	}
}

module.exports = { init: init };
