// Call on an authenticated constellation page. Observe a real publication without
// submitting work, selecting a different session, or changing the supervisor.
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');

module.exports = async function corpusView(page, timeout = 60000) {
  const worker = 'openclaw-01';
  const dialog = page.locator('dialog[open]');
  await page.locator('.item[data-id="openclaw-01"]').click();
  await dialog.waitFor();
  try {
    const panes = dialog.locator('iframe:visible');
    await panes.nth(1).waitFor({timeout});
    const [a, b] = await Promise.all([panes.first().boundingBox(), panes.nth(1).boundingBox()]);
    assert(a && b && a.width > 0 && a.height > 0 && a.x + a.width <= b.x + 1);
    const frame = dialog.locator('.project-pane .screen').frameLocator('iframe');
    const chart = frame.locator('#corpus article');
    await chart.waitFor({timeout});
    const id = await chart.getAttribute('data-artifact');
    assert.match(id, /^[a-f0-9]{64}$/);
    const api = page.context().request;
    const status = await api.get(new URL('/api/output-status', page.url()).href);
    assert(status.ok());
    const task = (await status.json()).agents.find(x=>x.id===worker).current_task;
    assert.match(task, /^job-\d{6}$/);
    const meta = await api.get(new URL('/api/work/'+worker+'/'+task, page.url()).href);
    assert(meta.ok());
    const row = (await meta.json()).artifacts.find(f=>f.id===id && f.latest);
    assert(row, 'Chart must use the current worker and job');
    const raw = await api.get(new URL('/api/artifacts/'+id, page.url()).href);
    assert(raw.ok());
    const buf = await raw.body();
    assert.equal(buf.length,row.size_bytes);
    assert.equal(createHash('sha256').update(buf).digest('hex'),row.sha256);
    const range = chart.locator('input[type=range]').first();
    if (await range.count()) {
      const label = chart.locator('output').first();
      await range.press('Home');
      const before = await label.textContent();
      await range.press('End');
      assert.notEqual(await label.textContent(),before);
    } else {
      const last = chart.getByRole('button').last();
      if (await last.count()) {
        await last.click();
        assert.equal(await last.getAttribute('aria-pressed'),'true');
      }
    }
    const toggle = frame.locator('#corpus-toggle');
    await toggle.click();
    await chart.waitFor({state:'hidden'});
    await toggle.click();
    await chart.waitFor();
    return {task,id,source:row.path};
  } finally {
    await dialog.locator('.close-output').click();
    await dialog.waitFor({state:'hidden'});
  }
};
