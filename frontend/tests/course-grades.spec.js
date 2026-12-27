import {test,expect} from '@playwright/test'
import {gradeCopy} from '../src/features/grades/gradeCopy.js'
const course='00000000-0000-4000-8000-000000000001', doc='00000000-0000-4000-8000-000000000002'
const route='/app/courses/'+course, on=process.env.SC_GRADES_TEST_FLAG!=='0'
const suggestion={status:'suggested',reason:null,finalGroupId:'final',schemaSource:{documentId:doc,revision:'f'.repeat(64)},
  groups:[{id:'practice',label:'Practice',weight:'60',mode:'items',items:[{id:'practice-1',label:'Practice 1',max:'3',score:null},
    {id:'midterm',label:'Midterm',max:'15',score:null}]},{id:'final',label:'Final',weight:'40',mode:'total',max:'100',score:null}],
  sources:[{groupId:'practice',locator:'table:1,row:2'},{groupId:'final',locator:'page:3'}]}
async function fixture(page){
  await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'
    ?route.continue():route.abort('blockedbyclient'))
  await page.addInitScript(()=>localStorage.setItem('sb-127-auth-token',JSON.stringify({access_token:'test-access',refresh_token:'test-refresh',
    token_type:'bearer',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'d2222222-2222-4222-8222-222222222222'}})))
  const mem={draft:null,revision:0,sourceStatus:'none',writes:[],reads:0,suggestions:0,manual:false,fail:false}
  const read=()=>({draft:mem.draft,revision:mem.revision,sourceStatus:mem.sourceStatus})
  await page.route('**/api/v2/**',async handler=>{
    const req=handler.request(),url=new URL(req.url()),path=url.pathname,reply=data=>handler.fulfill({json:{request_id:'grade-test',data}}),rows=items=>reply({items,next_cursor:null})
    if(path.endsWith('/session'))return reply({verified:true,allowed_mode:'workspace',role:'student',notice_version:'v1',current_notice_version:'v1',consent_state:'accepted'})
    if(path.endsWith('/courses/'+course))return reply({id:course,name:'Synthetic course'})
    if(path.endsWith('/documents'))return rows([{id:doc,title:'Synthetic syllabus.pdf',is_syllabus:true,status:'ready',version:1}])
    if(path.endsWith('/grades/suggestions')){
      mem.suggestions++;expect(req.method()).toBe('GET');expect(url.searchParams.get('document_id')).toBe(doc)
      return reply(mem.manual?{status:'manual',reason:'scheme_ambiguous',groups:[],sources:[],finalGroupId:null,schemaSource:null}:suggestion)
    }
    if(path.endsWith('/grades')){
      expect(req.headers().authorization).toBe('Bearer test-access')
      if(req.method()==='GET'){mem.reads++;return reply(read())}
      const body=req.postDataJSON();expect(req.method()).toBe('PUT');expect(req.headers()['idempotency-key']).toMatch(/^[\da-f-]{36}$/)
      if(mem.fail || body.expectedRevision!==mem.revision)return handler.fulfill({status:409,json:{request_id:'grade-test',error:{code:'revision_conflict'}}})
      mem.writes.push(body);mem.draft=body.draft;mem.revision++;return reply(read())
    }
    return rows([])
  })
  await page.goto(route)
  await expect(page.getByRole('heading',{name:'Synthetic course'})).toBeVisible()
  return mem
}
const tab=p=>p.locator('button[aria-controls="work-grades"]')
const grade=p=>p.locator('#work-grades')
const group=(p,id)=>grade(p).locator('[data-grade-group="'+id+'"]')
async function enter(p,id,score){await group(p,id).locator('input').first().fill(score)}
test('grade flag off leaves no tab or API reads',async({page})=>{
  test.skip(on);const m=await fixture(page);await expect(tab(page)).toHaveCount(0)
  await page.locator('[aria-controls="work-documents"]').click();await expect(page.locator('#work-documents')).toBeVisible()
  expect(m.reads).toBe(0);expect(m.writes).toEqual([])
})
test.describe('signed in course grades',()=>{
 test.skip(!on)
 test('quick entry: earned, impossible target, What if, no other writes, reload, conflict',async({page})=>{
  const m=await fixture(page);expect(m.reads).toBe(0);await tab(page).click();await expect(grade(page).getByRole('heading',{name:'Grade calculator'})).toBeVisible()
  await enter(page,'a1','24');await enter(page,'a2','27')
  await grade(page).getByLabel('Target course grade (%)').fill('80');await expect(grade(page).locator('.sc-grade-target-result')).toContainText('29')
  await grade(page).getByLabel('Target course grade (%)').fill('99');await expect(grade(page).locator('.sc-grade-target-result')).toContainText('no longer reachable')
  await grade(page).getByRole('button',{name:'What if',exact:true}).click();await enter(page,'final','32')
  await expect(grade(page).locator('.sc-grade-total strong')).toHaveText('83')
  await expect(grade(page).getByRole('button',{name:'Save grades'})).toHaveCount(0)
  await grade(page).getByRole('button',{name:'Actual grades',exact:true}).click()
  await expect(group(page,'final').locator('input')).toHaveValue('')
  await enter(page,'final','0');await expect(grade(page).locator('.sc-grade-summary dl')).toContainText('51%')
  await grade(page).getByRole('button',{name:'Save grades'}).click();await expect(grade(page).getByText('Grades saved')).toBeVisible()
  expect(m.writes).toHaveLength(1);expect(m.draft.groups[2].score).toBe(0)
  await page.reload();await tab(page).click();await expect(group(page,'final').locator('input')).toHaveValue('0')
  await enter(page,'final','32');m.fail=true;await grade(page).getByRole('button',{name:'Save grades'}).click()
  await expect(grade(page).getByText('This plan changed', {exact:false})).toBeVisible()
  await expect(group(page,'final').locator('input')).toHaveValue('32')
  expect(m.writes).toHaveLength(1)
 })
 test('review suggestion, confirm before replacing, add grades and configure personal scale',async({page})=>{
  const m=await fixture(page);await tab(page).click();await enter(page,'a1','7')
  await grade(page).getByText('Use a syllabus',{exact:true}).click()
  await grade(page).getByLabel('Ready syllabus').selectOption(doc)
  await grade(page).getByRole('button',{name:'Review suggestion'}).click()
  await expect(grade(page).getByText('table:1,row:2')).toBeVisible()
  await expect(group(page,'a1').locator('input')).toHaveValue('7');expect(m.writes).toHaveLength(0)
  await grade(page).getByRole('button',{name:'Replace groups with this scheme'}).click()
  await expect(group(page,'a1')).toHaveCount(0)
  await grade(page).getByRole('button',{name:'Quick entry',exact:true}).click()
  await grade(page).getByLabel('Practice 1 · Score',{exact:false}).fill('3')
  await grade(page).getByLabel('Midterm · Score',{exact:false}).fill('15');await enter(page,'final','75')
  await expect(grade(page).locator('.sc-grade-total strong')).toHaveText('90')
  await grade(page).locator('summary').filter({hasText:'Letter grades & GPA'}).click()
  await grade(page).getByRole('button',{name:'Add scale row'}).click();await grade(page).getByLabel('Letter',{exact:true}).fill('Pass')
  await grade(page).getByLabel('GPA',{exact:true}).fill('3.5');await expect(grade(page).locator('.sc-grade-summary dl')).toContainText('Pass')
  await grade(page).getByRole('button',{name:'Save grades'}).click();await expect(grade(page).getByText('Grades saved')).toBeVisible()
  expect(m.writes).toHaveLength(1);expect(m.draft.schemaSource.documentId).toBe(doc)
 })
 test('bonus cap, rounding, editable source-independent scores; invalid entries cannot save',async({page})=>{
  const m=await fixture(page);await tab(page).click()
  await enter(page,'a1','30');await enter(page,'a2','30');await enter(page,'final','39,75')
  await expect(grade(page).locator('.sc-grade-total strong')).toHaveText('99.75')
  await grade(page).getByRole('button',{name:'Edit grading scheme'}).click()
  const bonus=grade(page).getByRole('group',{name:'Course bonus',exact:true})
  await bonus.getByRole('checkbox').check();await bonus.getByLabel('Course bonus · Maximum',{exact:true}).fill('3')
  await bonus.getByLabel('Course bonus · Score',{exact:true}).fill('2')
  await expect(grade(page).locator('.sc-grade-total strong')).toHaveText('100')
  await bonus.getByLabel('Bonus policy',{exact:true}).selectOption('extra')
  await expect(grade(page).locator('.sc-grade-total strong')).toHaveText('101.75')
  await grade(page).locator('summary').filter({hasText:'Letter grades & GPA'}).click()
  await grade(page).getByLabel('Decimal places').selectOption('0');await grade(page).getByLabel('Rounding',{exact:true}).selectOption('floor')
  await expect(grade(page).locator('.sc-grade-summary dl')).toContainText('101%')
  const weight=group(page,'a1').getByLabel('Course weight (%)',{exact:true})
  await weight.fill('5');await expect(grade(page).getByRole('button',{name:'Save grades'})).toBeDisabled()
  await expect(grade(page).getByText('The weights must add up to 100%.',{exact:true})).toBeVisible();expect(m.writes).toHaveLength(0)
  await weight.fill('30');await grade(page).getByRole('button',{name:'Save grades'}).click()
  await expect(grade(page).getByText('Grades saved')).toBeVisible();expect(m.writes[0].draft.bonus.earned).toBe(2)
 })
 test('mobile and desktop, three locales, manual fallback and keyboard navigation',async({page})=>{
  const m=await fixture(page);await tab(page).click()
  await enter(page,'a1','24');await enter(page,'a2','27');await grade(page).getByLabel('Target course grade (%)').fill('80')
  for(const [locale,width] of [['ru',320],['kk',375],['en',390],['kk',768],['en',1440],['kk',1440],['ru',1440],['kk',320],['en',320]]){
    await page.setViewportSize({width,height:840});await page.locator('header select').selectOption(locale)
    const t=gradeCopy(locale);await expect(grade(page).getByRole('heading',{name:t.title})).toBeVisible()
    await expect(group(page,'a1').locator('legend')).toContainText(t.a1)
    await expect(grade(page).locator('.sc-grade-target-result strong')).toHaveText('29')
    const bounds=await page.evaluate(()=>({width:window.innerWidth,scroll:document.documentElement.scrollWidth,
      overflow:[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>window.innerWidth+1).map(e=>[e.tagName,e.className]).slice(0,8)}))
    expect(bounds.scroll,JSON.stringify(bounds.overflow)).toBeLessThanOrEqual(bounds.width)
    const bad=await grade(page).locator(':is(input,select,button):visible').evaluateAll(els=>els.filter(e=>e.getBoundingClientRect().width<24||e.getBoundingClientRect().height<40).map(e=>e.outerHTML.slice(0,90)))
    expect(bad).toEqual([])
    if(process.env.SC_GRADES_SCREENSHOTS && [320,375,1440].includes(width)){
      await page.screenshot({path:process.env.SC_GRADES_SCREENSHOTS+'/course-grades-'+locale+'-'+width+'.png',fullPage:true})
    }
  }
  m.manual=true;const summary=grade(page).getByText('Use a syllabus',{exact:true});await summary.focus();await page.keyboard.press('Enter')
  await grade(page).getByLabel('Ready syllabus').selectOption(doc);await grade(page).getByRole('button',{name:'Review suggestion'}).click()
  await expect(grade(page).getByText('The syllabus does not give', {exact:false})).toBeVisible();expect(m.writes).toHaveLength(0)
 })
})

