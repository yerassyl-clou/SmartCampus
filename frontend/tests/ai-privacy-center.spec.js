import {test,expect} from '@playwright/test'

const course='11111111-1111-4111-8111-111111111111',doc='33333333-3333-4333-8333-333333333333',thread='22222222-2222-4222-8222-222222222222'
const getPosts=page=>page.evaluate(()=>window.fixtureCalls.filter(x=>x.method==='POST'))
const card=(page,id)=>page.locator('section[aria-labelledby="ai-provider-'+id+'"]')
async function expand(page,id){
 const disclosure=card(page,id).locator(':scope > details')
 await expect(disclosure).toBeVisible()
 if(!await disclosure.evaluate(el=>el.open)) await disclosure.locator(':scope > summary').click()
}
async function chooseScope(page){
  await page.getByRole('combobox',{name:'Course',exact:true}).selectOption(course)
  await expect(page.getByRole('combobox',{name:'Ready syllabus',exact:true})).toContainText('Public syllabus.docx')
  await page.getByRole('combobox',{name:'Ready syllabus',exact:true}).selectOption(doc)
  await page.getByRole('combobox',{name:'Saved chat',exact:true}).selectOption(thread)
}

test.beforeEach(async({page})=>{
  await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort())
})

for(const [width,height] of [[320,740],[1440,920]]){
 test('separate consent notices, exact source and no inference · '+width,async({page})=>{
  await page.setViewportSize({width,height})
  await page.goto('/tests/ai-privacy-center-fixture.html')
  await expect(page.getByRole('heading',{name:'Privacy and AI'})).toBeVisible()
  await expect(page.getByRole('heading',{name:/Basic privacy notice/})).toBeVisible()
  for(const id of ['cf','gemini','groq','ax']) await expect(card(page,id).locator(':scope > details')).not.toHaveAttribute('open','')
  expect(await getPosts(page)).toEqual([])
  for(const id of ['cf','gemini','groq','ax']) await expand(page,id)
  await expect(card(page,'cf').getByText('Cloudflare reviewed processing fixture.')).toBeVisible()
  await expect(card(page,'gemini').getByRole('button',{name:'Allow eligible Gemini questions'})).toBeVisible()
  await expect(card(page,'groq').getByRole('button',{name:'Allow optional Groq chat'})).toBeVisible()
  await expect(card(page,'ax')).toContainText('Select a saved chat')
  await expect(card(page,'cf').getByRole('button',{name:'Allow syllabus AI'})).toHaveCount(0)
  expect(await getPosts(page)).toEqual([])
  await chooseScope(page)
  await expand(page,'ax')
  await expect(card(page,'ax').getByRole('button',{name:'Allow AxForge for this public syllabus'})).toBeVisible()
  await card(page,'cf').getByRole('button',{name:'Allow syllabus AI'}).click()
  await expect(card(page,'cf').getByRole('button',{name:'Withdraw syllabus AI consent'})).toBeEnabled()
  await card(page,'gemini').getByRole('button',{name:'Allow eligible Gemini questions'}).click()
  await expect(card(page,'gemini').getByRole('button',{name:'Withdraw Gemini consent'})).toBeEnabled()
  await card(page,'ax').getByRole('button',{name:'Allow AxForge for this public syllabus'}).click()
  await expect(card(page,'ax').getByRole('button',{name:'Withdraw AxForge consent'})).toBeEnabled()
  await card(page,'groq').getByRole('button',{name:'Allow optional Groq chat'}).click()
  await expect(card(page,'groq').getByRole('button',{name:'Withdraw Groq consent'})).toBeEnabled()
  const posts=await getPosts(page)
  expect(posts.map(p=>p.endpoint)).toEqual(['/assistant/consent','/assistant/gemini-consent','/threads/'+thread+'/assistant/public-material/consent','/chat/privacy/groq'])
  expect(posts[0].body).toEqual({accepted:true,notice_version:'assistant-v1',include_recent_context:false,include_tasks:false})
  expect(posts[2].body.document_id).toBe(doc)
  expect(new Set(posts.map(p=>p.key)).size).toBe(4)
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
 })
}

test('paused recipients remain individually withdrawable without an inference request',async({page})=>{
 await page.goto('/tests/ai-privacy-center-fixture.html#paused')
 await chooseScope(page)
 for(const [id,label] of [['cf','Withdraw syllabus AI consent'],['gemini','Withdraw Gemini consent'],['ax','Withdraw AxForge consent'],['groq','Withdraw Groq consent']]){
   const recipient=card(page,id)
   await expand(page,id)
   await expect(recipient.getByText('Currently unavailable',{exact:true})).toBeVisible()
   await recipient.getByRole('button',{name:label}).click()
   await expect(recipient.getByText('No active consent',{exact:true})).toBeVisible()
 }
 expect((await getPosts(page)).map(p=>p.endpoint)).toEqual(['/assistant/consent','/assistant/gemini-consent','/threads/'+thread+'/assistant/public-material/privacy','/chat/privacy/groq'])
})

