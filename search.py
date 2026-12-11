"""Find schools near an address using the Google Maps Places API.

Usage:
    python search.py "<address>" <radius_in_meters>

Writes:
    schools.json      list of schools, sorted by distance from the address
    search_meta.json  the address, its coordinates and the radius searched

Requires the GOOGLE_API_KEY environment variable.
"""

import json
import math
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import googlemaps
import requests
from bs4 import BeautifulSoup

MIN_RADIUS_M = 100
MAX_RADIUS_M = 50000


def fail(message):
    print(json.dumps({"error": message}), file=sys.stderr)
    sys.exit(1)


def haversine(lat1, lon1, lat2, lon2):
    """Great-circle distance in meters."""
    R = 6371000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def offset_lat(lat, meters):
    return lat + (meters / 111320)


def offset_lng(lat, lng, meters):
    return lng + (meters / (40075000 * math.cos(math.radians(lat)) / 360))


# --- Arguments --------------------------------------------------------------
if len(sys.argv) < 3:
    fail("Address and radius must be provided as command-line arguments.")

address = sys.argv[1].strip()
try:
    radius_m = int(float(sys.argv[2]))
except ValueError:
    fail("Radius must be a number (meters).")
if not address:
    fail("Address must not be empty.")
if not MIN_RADIUS_M <= radius_m <= MAX_RADIUS_M:
    fail(f"Radius must be between {MIN_RADIUS_M} and {MAX_RADIUS_M} meters.")

api_key = os.environ.get("GOOGLE_API_KEY")
if not api_key:
    fail("GOOGLE_API_KEY environment variable is not set.")

gmaps = googlemaps.Client(key=api_key)

# --- Geocode the address ----------------------------------------------------
try:
    geocode_result = gmaps.geocode(address)
except Exception as e:
    fail(f"Geocoding failed: {e}")
if not geocode_result:
    fail("Could not geocode the address.")

location = geocode_result[0]["geometry"]["location"]
center_lat, center_lng = location["lat"], location["lng"]
formatted_address = geocode_result[0].get("formatted_address", address)

# --- Grid search to get past the 60-results-per-query cap ------------------
step = max(1, int(radius_m * 0.8))  # overlap so schools at cell edges are not missed
num_steps = max(1, math.ceil((radius_m * 2) / step))

grid_points = []
for i in range(-num_steps // 2, num_steps // 2 + 1):
    for j in range(-num_steps // 2, num_steps // 2 + 1):
        grid_points.append((
            offset_lat(center_lat, i * step),
            offset_lng(center_lat, center_lng, j * step),
        ))

schools_dict = {}
schools_lock = threading.Lock()


def fetch_grid_cell(lat, lng):
    local_schools = []
    next_page_token = None
    while True:
        try:
            params = {"location": {"lat": lat, "lng": lng}, "radius": radius_m, "type": "school"}
            if next_page_token:
                time.sleep(2)  # the token needs a moment before it becomes valid
                params["page_token"] = next_page_token
            search_results = gmaps.places_nearby(**params)
        except Exception:
            break
        for place in search_results.get("results", []):
            local_schools.append({
                "name": place.get("name", "N/A"),
                "latitude": place["geometry"]["location"]["lat"],
                "longitude": place["geometry"]["location"]["lng"],
                "rating": place.get("rating"),
                "user_ratings_total": place.get("user_ratings_total"),
                "address": place.get("vicinity", "N/A"),
                "place_id": place.get("place_id"),
            })
        next_page_token = search_results.get("next_page_token")
        if not next_page_token:
            break
    with schools_lock:
        for s in local_schools:
            if s["place_id"] and s["place_id"] not in schools_dict:
                schools_dict[s["place_id"]] = s


def enrich_school(school):
    """Add website and, when one can be found, a Facebook page."""
    if not school.get("place_id"):
        return school
    try:
        details = gmaps.place(place_id=school["place_id"], fields=["website"])
        website = details.get("result", {}).get("website")
    except Exception:
        return school
    if not website:
        return school
    school["website"] = website
    if "facebook.com" in website:
        school["facebook"] = website
        return school
    try:
        resp = requests.get(website, timeout=5)
        if resp.ok:
            soup = BeautifulSoup(resp.text, "html.parser")
            fb_link = soup.find("a", href=lambda x: x and "facebook.com" in x)
            if fb_link:
                school["facebook"] = fb_link["href"]
    except Exception:
        pass
    return school


with ThreadPoolExecutor(max_workers=8) as executor:
    list(executor.map(lambda p: fetch_grid_cell(*p), grid_points))

# Keep only schools inside the requested radius, nearest first
schools = []
for s in schools_dict.values():
    s["distance_m"] = round(haversine(center_lat, center_lng, s["latitude"], s["longitude"]))
    if s["distance_m"] <= radius_m:
        schools.append(s)
schools.sort(key=lambda s: s["distance_m"])

with ThreadPoolExecutor(max_workers=10) as executor:
    schools = list(executor.map(enrich_school, schools))

# --- Write results ----------------------------------------------------------
with open("schools.json", "w", encoding="utf-8") as f:
    json.dump(schools, f, indent=2, ensure_ascii=False)

with open("search_meta.json", "w", encoding="utf-8") as f:
    json.dump({
        "address": address,
        "formatted_address": formatted_address,
        "latitude": center_lat,
        "longitude": center_lng,
        "radius_m": radius_m,
        "count": len(schools),
        "searched_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }, f, indent=2, ensure_ascii=False)

print(json.dumps({"count": len(schools)}))
