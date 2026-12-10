#!/bin/sh
# Builds the static site Vercel serves: the landing page at / and the web app at /projects, /settings and /login.
# The app still talks to the API at VITE_API_URL (http://localhost:8100 unless set in Vercel's settings).
set -eu
cd "$(dirname "$0")/.."
npm --prefix web run build
rm -rf site
mkdir -p site
cp -R web/dist/. site/
mv site/index.html site/app.html
cp landing/index.html landing/favicon.svg site/
# Point the landing page's "Open the app" links at the app on the same site.
sed -i.bak 's#http://localhost:5180#/projects#g' site/index.html && rm site/index.html.bak
