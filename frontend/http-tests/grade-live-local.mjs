/** Invoked only by tools/grade_calculator/verify_local.py --browser.
 * Real local SPA/API/DB; the existing local OAuth emulator (not Google) is used.
 */
import assert from 'node:assert/strict';
import { chromium, expect } from '@playwright/test';
const [origin,course,doc] = process.argv.slice(2);
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin));
assert([course,doc].every(id=>/^[0-9a-f-]{36}$/.test(id)));
const browser=await chromium.launch({executablePath:process.env.SC_GRADES_CHROMIUM || undefined,
  args:['--disable-background-networking']});
try {
  const context=await browser.newContext({baseURL:origin,viewport:{width:390,height:844},locale:'en-US',
      serviceWorkers:'block'});
  const failures=[],reads=[],writes=[];
  // Block external destinations instead of replacing any application response.
  await context.route('**/*',route=>{
    if(!route.request().url().startsWith(origin+'/')) {
      failures.push('external request');return route.abort();
    }
    return route.continue();
  });
  const p=await context.newPage();
  p.on('pageerror',err=>failures.push(err.name));
  p.on('response',r=>{
    if(new URL(r.url()).pathname.endsWith('/grades')){
      (r.request().method()==='PUT'?writes:reads).push(r.status());
    }
  });
  p.setDefaultTimeout(10000);
  const btn=name=>p.getByRole('button',{name,exact:true});
  await p.goto('/signin');await btn('Continue with Google').click();await btn('Student').click();
  const newCourse=btn('New course'),consent=btn('Accept and continue');
  await newCourse.or(consent).first().waitFor();if(await consent.isVisible())await consent.click();
  await newCourse.waitFor();
  const tabs=p.locator('[aria-controls="work-grades"]'), grade=p.locator('#work-grades');
  await p.goto('/app/courses/'+course);await tabs.waitFor(); assert.equal(reads.length,0);
  await tabs.click(); await expect(grade.getByRole('heading',{name:'Grade calculator'})).toBeVisible();
  const enter=(id,score)=>grade.locator('[data-grade-group="'+id+'"]').locator('input').first().fill(score);
  await enter('a1','24');await enter('a2','27');await grade.getByLabel('Target course grade (%)').fill('80');
  await expect(grade.locator('.sc-grade-target-result')).toContainText('29');
  await btn('What if').click();await enter('final','32');
  await expect(grade.locator('.sc-grade-total strong')).toHaveText('83');
  assert.equal(writes.length,0);
  await grade.getByRole('button',{name:'Actual grades'}).click();
  await enter('final','32');await btn('Save grades').click();await expect(grade.getByText('Grades saved')).toBeVisible();
  assert.deepEqual(writes,[200]); await p.reload();await tabs.waitFor();if(!(await grade.count())||!(await grade.isVisible()))await tabs.click();
  await expect(grade.locator('.sc-grade-total strong')).toHaveText('83');
  await p.setViewportSize({width:1280,height:800});await expect(grade.getByRole('heading',{name:'Grade calculator'})).toBeVisible();
  assert(reads.length>=2 && reads.every(c=>c===200)); assert.equal(writes.length,1);
  await grade.getByText('Use a syllabus',{exact:true}).click();
  await grade.getByLabel('Ready syllabus').selectOption(doc);
  await grade.getByRole('button',{name:'Review suggestion'}).click();
  await expect(grade.getByText('page:1').first()).toBeVisible();
  await expect(grade.locator('.sc-grade-total strong')).toHaveText('83');
  await grade.getByRole('button',{name:'Replace groups with this scheme'}).click();
  assert.equal(writes.length,1);  // Accepting a proposal is not saving real marks.
  await p.reload();await tabs.waitFor();if(!(await grade.count())||!(await grade.isVisible()))await tabs.click();
  await expect(grade.locator('.sc-grade-total strong')).toHaveText('83');
  assert.deepEqual(writes,[200]);
  assert.deepEqual(failures,[]);
  console.log('PASS Chromium: local PKCE -> real FastAPI grades -> PostgreSQL, mobile quick/forecast, unsaved What-if, one PUT, reload/persistence, desktop resize, real sourced proposal/preview/explicit accept without autosave, no external requests.');
} finally {await browser.close();}