test.describe('grade input boundaries',()=>{
  test.skip(!on)
  test('reject overprecision before converting to a JS number',async({page})=>{
    const m=await fixture(page)
    await tab(page).click()
    const save=grade(page).getByRole('button',{name:'Save grades'})
    const score=group(page,'a1').locator('input').first()
    for (const raw of ['30.0000000000000001','-0','1,00001','0000001','1e1']) {
      await score.fill(raw)
      await score.blur()
      await expect(save).toBeDisabled({timeout:1500})
      await expect(grade(page).getByRole('alert')).toBeVisible()
    }
    expect(m.writes).toHaveLength(0)
    await score.fill('29,9999')
    await expect(save).toBeEnabled()
    await save.click()
    await expect.poll(()=>m.writes.length).toBe(1)
    expect(m.draft.groups[0].score).toBe(29.9999)
  })

  test('clearing all item weights does not switch to pooled points',async({page})=>{
    const m=await fixture(page)
    await tab(page).click()
    await grade(page).getByText('Use a syllabus',{exact:true}).click()
    await grade(page).getByLabel('Ready syllabus').selectOption(doc)
    await grade(page).getByRole('button',{name:'Review suggestion'}).click()
    await grade(page).getByRole('button',{name:'Replace groups with this scheme'}).click()
    const g=group(page,'practice')
    const weighted=g.getByLabel('Set individual assessment weights')
    const weights=g.getByLabel('Group weight (%)',{exact:true})
    const save=grade(page).getByRole('button',{name:'Save grades'})
    await weighted.check()
    await weights.nth(0).fill('75')
    await weights.nth(1).fill('25')
    await g.getByLabel('Practice 1 · Score',{exact:false}).fill('3')
    await g.getByLabel('Midterm · Score',{exact:false}).fill('0')
    await expect(grade(page).locator('.sc-grade-total strong')).toHaveText('45')
    await weights.nth(0).fill('')
    await weights.nth(1).fill('')
    await expect(weighted).toBeChecked({timeout:1500})
    await expect(weights).toHaveCount(2)
    await expect(save).toBeDisabled()
    expect(m.writes).toHaveLength(0)
    await weighted.uncheck()
    await expect(grade(page).locator('.sc-grade-total strong')).toHaveText('10')
    await expect(save).toBeEnabled()
  })
})
