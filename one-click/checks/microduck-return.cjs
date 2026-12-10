// Run from a checkout with playwright installed and Chromium available.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');

async function verify(base) {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  try {
    const page = await browser.newPage();
    const streams = new Set();
    let tracking = false;
    let sceneFrames = 0;
    page.on('websocket', socket => {
      const path = new URL(socket.url()).pathname;
      if (!tracking || !(/^\/(api\/(ws|events|pty)|vm-visualizer\/04|microduck)\/?$/.test(path) || path === '/')) return;
      if (path === '/' || !path.startsWith('/api/')) {
        socket.on('framereceived', () => sceneFrames++);
      }
      streams.add(socket);
      socket.on('close', () => streams.delete(socket));
    });
    await page.goto(base, {waitUntil: 'domcontentloaded'});
    for (let cycle = 1; cycle <= 3; cycle++) {
      const card = page.locator('.window[data-id="ubuntu-04"]');
      const enter = card.getByRole('button', {name: /View output|Enter/i}).first();
      sceneFrames = 0;
      tracking = true;
      await enter.dispatchEvent('click');
      const dialog = page.locator('#worker-output-dialog[open]');
      await dialog.frameLocator('.project-pane iframe').locator('canvas').first().waitFor();
      await page.waitForFunction(() => !!document.querySelector('#worker-output-dialog .harness-pane iframe'));
      const sceneDeadline = Date.now() + 15000;
      while (!sceneFrames && Date.now() < sceneDeadline) await new Promise(resolve => setTimeout(resolve, 50));
      assert.ok(sceneFrames, 'No frames arrived from Isaac');
      const start = Date.now();
      await dialog.locator('.close-output').click({timeout: 5000});
      await dialog.waitFor({state: 'hidden', timeout: 5000});
      const elapsed = Date.now() - start;
      tracking = false;
      await page.locator('#zoom-in').click({timeout: 3000});
      await page.locator('#zoom-out').click({timeout: 3000});
      await page.waitForFunction(() => !document.querySelector('#worker-output-dialog iframe'));
      const deadline = Date.now() + 5000;
      while (streams.size && Date.now() < deadline) {
        await new Promise(resolve => setTimeout(resolve, 50));
      }
      assert.equal(streams.size, 0, 'MicroDuck kept a connection open after returning');
      console.log('Cycle %d: returned in %d ms and zoom responded', cycle, elapsed);
    }
  } finally {
    await browser.close();
  }
}

if (!process.argv[2]) throw new Error('Supply the constellation URL');
verify(process.argv[2]).catch(error => { console.error(error); process.exitCode = 1; });
