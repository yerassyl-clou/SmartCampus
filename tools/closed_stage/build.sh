#!/bin/sh
set -eu
cd "$(dirname "$0")/../../frontend"
export VITE_APP_MODE=workspace VITE_SMARTCAMPUS_WORKSPACE_SERVICE=1 VITE_RELEASE_MODE=''
export VITE_SUPABASE_URL=http://127.0.0.1:5197 VITE_WORKSPACE_ORIGIN=http://127.0.0.1:5197
export VITE_API_BASE_URL='' VITE_SUPABASE_PUBLISHABLE_KEY=sb_publishable_browser_test_fixture
npm run build
