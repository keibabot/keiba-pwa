"""Isolated synthetic inputs. Never uploaded as forecasts or performance."""
import asyncio,json,os
from pathlib import Path
from playwright.async_api import async_playwright
async def main():
 out=Path('author-artifacts');out.mkdir(exist_ok=True)
 async with async_playwright() as p:
  b=await p.chromium.launch();ctx=await b.new_context(viewport={'width':390,'height':844},permissions=['clipboard-read','clipboard-write'])
  page=await ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  base=os.environ.get('PWA_URL','http://127.0.0.1:8020/');resp=await page.goto(base+'author.html',wait_until='networkidle');assert resp.status==200
  await page.wait_for_function('window.AuthorResearch && window.Tesseract')
  await page.fill('#aUrl','https://x.com/1nuO1EtvJlqlhyl/status/2127734426641875139');await page.click('#aRegister');await page.wait_for_function("document.getElementById('aUrlStatus').textContent.includes('未取得')")
  if os.environ.get('TEST_OCR','1')=='1':
   pic=await ctx.new_page();await pic.set_content('<body style="background:white;color:black;font:40px sans-serif;width:600px;height:140px">OCR TEST 12345<br>2R AXIS 5 OTHER 6 14</body>');image=await pic.screenshot();await pic.close()
   await page.set_input_files('#aImage',{'name':'TEST_ONLY.png','mimeType':'image/png','buffer':image});await page.click('#aOCR');await page.wait_for_function("document.getElementById('aOCRStatus').textContent.includes('OCR完了')",timeout=180000);assert len(await page.input_value('#aText'))>0
  await page.fill('#aText','大井\n2R 軸⑤ 相手⑥,⑭ ⭐＝⇔');await page.click('#aParse');assert await page.locator('[data-plan]').count()==9
  await page.click('[data-plan="trifecta_first"]');assert await page.locator('#aConfirm').is_disabled()
  await page.fill('#aDate','2030-12-01');await page.fill('#aTime','23:59');await page.check('#aOriginal');await page.check('#aMatch');await page.check('#aLinkMatch')
  await page.fill('#aRaceBudget','100');assert await page.locator('[data-plan="trifecta_first"]').is_disabled();await page.fill('#aRaceBudget','1000');await page.click('[data-plan="trifecta_first"]')
  await page.click('#aConfirm');await page.wait_for_function("document.getElementById('aConfirmStatus').textContent.includes('固定')")
  assert 'PWAが生成' in await page.input_value('#aPost');assert '@1nuO1EtvJlqlhyl' in await page.input_value('#aPost');assert '5→6→14' in await page.input_value('#aPost')
  await page.click('#aCopy');await page.wait_for_function("document.getElementById('aCopyStatus').textContent.includes('コピー済み')")
  assert await page.evaluate('navigator.clipboard.readText()')==await page.input_value('#aPost')
  assert '未投稿' in await page.locator('#aHistory').inner_text();await page.click('#aConfirm');assert '固定済み' in await page.locator('#aError').inner_text()
  assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth')
  await page.screenshot(path=str(out/'mobile.png'),full_page=True)
  await page.reload(wait_until='networkidle');assert '2030-12-01' in await page.locator('#aHistory').inner_text()
  assert not errors,errors
  proof={'url':base+'author.html','status':resp.status,'url_only_not_fetched':True,'ocr_pixels_processed':os.environ.get('TEST_OCR','1')=='1','nine_plans':True,'budget_guard':True,'copy_matches':True,'same_race_duplicate_blocked':True,'reload_preserves_history':True,'mobile_overflow':False,'errors':errors,'fixtures_only':True}
  (out/'verification.json').write_text(json.dumps(proof,ensure_ascii=False));print(json.dumps(proof,ensure_ascii=False));await b.close()
asyncio.run(main())
