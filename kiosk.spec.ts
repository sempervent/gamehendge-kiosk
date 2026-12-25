import {test,expect} from '@playwright/test'
test.use({viewport:{width:1280,height:400},hasTouch:true})
test('touch panel',async({page})=>{
 await page.goto('http://127.0.0.1:8787/')
 await expect(page.locator('main')).toContainText('Assessment',{timeout:22000})
 for(const name of ['Operations','Actions','Overview','Compute','Network','Storage','Services','IoT','Containers','AI','Power','Security','Resilience','Recovery','Alerts','Trends','Hosts','Scrapes']){
   await page.locator('nav').getByText(name,{exact:true}).tap()
   await expect(page.locator('header h2')).toHaveText(name)
   expect(await page.locator('main').evaluate(x=>x.scrollWidth<=x.clientWidth)).toBeTruthy()
   await page.getByLabel('Next tabs').tap()
 }
})
