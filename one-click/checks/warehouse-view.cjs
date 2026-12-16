// From a signed-in Playwright page on either Station. This does not submit a turn.
const assert = require('node:assert/strict');
module.exports = async function warehouseView(page) {
  const dialog = page.locator('#worker-output-dialog[open].with-agent[data-worker="opencode-02"]');
  await page.locator('.roster-item').filter({hasText:'Warehouse Robotics'}).click();
  await dialog.waitFor();
  try {
    const agent = dialog.locator('.harness-pane');
    const project = dialog.locator('.project-pane');
    const [a, p] = await Promise.all([agent.boundingBox(), project.boundingBox()]);
    assert.ok(a && p && p.x >= a.x + a.width - 1 && Math.abs(a.y - p.y) < 3, 'Expected side-by-side panes');
    const lab = project.frameLocator('iframe');
    const canvas = lab.locator('#floor');
    await canvas.waitFor();
    // A new batch starts on the measured baseline. The agent has to write,
    // compile and execute its planner before comparison is available.
    await lab.locator('#plan:enabled').waitFor({timeout:480000});
    await agent.locator('iframe').waitFor({timeout:140000});
    assert.ok(await canvas.evaluate(el=>el.width>100 && el.height>100 && !!el.getContext('webgl')));
    const scrub = lab.locator('#scrub');
    const before = await scrub.inputValue();
    await scrub.evaluate((el, prior) => new Promise((resolve,reject)=>{
      let n=0;
      const timer=setInterval(()=>{
        if(el.value!==prior){ clearInterval(timer); resolve(); }
        else if(++n>60){ clearInterval(timer); reject(Error('The schedule did not advance')); }
      },100);
    }),before);
    await lab.locator('#toggle').click();
    await scrub.fill('500');
    const score = async id=>{
      const mode=lab.locator('#'+id);
      await mode.click();
      assert.equal(await mode.getAttribute('aria-pressed'),'true');
      const match=(await lab.locator('#time').textContent()).match(/(\d+) \/ (\d+) s/);
      assert.ok(match && Number(match[2])>0);
      return {time:Number(match[1]),duration:Number(match[2])};
    };
    const base=await score('base'), plan=await score('plan');
    assert.equal(base.time,plan.time,'Comparison must preserve simulation time');
    await lab.locator('#top').click();
    await lab.locator('#reset').click();
    return {roundRobin:base.duration,agent:plan.duration};
  } finally {
    await dialog.locator('.close-output').click();
    await dialog.waitFor({state:'hidden'});
  }
};
