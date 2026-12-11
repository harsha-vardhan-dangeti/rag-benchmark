#!/bin/sh
# Builds the static site: the landing page at / (index.html) and the web app at /projects, /settings and /login
# (app.html). On AWS, CloudFront serves it from S3 (infra/functions/site-router.js maps the app's routes to
# app.html) and the deploy workflow sets VITE_API_URL=/api. Without it the app calls http://localhost:8100.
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
