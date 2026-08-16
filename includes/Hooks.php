<?php
/**
 * Hook handlers for the Mara skin.
 *
 * @file
 * @ingroup Skins
 * @license GPL-2.0-or-later
 */

namespace MediaWiki\Skins\Mara;

use MediaWiki\Preferences\Hook\GetPreferencesHook;
use MediaWiki\User\UserOptionsLookup;

class Hooks implements GetPreferencesHook {

	private UserOptionsLookup $userOptionsLookup;

	public function __construct( UserOptionsLookup $userOptionsLookup ) {
		$this->userOptionsLookup = $userOptionsLookup;
	}

	/**
	 * Add a "Site theme" preference (light / dark / follow system) under
	 * the Appearance/skin section of Special:Preferences, so the choice
	 * made in the header toggle can be attached to a logged-in account
	 * rather than only living in local storage.
	 *
	 * @param \User $user
	 * @param array &$preferences
	 */
	public function onGetPreferences( $user, &$preferences ) {
		$current = $this->userOptionsLookup->getOption( $user, 'mara-theme', 'auto' );

		$preferences['mara-theme'] = [
			'type' => 'select',
			'label-message' => 'mara-pref-theme',
			'section' => 'rendering/skin',
			'options-messages' => [
				'mara-pref-theme-auto' => 'auto',
				'mara-pref-theme-light' => 'light',
				'mara-pref-theme-dark' => 'dark',
			],
			'default' => in_array( $current, [ 'auto', 'light', 'dark' ], true ) ? $current : 'auto',
		];
	}
}
