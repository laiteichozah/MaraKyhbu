<?php
/**
 * Smoke tests for the Mara skin. Run from a MediaWiki core checkout with
 * this skin installed under skins/Mara:
 *
 *   php tests/phpunit/phpunit.php --group Skins skins/Mara/tests/phpunit/SkinMaraTest.php
 *
 * @license GPL-2.0-or-later
 */

namespace MediaWiki\Skins\Mara\Tests;

use MediaWikiIntegrationTestCase;
use RequestContext;
use Skin;
use Title;

/**
 * @covers \MediaWiki\Skins\Mara\SkinMara
 * @group Skins
 */
class SkinMaraTest extends MediaWikiIntegrationTestCase {

	private function newSkin(): Skin {
		$factory = $this->getServiceContainer()->getSkinFactory();
		return $factory->makeSkin( 'mara' );
	}

	public function testSkinIsRegistered(): void {
		$factory = $this->getServiceContainer()->getSkinFactory();
		$this->assertArrayHasKey( 'mara', $factory->getInstalledSkins() );
	}

	public function testGetTemplateDataIncludesMaraKeys(): void {
		$context = new RequestContext();
		$context->setTitle( Title::newMainPage() );

		$skin = $this->newSkin();
		$skin->setContext( $context );

		$data = $skin->getTemplateData();

		$this->assertArrayHasKey( 'mara-theme', $data );
		$this->assertContains( $data['mara-theme'], [ 'light', 'dark', 'auto' ] );

		$this->assertArrayHasKey( 'mara-is-main-page', $data );
		$this->assertTrue( $data['mara-is-main-page'] );

		$this->assertArrayHasKey( 'mara-sitename', $data );
		$this->assertArrayHasKey( 'mara-logo-src', $data );
		$this->assertArrayHasKey( 'mara-has-wordmark', $data );
	}

	public function testEffectiveThemeFallsBackToConfiguredDefaultWhenInvalid(): void {
		$this->overrideConfigValue( 'MaraDefaultTheme', 'dark' );

		$context = new RequestContext();
		$context->setTitle( Title::newMainPage() );

		$skin = $this->newSkin();
		$skin->setContext( $context );

		$this->assertSame( 'dark', $skin->getTemplateData()['mara-theme'] );
	}
}
