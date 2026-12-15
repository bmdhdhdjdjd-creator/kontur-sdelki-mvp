import {test,expect} from '@playwright/test';
import {readFile} from 'node:fs/promises';
import {join} from 'node:path';

const scenarios=[
  ['Разные реквизиты квартиры','reviewer',['extract.png','deal.pdf'],[]],
  ['Изменение реквизитов перед оплатой','analyst',['same.jpg'],['recipient','lastchange']],
  ['Продажа через представителя','other',[],['authority','contact']]
];
test.skip(!process.env.KONTUR_GGUF,'Requires local inference weights');
for(const [title,user,files,flags] of scenarios){
  test(title,async({page})=>{
    test.setTimeout(140000);
    await page.setViewportSize({width:390,height:844});
    await page.goto('/cabinet');
    await page.locator('#username').fill(user);
    await page.locator('#password').fill('test-password-long-123');
    await page.locator('#login-form button').click();
    await page.locator('#case-title').fill('Учебный пример · '+title);
    await page.locator('#new-case button').click();
    await expect(page.locator('#generate')).toBeEnabled();
    for(const name of files){
      await page.locator('#document').setInputFiles('tests/samples/'+name);
      await page.locator('#upload-form button').click();
      await expect(page.locator('#documents')).toContainText(name,{timeout:35000});
    }
    if(flags.includes('recipient')){
      await page.locator('[data-phase="1"]').click();
      await page.locator('[data-phase="2"]').click();
    }
    for(const flag of flags)await page.locator('#check-'+flag).selectOption('risk');
    if(flags.length)await page.locator('#save-checks').click();
    await page.locator('#generate').click();
    await expect(page.locator('#model-draft strong')).toContainText('Qwen3',{timeout:90000});
    const body=await page.locator('#model-draft p').innerText();
    expect(body.length).toBeGreaterThan(50);
    const pending=page.waitForEvent('download');
    await page.locator('#report-text').click();
    const file=await pending;
    expect(await readFile(await file.path(),'utf8')).toContain(body);
    if(process.env.KONTUR_EXAMPLES)await file.saveAs(join(process.env.KONTUR_EXAMPLES,title+'.txt'));
    await page.locator('#refresh').click();
    await expect(page.locator('#model-draft p')).toHaveText(body);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  });
}
