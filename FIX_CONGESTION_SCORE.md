# Fix: Congestion Score Showing 0.45 for All Directions

## Problem Description

All directions show identical congestion score of **0.45** (which equals 0.3 × 1.5), indicating the system is using fallback values instead of real Google Maps traffic data.

**Symptom in logs:**
```
[ENV] Arrival rates updated from Maps API: {'north': 0.45, 'south': 0.45, 'east': 0.45, 'west': 0.45}
```

## Root Cause

The FastAPI server cannot read the `GMAPS_API_KEY` from the `.env` file because:
- **uvicorn doesn't automatically load `.env` files**
- The application needs to explicitly call `load_dotenv()` to read environment variables from `.env`

---

## Solution: 2 Required Changes

### Change 1: Update `files/app.py`

#### Step 1.1: Add import at the top of the file

**Location:** Around line 18-19, in the import section

**Add these lines:**
```python
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()
```

**Full import section should look like:**
```python
import os
import numpy as np
import requests
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()
```

#### Step 1.2: Add startup verification check

**Location:** Around line 60-65, right after `GMAPS_API_KEY = os.environ.get("GMAPS_API_KEY", "")`

**Add these lines:**
```python
# Startup check
if GMAPS_API_KEY:
    print(f"[STARTUP] ✅ Google Maps API key loaded: {GMAPS_API_KEY[:10]}...{GMAPS_API_KEY[-4:]}")
else:
    print("[STARTUP] ⚠️  WARNING: GMAPS_API_KEY not found! Live traffic data will not work.")
    print("[STARTUP]    Make sure .env file exists with GMAPS_API_KEY=your_key_here")
```

**Full configuration section should look like:**
```python
# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
GMAPS_API_KEY = os.environ.get("GMAPS_API_KEY", "")

# Startup check
if GMAPS_API_KEY:
    print(f"[STARTUP] ✅ Google Maps API key loaded: {GMAPS_API_KEY[:10]}...{GMAPS_API_KEY[-4:]}")
else:
    print("[STARTUP] ⚠️  WARNING: GMAPS_API_KEY not found! Live traffic data will not work.")
    print("[STARTUP]    Make sure .env file exists with GMAPS_API_KEY=your_key_here")

intersection_config = {
    "lat": 12.8275,
    "lng": 80.1650,
    "approach_km": 1.0,
}
```

---

### Change 2: Update `requirements.txt`

**Location:** In the "Backend" section

**Add this line:**
```python
python-dotenv>=1.0.0
```

**Full Backend section should look like:**
```txt
# Backend
fastapi>=0.104.0
uvicorn[standard]>=0.24.0
requests>=2.31.0
pyserial>=3.5
python-dotenv>=1.0.0
```

---

## Installation

After making the changes, install the new dependency:

```bash
pip install python-dotenv
```

Or install all requirements:

```bash
pip install -r requirements.txt
```

---

## Verification Steps

### Step 1: Restart the server

```bash
cd files
uvicorn app:app --reload --port 8000
```

### Step 2: Check startup logs

**✅ Success - You should see:**
```
[STARTUP] ✅ Google Maps API key loaded: AIzaSyBeok...sB6o
INFO:     Application startup complete.
```

**❌ Failure - If you see:**
```
[STARTUP] ⚠️  WARNING: GMAPS_API_KEY not found!
```

Then check:
1. `.env` file exists in project root
2. `.env` contains: `GMAPS_API_KEY=your_actual_key_here`
3. No spaces around the `=` sign
4. Server was restarted after changes

### Step 3: Check congestion API response

When the frontend fetches data, logs should show:

**✅ Success:**
```
[API] /api/congestion called with config: {'lat': 12.8275, 'lng': 80.165, 'approach_km': 1.0}
[MAPS API] Using API key: AIzaSyBeok...sB6o
[MAPS API] north: status=OK, response={...}
[MAPS API] south: status=OK, response={...}
[MAPS API] east: status=OK, response={...}
[MAPS API] west: status=OK, response={...}
[API] Congestion scores calculated: {'north': 0.279, 'south': 0.114, 'east': 0.146, 'west': 0.266}
```

