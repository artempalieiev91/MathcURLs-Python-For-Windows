<?php

echo "Step 1: Checking with curl...\n";

$inputFileName = 'input.csv';
$outputFileName = 'output.csv';
$tmpFileName = 'puppeteer_needed.tmp.csv';

function normalizeUrl($url) {
    $parsed = parse_url(trim($url));
    if (!$parsed || !isset($parsed['host'])) return '';
    $host = preg_replace('/^www\./', '', strtolower($parsed['host']));
    $path = isset($parsed['path']) ? rtrim(strtolower($parsed['path']), '/') : '';
    return $host . $path;
}

function getFinalCurlUrl($url) {
    $ch = curl_init();
    curl_setopt($ch, CURLOPT_URL, $url);
    curl_setopt($ch, CURLOPT_RETURNTRANSFER, true);
    curl_setopt($ch, CURLOPT_FOLLOWLOCATION, true);
    curl_setopt($ch, CURLOPT_HEADER, true);
    curl_setopt($ch, CURLOPT_NOBODY, true);
    curl_setopt($ch, CURLOPT_USERAGENT, 'Mozilla/5.0');
    curl_setopt($ch, CURLOPT_TIMEOUT, 15); // timeout in seconds
    curl_exec($ch);
    $finalUrl = curl_getinfo($ch, CURLINFO_EFFECTIVE_URL);
    $httpCode = curl_getinfo($ch, CURLINFO_HTTP_CODE);
    curl_close($ch);

    if ($httpCode === 0) return "TIMEOUT_CURL"; return $finalUrl;
}

$rows = file($inputFileName, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES);
$total = count($rows);

$inputHandle = fopen($inputFileName, 'r');
$outputHandle = fopen($outputFileName, 'w');
$tmpHandle = fopen($tmpFileName, 'w');

$index = 0;

while (($data = fgetcsv($inputHandle, 1000, ",", "\"")) !== FALSE) {
    $index++;
    $percent = floor(($index / $total) * 100);
    $barLength = 30;
    $done = floor($percent / (100 / $barLength));
    $left = $barLength - $done;
    $bar = "[" . str_repeat("#", $done) . str_repeat("-", $left) . "] $percent% ($index/$total)";
    echo "\r$bar" . str_repeat(" ", 10); flush();

    $sourceUrl = trim($data[0]);
    $secondUrl = trim($data[1]);

    if ($sourceUrl === $secondUrl) {
        fputcsv($outputHandle, [$sourceUrl, $secondUrl, 'Matched']);
        continue;
    }

    $final1 = getFinalCurlUrl($sourceUrl);
    $final2 = getFinalCurlUrl($secondUrl);

    if ($final1 === "TIMEOUT_CURL" || $final2 === "TIMEOUT_CURL") {
        fputcsv($outputHandle, [$sourceUrl, $secondUrl, "One of websites is dead"]);
        fputcsv($tmpHandle, [$sourceUrl, $secondUrl]);
        continue;
    }
    if (!$final1 || !$final2) {
        fputcsv($outputHandle, [$sourceUrl, $secondUrl, 'One of websites is dead']);
        fputcsv($tmpHandle, [$sourceUrl, $secondUrl]);
        continue;
    }

    if (normalizeUrl($final1) === normalizeUrl($final2)) {
        fputcsv($outputHandle, [$sourceUrl, $secondUrl, 'Matched with redirect']);
    } else {
        fputcsv($tmpHandle, [$sourceUrl, $secondUrl]);
    }
}

fclose($inputHandle);
fclose($outputHandle);
fclose($tmpHandle);

echo "\n\nStep 1 complete. Now run: node check_with_puppeteer.js\n";
