#!/bin/bash

echo "=== Step 1: PHP CURL checking ==="
php check_urls.php

echo ""
echo "=== Step 2: Puppeteer JS redirect checking ==="
node check_with_puppeteer.js

echo ""
echo "✅ Done! Results saved in output.csv"
