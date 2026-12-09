"""Public/sandbox UI only. Manual TEST odds stay in an isolated browser."""
import asyncio,json,os
from pathlib import Path
from playwright.async_api import async_playwright
async def main():
 out=Path('probability-artifacts');out.mkdir(exist_ok=True)
 async with async_playwright() as p:
  browser=await p.chromium.launch();context=await browser.new_context(viewport={'width':390,'height':844},permissions=['clipboard-read','clipboard-write']);page=await context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  base=os.environ.get('PWA_URL','http://127.0.0.1:8020/');r=await page.goto(base+'probability.html',wait_until='networkidle');assert r.status==200
  await page.wait_for_function("document.getElementById('wQuality').textContent.includes('対数損失')")
  await page.select_option('#wScope','replay');await page.select_option('#wRace','0');assert '過去再構成' in await page.locator('#wRaceInfo').inner_text()
  selector=page.locator('[data-select]').first;await selector.check();assert '100円' in await page.locator('#wTotals').inner_text()
  assert '未取得' in await page.locator('#wHorses').inner_text()
  stamp=await page.evaluate("new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Tokyo',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}).format(new Date(Date.now()-60000)).replace(' ','T')")
  await page.fill('#wOddsAt',stamp);await page.locator('#wSource').fill('https://example.invalid/TEST_ONLY');await page.locator('#wSource').dispatch_event('change')
  await page.locator('[data-quote]').first.fill('6.0');await page.locator('[data-quote]').first.dispatch_event('change')
  await page.fill('#wBudget','100');await page.locator('#wBudget').dispatch_event('change');await page.locator('[data-stake]').first.fill('200');await page.locator('[data-stake]').first.dispatch_event('change');assert await page.locator('#wCopy').is_disabled()
  await page.fill('#wBudget','1000');await page.locator('#wBudget').dispatch_event('change');await page.locator('[data-stake]').first.fill('100');await page.locator('[data-stake]').first.dispatch_event('change')
  await page.click('#wSave');assert 'reference_user' in await page.locator('#wSaved').inner_text()
  await page.click('#wCopy');await page.wait_for_function("document.getElementById('wCopyStatus').textContent.includes('コピー済み')");assert await page.evaluate('navigator.clipboard.readText()')==await page.input_value('#wPreview')
  await page.select_option('#wScope','today');assert await page.locator('#wHorses').inner_text()=='レースを選択してください。'
  await page.select_option('#wScope','replay');await page.select_option('#wRace','0');assert await page.locator('[data-quote]').first.input_value()=='6.0'
  await page.reload(wait_until='networkidle');await page.wait_for_function("document.getElementById('wQuality').textContent.includes('対数損失')");await page.select_option('#wScope','replay');await page.select_option('#wRace','0');assert await page.locator('[data-quote]').first.input_value()=='6.0'
  assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth');await page.screenshot(path=str(out/'mobile.png'),full_page=True)
  assert not errors,errors;proof={'url':base+'probability.html','status':r.status,'mobile_overflow':False,'missing_odds_not_zero':True,'budget_blocks_copy':True,'copy_matches':True,'replay_is_reference_not_prospective':True,'scope_switch_clears_old_race':True,'reload_preserves_edits':True,'page_errors':errors,'manual_test_odds_only':True};(out/'verification.json').write_text(json.dumps(proof));print(json.dumps(proof));await browser.close()
asyncio.run(main())
