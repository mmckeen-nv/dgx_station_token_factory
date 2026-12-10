// Usage: node one-click/checks/windows-project-views.cjs <Windows constellation URL>
const { chromium } = require('playwright');
const assert = require('node:assert/strict');

async function verify(base) {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  try {
    const page = await browser.newPage({viewport: {width: 1536, height: 864}});
    await page.goto(base, {waitUntil: 'domcontentloaded'});
    const dialog = page.locator('#worker-output-dialog[open]');
    await page.locator('.roster-item').filter({hasText:'Airfoil CFD Lab'}).click();
    const project = dialog.frameLocator('.project-pane iframe');
    const image = project.locator('img[alt="Live ParaView airfoil project"]');
    await image.waitFor({state:'visible'});
    assert.ok(await image.evaluate(el => el.naturalWidth > 0 && getComputedStyle(el).clipPath !== 'none'));
    assert.equal(new URL(await image.evaluate(el => el.ownerDocument.URL)).origin, new URL(base).origin);
    await dialog.getByRole('button',{name:'Back to constellation'}).click();

    await page.locator('.roster-item').filter({hasText:'Fusion Reactor Lab'}).click();
    const lab = project.frameLocator('iframe[name="lab"]').frameLocator('iframe');
    const toggle = lab.locator('#particles');
    // The controls precede the embedded experiment data and its initialization script.
    await lab.locator('#cards article').nth(1).waitFor({timeout:60000});
    await toggle.waitFor();
    for (const size of [{width:1536,height:864},{width:1024,height:768}]) {
      await page.setViewportSize(size);
      await page.waitForFunction(() => window.innerWidth === document.querySelector('dialog[open]').clientWidth);
      const actual = await toggle.evaluate(() => ({width:innerWidth,height:innerHeight}));
      assert.ok(actual.width >= size.width - 3 && actual.height >= size.height - 140,
        'Fusion viewport too small: ' + JSON.stringify(actual));
      console.log('Fusion viewport '+actual.width+' × '+actual.height+' at '+size.width+' × '+size.height);
    }
    const initial = await toggle.getAttribute('aria-pressed');
    await toggle.click();
    assert.notEqual(await toggle.getAttribute('aria-pressed'), initial);
    await toggle.click();
    console.log('Airfoil desktop frame and Fusion comparison controls passed.');
  } finally {
    await browser.close();
  }
}
verify(process.argv[2]).catch(error => { console.error(error); process.exitCode=1; });
