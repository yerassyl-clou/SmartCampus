-- Restore the previous API, drain outstanding requests and wait one minute first.
-- No change to the provider ledger or general chat admission.
begin;
set local lock_timeout = '3s';
drop function smartcampus_private.start_syllabus_chat();
drop table smartcampus_private.syllabus_window;
commit;
