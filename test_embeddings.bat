@echo off
echo ============================================================
echo Testing OpenRouter Embeddings Support
echo ============================================================
echo.
echo Make sure you've set OPENROUTER_API_KEY in .env file!
echo.
echo Starting test...
echo.

call venv\Scripts\activate.bat
python test_openrouter_embeddings.py

pause
