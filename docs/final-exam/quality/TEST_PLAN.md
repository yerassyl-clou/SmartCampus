# Release checks

Start from FINAL-11 candidate a24ea7cb8d0c234468a0858047fb29c52f15a385. Run python -m pytest backend/tests -q and npm ci, npm run build, npm test under frontend with Chromium installed. The API fixture uses disposable SQLite and explicit test identity/provider overrides. UI runs cover the merged FINAL-06 shell and legacy regressions. Candidate inventory and expected results are in cases.csv.

Run the approved isolated stage only after FINAL-13 supplies a versioned deployment and rollback manifest. Gleb verifies schema/storage and quotas, Danaya verifies integrated UI and Yerassyl authorizes hosted credentials and release. Retest held cases against that exact version. Keep public release held until T03/T16 for the authorized public mode pass.
