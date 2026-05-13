@echo off
echo ========================================================================
echo   DYNAMIC TRAFFIC LIGHT SYSTEM - Setup and Training
echo ========================================================================
echo.

cd files

echo [1/3] Testing dynamic timing behavior...
echo.
python test_dynamic_timing.py
echo.

echo ========================================================================
echo [2/3] Training AI model (this will take 5-10 minutes)...
echo ========================================================================
echo.
python quick_train.py
echo.

echo ========================================================================
echo [3/3] Setup Complete!
echo ========================================================================
echo.
echo Your dynamic traffic light system is ready!
echo.
echo To start the server, run:
echo   cd files
echo   uvicorn app:app --reload --port 8000
echo.
echo Then open http://localhost:8000 in your browser
echo.
echo Press any key to start the server now, or Ctrl+C to exit...
pause > nul

echo.
echo Starting server...
uvicorn app:app --reload --port 8000