test('stale selected source and lost Gemini write stay fail closed',async({page})=>{
 await page.goto('/tests/ai-privacy-center-fixture.html#lost')
 await chooseScope(page)
 await expand(page,'cf')
 await expand(page,'gemini')
 await page.evaluate(()=>window.bumpVersion())
 await card(page,'cf').getByRole('button',{name:'Allow syllabus AI'}).click()
 await expect(card(page,'cf').getByRole('alert')).toContainText('could not be confirmed')
 expect(await getPosts(page)).toEqual([])
 await card(page,'gemini').getByRole('button',{name:'Allow eligible Gemini questions'}).click()
 await expect(card(page,'gemini').getByRole('alert')).toContainText('could not be confirmed')
 await expect(card(page,'gemini').getByRole('button',{name:'Allow eligible Gemini questions'})).toBeDisabled()
 expect(await getPosts(page)).toHaveLength(1)
 await card(page,'gemini').getByRole('button',{name:'Refresh status'}).click()
 await expect(card(page,'gemini').getByRole('button',{name:'Withdraw Gemini consent'})).toBeEnabled()
 expect(await getPosts(page)).toHaveLength(1)
})

for(const [locale,heading] of [['ru','Конфиденциальность и ИИ'],['kk','Құпиялылық және ЖИ']]){
 test('localized consent center '+locale,async({page})=>{
  await page.setViewportSize({width:320,height:740})
  await page.goto('/tests/ai-privacy-center-fixture.html?locale='+locale)
  await expect(page.getByRole('heading',{name:heading})).toBeVisible()
  await expand(page,'gemini')
  await expect(card(page,'gemini').locator('p[lang="'+locale+'"]')).toBeVisible()
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(320)
  expect(await getPosts(page)).toEqual([])
 })
}

 test('a changed multi-recipient syllabus notice is never a Cloudflare-only approval',async({page})=>{
  await page.goto('/tests/ai-privacy-center-fixture.html#mixed')
  await chooseScope(page)
  await expand(page,'cf')
  await expect(card(page,'cf').getByText('Currently unavailable',{exact:true})).toBeVisible()
  await expect(card(page,'cf').getByRole('button',{name:'Allow syllabus AI'})).toHaveCount(0)
  await card(page,'cf').getByRole('button',{name:'Withdraw syllabus AI consent'}).click()
  await expect(card(page,'cf').getByText('No active consent',{exact:true})).toBeVisible()
  expect((await getPosts(page)).map(x=>x.body.accepted)).toEqual([false])
 })

 test('lazy Settings hash moves keyboard focus to AI privacy on mobile',async({page})=>{
  await page.setViewportSize({width:320,height:740})
  await page.goto('/tests/ai-privacy-center-fixture.html#ai-privacy')
  await expect(page.getByRole('heading',{name:'Privacy and AI'})).toBeFocused()
  expect(await getPosts(page)).toEqual([])
 })

// Account settings and the course chat share the same information-only document.
test('D4 account privacy policy is keyboard-readable and returns focus without a write',async({page})=>{
 await page.setViewportSize({width:320,height:740})
 await page.goto('/tests/ai-privacy-center-fixture.html')
 const link=page.getByRole('link',{name:'I agree to the privacy policy',exact:true})
 await link.focus();await page.keyboard.press('Enter')
 const dialog=page.getByRole('dialog',{name:'Privacy policy and AI recipient notices',exact:true})
 await expect(dialog).toBeVisible()
 await expect(dialog.getByRole('heading',{name:'Privacy policy and AI recipient notices',exact:true})).toBeFocused()
 const article=dialog.locator('article')
 await article.focus();await expect(article).toBeFocused()
 await page.keyboard.press('PageDown')
 await expect.poll(()=>article.evaluate(el=>el.scrollTop)).toBeGreaterThan(0)
 for(const name of ['Cloudflare Workers AI','Google Gemini Free','AxForge','Groq','OpenRouter','Z.AI'])
   await expect(dialog.getByText(name,{exact:true})).toBeAttached()
 expect(await getPosts(page)).toEqual([])
 await page.keyboard.press('Escape')
 await expect(dialog).toHaveCount(0)
 await expect(link).toBeFocused()
 expect(await getPosts(page)).toEqual([])
})
