/**
 * Entry point for the skins.mara.scripts module (see "main" in skin.json).
 */
const theme = require( './theme.js' );
const mobileNav = require( './mobileNav.js' );
const dropdown = require( './dropdown.js' );
const search = require( './search.js' );

theme.init();
mobileNav.init();
dropdown.init();
search.init();
