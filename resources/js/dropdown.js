/**
 * Generic dropdown behavior for every [data-mk-dropdown] panel:
 * notifications, user tools, page-actions "More", language variants.
 * One handler covers all of them since they share the same markup shape
 * (button[aria-haspopup] + .mk-dropdown-panel).
 */
function init() {
	var dropdowns = Array.prototype.slice.call(
		document.querySelectorAll( '[data-mk-dropdown]' )
	);
	if ( !dropdowns.length ) {
		return;
	}

	function closeAll() {
		dropdowns.forEach( function ( dd ) {
			dd.classList.remove( 'mk-is-open' );
			var btn = dd.querySelector( '[aria-haspopup]' );
			if ( btn ) {
				btn.setAttribute( 'aria-expanded', 'false' );
			}
		} );
	}

	dropdowns.forEach( function ( dd ) {
		var btn = dd.querySelector( '[aria-haspopup]' );
		if ( !btn ) {
			return;
		}

		btn.addEventListener( 'click', function ( e ) {
			e.stopPropagation();
			var wasOpen = dd.classList.contains( 'mk-is-open' );
			closeAll();
			if ( !wasOpen ) {
				dd.classList.add( 'mk-is-open' );
				btn.setAttribute( 'aria-expanded', 'true' );
			}
		} );
	} );

	document.addEventListener( 'click', closeAll );

	document.addEventListener( 'keydown', function ( e ) {
		if ( e.key === 'Escape' ) {
			closeAll();
		}
	} );
}

module.exports = { init: init };