**❌ Failure:**
```
[MAPS API] ERROR: GMAPS_API_KEY not configured!
[API] Congestion scores calculated: {'north': 0.3, 'south': 0.3, 'east': 0.3, 'west': 0.3}
```

### Step 4: Check arrival rates

**✅ Success - Different values:**
```
[ENV] update_arrival_rates called with: {'north': 0.279, 'south': 0.114, 'east': 0.146, 'west': 0.266}
[ENV]   north: 0.400 → 0.419 (score=0.279)
[ENV]   south: 0.300 → 0.171 (score=0.114)
[ENV]   east: 0.500 → 0.219 (score=0.146)
[ENV]   west: 0.200 → 0.399 (score=0.266)
[ENV] Final arrival rates: {'north': 0.419, 'south': 0.171, 'east': 0.219, 'west': 0.399}
```

**❌ Failure - All identical:**
```
[ENV] Final arrival rates: {'north': 0.45, 'south': 0.45, 'east': 0.45, 'west': 0.45}
```

---

## Expected Behavior After Fix

### Before (Broken):
- ❌ All directions: 0.45 arrival rate
- ❌ All queues grow at same rate
- ❌ No variation in traffic patterns
- ❌ Logs show: `[MAPS API] ERROR: GMAPS_API_KEY not configured!`

### After (Fixed):
- ✅ Different arrival rates per direction (e.g., N:0.42, S:0.17, E:0.22, W:0.40)
- ✅ Queues grow at different rates based on real traffic
- ✅ AI adapts signal timing to actual congestion
- ✅ Logs show: `[MAPS API] Using API key: ...` and different scores
- ✅ Dashboard shows varying traffic patterns

---

## Troubleshooting

### Issue: Still seeing all 0.45 after changes

**Solution 1: Set environment variable manually**

Windows CMD:
```bash
set GMAPS_API_KEY=your_key_here
uvicorn app:app --reload --port 8000
```

Windows PowerShell:
```powershell
$env:GMAPS_API_KEY="your_key_here"
uvicorn app:app --reload --port 8000
```

Linux/Mac:
```bash
export GMAPS_API_KEY=your_key_here
uvicorn app:app --reload --port 8000
```

**Solution 2: Check .env file location**

The `.env` file should be in the **project root**, not in the `files/` folder:

```
trafficcc/
├── .env                  ← HERE (correct location)
├── files/
│   ├── app.py
│   └── ...
└── requirements.txt
```

**Solution 3: Verify .env file format**

```bash
# Correct format (no spaces around =)
GMAPS_API_KEY=AIzaSyBeokOIj2XBUCiZFaDWDx2C6uzww40sB6o

# Wrong formats:
GMAPS_API_KEY = AIzaSy...    # ❌ spaces around =
GMAPS_API_KEY="AIzaSy..."    # ❌ quotes (remove them)
GOOGLE_MAPS_API_KEY=AIzaSy... # ❌ wrong variable name
```

---

## Why This Fix Works

1. **uvicorn doesn't load `.env` automatically** - Unlike some frameworks, FastAPI/uvicorn requires explicit loading
2. **`load_dotenv()` reads the `.env` file** - Makes environment variables available to `os.environ.get()`
3. **Without this, API key is empty** - Causes all Google Maps API calls to fail
4. **Failed API calls return 0.3** - The fallback value, which becomes 0.45 after × 1.5

---

## Summary

**Two simple changes fix the issue:**

1. ✅ Add `from dotenv import load_dotenv` and `load_dotenv()` to `files/app.py`
2. ✅ Add `python-dotenv>=1.0.0` to `requirements.txt`

After restarting the server, the system will load the API key from `.env` and use **real-time Google Maps traffic data** with different congestion scores for each direction.

---

## Quick Checklist

- [ ] Added `from dotenv import load_dotenv` to imports in `app.py`
- [ ] Added `load_dotenv()` call after imports in `app.py`
- [ ] Added startup check code in `app.py`
- [ ] Added `python-dotenv>=1.0.0` to `requirements.txt`
- [ ] Ran `pip install python-dotenv`
- [ ] Restarted the server
- [ ] Verified startup log shows: `[STARTUP] ✅ Google Maps API key loaded`
- [ ] Verified congestion scores are different for each direction
- [ ] Verified arrival rates vary by direction

**If all checkboxes are ✅, the fix is complete!**
