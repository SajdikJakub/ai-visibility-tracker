import os

from dotenv import load_dotenv


load_dotenv()

MODEL = "gpt-4.1"
DB_PATH = "results.db"
PROMPTS_CSV_PATH = "prompts.csv"
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()

# Czech electronics e-commerce demo setup.
CLIENT_DOMAIN = "alza.cz"

# Terms checked in plain text for client mentions.
CLIENT_BRAND_TERMS = [
    "alza",
    "alza.cz",
]

# Keep this tiny: 2-3 competitors for MVP.
COMPETITORS = [
    {
        "name": "DATART",
        "domain": "datart.cz",
        "brand_terms": ["datart", "datart.cz"],
    },
    {
        "name": "MALL",
        "domain": "mall.cz",
        "brand_terms": ["mall", "mall.cz"],
    },
    {
        "name": "Heureka",
        "domain": "heureka.cz",
        "brand_terms": ["heureka", "heureka.cz"],
    },
]
