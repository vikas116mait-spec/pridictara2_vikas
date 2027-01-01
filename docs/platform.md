# Operating Predictara across schools

## First activation

1. Back up the database. Apply migrations through `0015_platform_schools` and run normal application seeding.
2. To provision the first owner, set a unique high-entropy `SUPER_ADMIN_SETUP_CODE` of at least 32 characters in the backend hosting environment before startup. Set `SUPER_ADMIN_EMAIL` if the default `superadmin@predictara.edu` needs to change. Keep the setup code private.
3. While signed out, open `/login` and select **Super Admin login** below the four roles. Select **First-time setup** and enter the code and a new password. After activation, select **Super Admin login** to sign in. The dedicated page at `/super-admin/login` requires a Super Admin account. School admins use the **Admin** tab on the main sign-in page.
4. Remove the used setup variable from the hosting environment. It cannot be used to reset an active account. An email collision leaves the existing account unchanged. Use an unused address if the reservation is blocked.

Only the pending owner created at startup can activate. No public or school account endpoint can grant this role. Never give school administrators the backend environment or setup code.

## School operations

Use **Schools** to create a school, copy its registration code and appoint an administrator with a dedicated email. Verify any unassigned legacy administrator before assigning their school. Missing school membership no longer implies platform access. Suspending a school or an administrator invalidates existing sessions. Reactivation keeps original classes, enrolments and student history.

School admins use **Users** and **Classes** to invite staff and assign separate subject classes. A teacher may teach multiple subjects. Use **Directory & reports** to drill into a school. **Activity log** records the latest 100 administrative events and includes platform AI usage. School comparison uses total correct answers divided by total answers, with confirmed tags only in the skill columns.

The shared curriculum and sample bank remain available to schools. A school edit or review of a shared question creates a local version, replacing the shared question in that school's bank. Holding a question back hides it locally. Deleting a local version restores the shared item. Only platform owners can edit shared graph records directly. IDs for custom curriculum records are unique across the database.

Migration preserves existing users, enrolments and results. Existing custom questions, generated bank drafts, their review records and RES resources are assigned to the sole school when one exists. Where that is ambiguous, they are preserved under `legacy-unassigned` for operator review. Review older shared catalogue content for school-specific details before onboarding a second school. Restore a pre-upgrade snapshot for rollback once private records exist.

## Bloom evidence

In **Question bank**, review a proposed skill, objective and worked solution. **Edit and approve** can request a Gemini suggestion. Check it before saving. Legacy suggested tags are provisional. Difficulty remains independent. Only confirmed items qualify for bulk approval. Existing verified content stays available during review.

For **Create**, open a student report, assign one written task and have the learner respond from Home. Mark the answer in the review queue using the 0–3 rubric and written feedback. This evidence is displayed separately from the original test score. No creative score is inferred from a multiple-choice response. Skill percentages are observations for the questions answered, not mastery estimates.
