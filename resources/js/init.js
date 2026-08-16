/**
 * Entry point for the skins.mara.scripts module (see "main" in skin.json).
 */
var theme = require( './theme.js' );
var mobileNav = require( './mobileNav.js' );
var dropdown = require( './dropdown.js' );
var search = require( './search.js' );

theme.init();
mobileNav.init();
dropdown.init();
search.init();
