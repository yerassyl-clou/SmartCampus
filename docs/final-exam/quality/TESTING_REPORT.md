# 30 November · Release recommendation

**HOLD public release. Local synthetic demonstration available.** The board still lists FINAL-13 and FINAL-17 as To Do. No release or rollback revision has been approved for this combined candidate. The local demo is the only playback evidence from this run.

EV-FINAL-14-01. Original main 6c328b2: 129 backend tests passed. On the FINAL-11 fixture revision with the FINAL-14 default-mode regression test: 140 passed, one Starlette deprecation warning. The legacy health response remained available. The direct mounted API returned 401 and no-store for unsigned private routes; the guest returned an attributed authored example for each locale.

EV-FINAL-14-02. npm ci installed 28 packages and npm run build completed. The Chromium Playwright suite passed 85 cases in 20.4 seconds. This covers the merged frontend on 6c328b2. FINAL-10/12 and hosted storage remain outside this build. npm ci reported two dependency advisories; assess the installed versions separately.

The casebook records all sixteen release cases including partial and blocked work. A row’s revision is the implementation under test; FINAL-14 contributes the regression test and documents its PR head separately.

**Updated candidate.** Replayed the complete backend suite against FINAL-11 a24ea7cb8d0c234468a0858047fb29c52f15a385 with the release check: 142 passed, one deprecation warning. Two additional checks exercise the bounded Groq SDK request via in-process transport and a terminal timeout replay. The frontend is unchanged from the 85-case run. T11 remains partial pending the distributed ledger.
