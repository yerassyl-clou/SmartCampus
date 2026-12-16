# Open release issues

| Issue | Observation | Impact | Owner and next verification |
|---|---|---|---|
| R14-01 | `G03`/`07`/`09` (`FINAL-03`/`05`/`07`/`09`) remain unaccepted. `F08-STORE-01` (`503 storage_unavailable`) and `F11-PROVIDER-01` (`503 provider_unavailable`) remain fail-closed. (`F13-CONSENT-01` & `F11-SOURCE-01` resolved in synthetic QA at `c00d314` / `aff14e6`). | Real course writes, private uploads, provider metering, and account deletion cannot qualify. | Gleb publishes accepted producer/storage adapters (`PR #52`/`#68`/`#69`/`#70`); Ratislav wires adapters and retests T03–T13. |
| R14-02 | G07 candidate accepts 10 MiB; the product contract caps at 10,000,000 bytes. | Reserved bytes can disagree with intake checks. | Gleb reconciles the shared boundary before hosting. |
| R14-03 | FINAL-13 stage manifest/rollback, FINAL-17 release decision, and `F20-ACCESS-01` offline defense-laptop playback / instructor-equivalent access check remain incomplete. | Neither public profile has GO from this QA run. | Yerassyl supplies immutable target/rollback, confirms privacy, and runs T16; team/user verifies defense-laptop offline MP4 & instructor access. |
| R14-04 | Combined `#54`/`#60` runs are local synthetic checkpoints only; `FINAL-10`/`12` merged CI & authorized live admin metrics parity (`T15`) remain pending. | Workspace UI integration and authorized admin views remain unqualified for hosted use. | Danaya completes merged frontend integration; Yerassyl/Gleb/Ratislav verify authorized stage metrics parity. |
