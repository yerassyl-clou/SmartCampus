# Protected SmartCampus staging

Use a feature branch → PR → dev → staging verification → PR → main → production.
Keep dev permanent. Review the exact commit, wait for checks and obtain approval before each merge.
Production and recruitment remain on HOLD. The production domains serve closed placeholders.

Both Vercel projects use GitHub main as the production branch. During HOLD the dashboard
Ignored Build Step admits only preview builds of dev and chore/cloud-deployment.
Automatic production domain assignment is off. Both vercel.json files also disable main builds.
The bootstrap PR must be accepted before dev contains these routing and CI changes.

* smartcampus-frontend uses frontend, Node 22, npm ci, npm run build and dist.
  The project build guard requires Preview and VITE_RELEASE_MODE=synthetic.
  Only UI routes fall back to index.html. The demo uses local examples and no network API.
* smartcampus-backend uses backend, Python 3.12 and FastAPI app/main.py.
  Check /api/health on its protected origin. VERCEL disables SQLite routes.
  SMARTCAMPUS_RELEASE_MODE and GROQ_MODEL are Preview settings.
  GROQ_API_KEY is sensitive and restricted to backend dev Preview. No live inference.
* Supabase smartcampus-preview is isolated. Only reviewed 001_workspace and 002_grants
  belong to this baseline. Signups stay disabled. No bucket, OAuth client, service key
  or database connection is required for replay. Never reuse preview data in production.

For each update verify denied anonymous access to both deployment URLs, then sign in to
Vercel and check /demo, a refreshed /demo/course/design-research, the sample citation,
languages, held sign-in and admin, /api/health and denied legacy operations.
Record both immutable deployment IDs with the SHA. For rollback use the previous verified
protected URLs and revert the faulty change through a reviewed PR to dev. Verify the new
pair. Never promote a preview to roll back staging or roll back a populated database.

Only after explicit release approval, review the production build guard, main deployment
switches and domain assignment, create separate production settings and data, and verify
the approved mode and rollback target before assigning any public domain.
