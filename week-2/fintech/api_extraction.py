"""
Week 2 Task 2 - REST APIs & JSON
---------------------------------
Calls a public REST API (PyPI's package JSON API), inspects the JSON
response, and converts part of it into a CSV file for analysis.

API used   : https://pypi.org/pypi/<package>/json   (GET, no auth required)
Method     : GET
Query      : package name is a path parameter (no query string needed here)
Auth       : none - PyPI's JSON API is public
"""

import json
import csv
import urllib.request

PACKAGE = "requests"
URL = f"https://pypi.org/pypi/{PACKAGE}/json"

# 1. Call the API (GET request)
with urllib.request.urlopen(URL) as response:
    status_code = response.status
    raw_bytes = response.read()

print(f"GET {URL}")
print(f"HTTP status code: {status_code}")
print(f"Response size: {len(raw_bytes):,} bytes\n")

# 2. Parse and inspect the JSON response
data = json.loads(raw_bytes)
info = data["info"]

print("Top-level JSON keys:", list(data.keys()))
print(f"\nPackage   : {info['name']}")
print(f"Version   : {info['version']}")
print(f"Summary   : {info['summary']}")
print(f"License   : {info['license']}")
print(f"Home page : {info['project_url']}")

# 3. Flatten the release history into rows and write to CSV
releases = data["releases"]
rows = []
for version, files in releases.items():
    if not files:
        continue  # some versions have no uploaded files
    f = files[0]  # first distributed file for that version
    rows.append({
        "version": version,
        "upload_time": f.get("upload_time_iso_8601", ""),
        "python_version": f.get("python_version", ""),
        "size_bytes": f.get("size", ""),
        "filename": f.get("filename", ""),
    })

# Sort by upload time so the CSV reads chronologically
rows.sort(key=lambda r: r["upload_time"])

out_path = "requests_pypi_releases.csv"
with open(out_path, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=["version", "upload_time", "python_version", "size_bytes", "filename"])
    writer.writeheader()
    writer.writerows(rows)

print(f"\nWrote {len(rows)} release rows to {out_path}")
