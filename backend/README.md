# BankReach AI — FastAPI Backend

FastAPI backend for **Banking Campaign Response Prediction and Contact Prioritization**, adapted from the CampaignIQ API architecture and powered by the existing `bankreach_random_forest_model.joblib` (Tuned Random Forest).

## Folder Structure

```text
backend/
├── app/
│   ├── main.py                  # FastAPI app, lifespan model loading, CORS, / & /health
│   ├── config.py                # Paths, CORS, and configurable priority thresholds
│   ├── models/
│   │   └── schemas.py           # Pydantic request/response schemas & validators
│   ├── routes/
│   │   ├── prediction.py        # POST /predict, POST /predict/batch
│   │   ├── customers.py         # GET/POST/DELETE /customers
│   │   └── analytics.py         # GET /analytics/*
│   ├── services/
│   │   ├── prediction_service.py # Startup model loading & probability scoring
│   │   ├── customer_service.py   # CSV-backed customer store + JSON additions/deletions
│   │   └── analytics_service.py  # Real campaign metrics & contact priority ranking
│   └── utils/
│       └── preprocessing.py     # Training-aligned one-hot encoding & column alignment
├── requirements.txt
└── README.md
```

## Run on Windows PowerShell

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

Swagger UI is available at: `http://127.0.0.1:8000/docs`
