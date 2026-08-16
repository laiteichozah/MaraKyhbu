<?php
/**
 * Mara skin — a modern skin for the Mara Kyhbu wiki.
 *
 * @file
 * @ingroup Skins
 * @license GPL-2.0-or-later
 */

namespace MediaWiki\Skins\Mara;

use MediaWiki\MediaWikiServices;
use SkinMustache;

/**
 * SkinMara feeds the Mara skin.mustache/partials with data on top of what
 * SkinMustache already builds from core (data-portlets-*, data-logos,
 * html-title, etc.). It never renders raw user input into HTML itself —
 * everything below is either a config value, a message, or a bool flag.
 */
class SkinMara extends SkinMustache {

	private const VALID_THEMES = [ 'light', 'dark', 'auto' ];

	/**
	 * @inheritDoc
	 */
	public function getTemplateData() {
		$data = parent::getTemplateData();

		$title = $this->getTitle();

		$data['mara-theme'] = $this->getEffectiveTheme();
		$data['mara-is-main-page'] = (bool)( $title && $title->isMainPage() );
		$data['mara-sitename'] = $this->getConfig()->get( 'Sitename' );

		$this->addLogoData( $data );

		return $data;
	}

	/**
	 * Normalise the raw $wgLogo(s)-derived 'data-logos' array (from
	 * SkinComponentLogo, shape varies a lot between wikis depending on how
	 * much of $wgLogos they configured) into flat, template-friendly keys
	 * so Logo.mustache doesn't need to branch on which combination of
	 * '1x' / 'svg' / 'wordmark' happens to be set.
	 *
	 * @param array &$data
	 */
	private function addLogoData( array &$data ): void {
		$logos = $data['data-logos'] ?? [];

		$data['mara-logo-src'] = $logos['svg'] ?? $logos['1x'] ?? '';
		$data['mara-logo-src-2x'] = $logos['2x'] ?? '';
		$data['mara-has-wordmark'] = isset( $logos['wordmark']['src'] );
		$data['mara-wordmark-src'] = $logos['wordmark']['src'] ?? '';
		$data['mara-wordmark-width'] = $logos['wordmark']['width'] ?? '';
		$data['mara-wordmark-height'] = $logos['wordmark']['height'] ?? '';
	}

	/**
	 * Resolve the theme to render on first paint: a saved user preference
	 * takes priority, falling back to the wiki's configured default.
	 * The client-side theme.js module may still override this after load
	 * based on a locally stored choice for logged-out users.
	 */
	private function getEffectiveTheme(): string {
		$user = $this->getUser();
		$optionsLookup = MediaWikiServices::getInstance()->getUserOptionsLookup();
		$theme = $optionsLookup->getOption( $user, 'mara-theme' );

		if ( is_string( $theme ) && in_array( $theme, self::VALID_THEMES, true ) ) {
			return $theme;
		}

		$default = $this->getConfig()->get( 'MaraDefaultTheme' );
		return in_array( $default, self::VALID_THEMES, true ) ? $default : 'auto';
	}
}
